"""The Heipy runtime: load skills, validate inputs, run workflows, return structured results."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from heipy import catalog, community, documents, encryption, log, prefill
from heipy.errors import HeipyError, InputValidationError, SkillError
from heipy.models import ModelAdapter, adapter_from_env, choices_from_env
from heipy.models.base import Message, ModelRequest
from heipy.prefill import Draft
from heipy.result import RunResult, RunStatus, StepOutput, ValueKind
from heipy.routing import MAX_QUERY_CHARS, Router
from heipy.skills import Skill, SkillRegistry
from heipy.tools import ToolRegistry, default_registry
from heipy.trace import Redactor, RunTrace, StepTrace, Stopwatch, Usage, preview
from heipy.workflow import LLM_GUARDRAILS, ExplainStyle, WorkflowExecutor

MAX_INPUT_BYTES = 1_000_000


class Runtime:
    def __init__(
        self,
        skills: SkillRegistry,
        tools: ToolRegistry | None = None,
        model: ModelAdapter | None = None,
        *,
        traces_dir: Path | None = None,
        traces_key: str | None = None,
        secrets: list[str] | None = None,
        retry_delay_s: float = 0.5,
        model_choices: Mapping[str, ModelAdapter] | None = None,
    ) -> None:
        self.skills = skills
        self.tools = tools if tools is not None else default_registry()
        self.model = model
        # Models a person may pick per request (MODEL_CHOICES), by id; see `with_model`.
        self.model_choices = dict(model_choices or {})
        self.traces_dir = Path(traces_dir) if traces_dir else None
        # With a key, traces are written encrypted (`*.json.enc`); see heipy.encryption.
        self.traces_key = encryption.check_key(traces_key) if traces_key else None
        self.redact = Redactor(secrets)
        self._executor = WorkflowExecutor(
            self.tools, self.model, self.redact, retry_delay_s=retry_delay_s
        )

    @classmethod
    def from_env(
        cls, env: Mapping[str, str] | None = None, *, tools: ToolRegistry | None = None
    ) -> Runtime:
        """Configure from environment variables (see .env.example)."""
        env = os.environ if env is None else env
        traces = env.get("HEIPY_TRACES_DIR")
        traces_key = (env.get(encryption.KEY_ENV) or "").strip() or None
        choices = choices_from_env(env)
        model = next(iter(choices.values())) if choices else adapter_from_env(env)
        return cls(
            SkillRegistry.discover(Path(env.get("HEIPY_SKILLS_DIR", "skills"))),
            tools=tools,
            model=model,
            model_choices=choices,
            traces_dir=Path(traces) if traces else None,
            traces_key=traces_key,
            secrets=[
                env.get("MODEL_API_KEY", ""),
                env.get("ANTHROPIC_API_KEY", ""),
                traces_key or "",
            ],
        )

    def with_model(self, model_id: str | None) -> Runtime:
        """This runtime with another of its model choices; itself for None or the default.

        Raises ValueError for an id that is not in MODEL_CHOICES: a request can never name
        an arbitrary model.
        """
        if model_id is None or (self.model is not None and model_id == self.model.model_id):
            return self
        adapter = self.model_choices.get(model_id)
        if adapter is None:
            raise ValueError(f"Model '{model_id}' is not offered (MODEL_CHOICES)")
        other = copy.copy(self)
        other.model = adapter
        other._executor = copy.copy(self._executor)
        other._executor.model = adapter
        return other

    # ----------------------------------------------------------------- inspection

    def list_skills(self) -> list[Skill]:
        return self.skills.list()

    def routable_skills(self) -> list[Skill]:
        """Skills automatic routing may choose: community skills are only opened on purpose,
        and a community skill past its review date is withdrawn (`heipy.community`)."""
        return [s for s in self.skills.list() if community.routable(s)]

    def get_skill(self, name: str) -> Skill:
        return self.skills.get(name)

    def validate_skill(self, name: str) -> list[str]:
        """Checks that need the tool registry: tools exist and permissions are compatible."""
        skill = self.skills.get(name)
        problems: list[str] = []
        for tool_id in skill.spec.tools:
            if tool_id not in self.tools:
                problems.append(f"Tool '{tool_id}' is not registered in the runtime")
                continue
            try:
                self.tools.check_allowed(self.tools.get(tool_id), skill.spec.permissions)
            except HeipyError as exc:
                problems.append(str(exc))
        try:
            catalog.forms(skill)
        except ValueError as exc:
            problems.append(f"Input schema cannot become a form: {exc}")
        return problems

    # ----------------------------------------------------------------- execution

    def _check_inputs(self, skill: Skill, inputs: Any) -> dict[str, Any]:
        if not isinstance(inputs, dict):
            raise InputValidationError("Inputs must be a JSON object")
        if len(json.dumps(inputs, default=str)) > MAX_INPUT_BYTES:
            raise InputValidationError(f"Inputs exceed {MAX_INPUT_BYTES} bytes")
        if skill.input_schema is not None:
            errors = list(Draft202012Validator(skill.input_schema).iter_errors(inputs))
            if errors:
                raise InputValidationError(
                    "; ".join(
                        f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors
                    )
                )
        return inputs

    async def run_skill(
        self,
        name: str,
        inputs: dict[str, Any] | None = None,
        *,
        explain: bool = True,
        request: str | None = None,
        style: ExplainStyle = "standard",
    ) -> RunResult:
        """Run one skill explicitly, without asking the model to choose it.

        `explain=False` skips every model step and returns deterministic results only.
        `style="simple"` asks text steps for a plain-language explanation (same data, same
        number check); structured extraction steps ignore it.
        `request` (the user's own words, if any) is shown to model steps for context and
        answer language; it is never used as data.
        Raises for caller errors (unknown or invalid skill, invalid inputs, missing tools).
        Execution failures are returned as a RunResult with status "failed".
        """
        skill = self.skills.get(name)
        inputs = self._check_inputs(skill, inputs or {})
        problems = self.validate_skill(name)
        if problems:
            raise SkillError(f"Skill '{name}' cannot run in this runtime", problems)

        run_id = uuid.uuid4().hex
        trace = RunTrace(run_id=run_id, skill=skill.name, inputs=self.redact(preview(inputs)))
        trace.steps.append(StepTrace(id="validate_inputs", type="input", attempts=1))
        clock = Stopwatch()

        if skill.spec.workflow:
            run = await self._executor.run(
                skill, inputs, trace, explain=explain, request=request, style=style
            )
            outputs, sources, answer = run.outputs, run.sources, run.answer
            error = run.error
            failed = run.failed_step is not None
            partial = bool(run.optional_failures)
        else:
            outputs, sources, answer, error, failed, partial = await self._answer_only(
                skill, inputs, trace, explain
            )

        status: RunStatus = "failed" if failed else "partial" if partial else "success"
        trace.status, trace.error, trace.duration_ms = status, error, clock.ms
        trace.sources = [s.model_dump(mode="json") for s in sources]
        result = RunResult(
            run_id=run_id,
            skill=skill.name,
            status=status,
            data=self._result_data(skill, outputs),
            answer=answer,
            outputs=outputs,
            sources=sources,
            error=error,
            trace=trace,
        )
        self._save_trace(trace, "run")
        return result

    def run_skill_sync(
        self, name: str, inputs: dict[str, Any] | None = None, *, explain: bool = True
    ) -> RunResult:
        return asyncio.run(self.run_skill(name, inputs, explain=explain))

    async def run(
        self, query: str, *, explain: bool = True, style: ExplainStyle = "standard"
    ) -> RunResult:
        """Route a natural-language request to a skill, then run it.

        The model selects a skill (or none) and extracts its inputs; inputs are validated
        and checked against the request deterministically. If no skill fits, or a value is
        missing, nothing runs and the result says why (status "no_match" or
        "needs_clarification"). Prefer `run_skill` when the caller knows the skill.
        """
        if self.model is None:
            raise HeipyError("Automatic routing needs a model (set MODEL_PROVIDER)")
        clock = Stopwatch()
        decision = await Router(self.model).route(query, self.routable_skills())
        route = {
            "skill": decision.skill,
            "inputs": decision.inputs,
            "confidence": decision.confidence,
            "reason": decision.reason,
            "candidates": decision.candidates,
        }
        if decision.status == "ready" and decision.skill is not None:
            result = await self.run_skill(
                decision.skill,
                decision.inputs or {},
                explain=explain,
                request=query,
                style=style,
            )
            result.trace.steps = decision.steps + result.trace.steps
            result.trace.usage = decision.usage.add(result.trace.usage)
            result.trace.duration_ms = clock.ms
            result.route = route
            self._save_trace(result.trace, "route", decision.status)
            return result

        run_id = uuid.uuid4().hex
        answer = decision.clarification or ("None of the available skills can handle this request.")
        status: RunStatus = "no_match" if decision.status == "ready" else decision.status
        trace = RunTrace(
            run_id=run_id,
            skill=decision.skill or "",
            status=status,
            inputs=self.redact(preview({"query": query})),
            steps=decision.steps,
            usage=decision.usage,
            duration_ms=clock.ms,
            error=decision.reason if decision.status == "no_match" else decision.clarification,
        )
        self._save_trace(trace, "route", decision.status)
        return RunResult(
            run_id=run_id,
            skill=decision.skill or "",
            status=status,
            answer=answer,
            route=route,
            trace=trace,
        )

    async def prefill(self, query: str, *, skill: str | None = None) -> Draft:
        """Choose a skill (unless `skill` is given) and fill its form from `query`,
        without running anything. The draft says where each value comes from and what
        deserves a second look; run the confirmed values with `run_skill`."""
        if self.model is None:
            raise HeipyError("Pre-filling a form needs a model (set MODEL_PROVIDER)")
        router = Router(self.model)
        chosen = self.skills.get(skill) if skill is not None else None
        decision = await router.route(query, self.routable_skills(), chosen=chosen)
        picked = self.skills.get(decision.skill) if decision.skill else None
        return prefill.draft_from_decision(decision, picked, today=router.today)

    async def prefill_document(
        self,
        doc: documents.Document,
        *,
        instruction: str | None = None,
        skill: str | None = None,
        operation: str | None = None,
        columns: documents.Columns | None = None,
    ) -> Draft:
        """Fill a form from a document, without running anything.

        Python reads the document first (`documents.deterministic_fill`); the model is
        asked only to choose the skill when none is given, and to extract values when
        Python cannot. Every value says where it was found ("row 3", "page 2")."""
        info = doc.model_dump(include={"name", "kind", "size", "sha256"})
        chosen = self.skills.get(skill) if skill is not None else None
        steps: list[StepTrace] = []
        usage = Usage()
        router = (
            Router(
                self.model,
                max_query_chars=documents.MAX_MODEL_CHARS + MAX_QUERY_CHARS + 200,
                check_unused=False,
            )
            if self.model is not None
            else None
        )
        if chosen is None:
            if router is None:
                raise HeipyError("Choosing a skill for a document needs a model")
            head = f"{instruction.strip()}\n\n" if instruction and instruction.strip() else ""
            excerpt = f"{head}Document '{doc.name}' ({doc.kind}):\n{doc.text[:2000]}"
            selection = await router.select(excerpt, self.routable_skills())
            steps, usage = selection.steps, selection.usage
            if selection.skill is None:
                return prefill.Draft(
                    status="no_match",
                    query=instruction or "",
                    document=info,
                    reason=selection.reason,
                    candidates=selection.candidates,
                    steps=steps,
                    usage=usage,
                )
            chosen = self.skills.get(selection.skill)

        clock = Stopwatch()
        fill = documents.deterministic_fill(chosen, doc, operation, columns)
        if (
            fill is not None
            and fill.method == "whole document"
            and router is not None
            and operation is None
            and instruction
            and instruction.strip()
            and len(catalog.forms(chosen)) > 1
        ):
            # A question about a whole file ("totals per client"): Python passes the file,
            # the model only reads the header and a few rows to name the operation and the
            # columns. The file itself never goes to the model.
            return await self._prefill_with_file(chosen, doc, fill, instruction, router, info)
        if fill is not None:
            steps.append(
                StepTrace(
                    id="document_fill",
                    type="validate",
                    status="success",
                    attempts=1,
                    duration_ms=clock.ms,
                    output_preview={"method": fill.method, "fields": len(fill.fields)},
                )
            )
            doubts = prefill.doubts_of(fill.form, fill.values, fill.fields)
            return prefill.Draft(
                status="review" if doubts else "ready",
                query=instruction or "",
                skill=chosen.name,
                operation=fill.form.operation,
                values=fill.values,
                display=catalog.to_display(fill.form, fill.values),
                fields=fill.fields,
                doubts=doubts,
                form=fill.form,
                document=info,
                steps=steps,
                usage=usage,
            )
        # A table whose headers do not name the fields: the person says which column holds
        # what, and Python reads the cells. More reliable than a model reading the rows.
        choice = documents.column_choice(chosen, doc, operation)
        if choice is not None:
            form, columns_needed = choice
            return prefill.Draft(
                status="columns",
                query=instruction or "",
                skill=chosen.name,
                operation=form.operation,
                form=form,
                document=info,
                columns=columns_needed,
                steps=steps,
                usage=usage,
            )
        qr = documents.qr_fill(chosen, doc, operation)
        if router is None:
            if qr is not None:  # the Swiss QR Code alone; the person adds the rest
                return prefill.Draft(
                    status="review",
                    query=instruction or "",
                    skill=chosen.name,
                    operation=qr.form.operation,
                    values=qr.values,
                    display=catalog.to_display(qr.form, qr.values),
                    fields=qr.fields,
                    doubts=prefill.doubts_of(qr.form, qr.values, qr.fields),
                    form=qr.form,
                    document=info,
                    steps=steps,
                    usage=usage,
                )
            raise HeipyError(
                f"Python cannot read this document into '{chosen.name}' and no model is set"
            )
        text = documents.model_text(doc, instruction)
        decision = await router.route(text, [], chosen=chosen)
        decision.steps = steps + decision.steps
        decision.usage = usage.add(decision.usage)
        draft = prefill.draft_from_decision(decision, chosen, today=router.today, origin="document")
        draft.query, draft.document = instruction or "", info
        own = (instruction or "").lower()
        for f in draft.fields:
            if f.evidence and f.origin == "document":
                f.location = documents.locate(doc, f.evidence)
                if f.location is None and f.evidence.lower() in own:
                    f.origin = "request"
        if qr is not None and draft.form is not None and draft.skill == chosen.name:
            # Python's reading of the QR code fills what the model left empty; a value the
            # model read from the text stays, so the check can compare the two.
            added = [f for f in qr.fields if draft.values.get(f.path) in (None, "", [])]
            for f in added:
                draft.values[f.path] = f.value
            draft.fields = [f for f in draft.fields if f.path not in {a.path for a in added}]
            draft.fields += added
            draft.display = catalog.to_display(draft.form, draft.values)
            draft.doubts = [d for d in draft.doubts if d.kind != "missing"] + [
                d
                for d in prefill.doubts_of(draft.form, draft.values, draft.fields)
                if d.kind == "missing"
            ]
            if not draft.doubts and draft.status == "review":
                draft.status = "ready"
        return draft

    async def _prefill_with_file(
        self,
        chosen: Skill,
        doc: documents.Document,
        fill: documents.DocumentFill,
        instruction: str,
        router: Router,
        info: dict[str, Any],
    ) -> Draft:
        source = fill.fields[0]
        target = source.path
        content = fill.values[target]
        text = documents.preview_text(doc, content, target, instruction)
        decision = await router.route(text, [], chosen=chosen)
        if decision.inputs is not None:
            decision.inputs = {**decision.inputs, target: content}
        draft = prefill.draft_from_decision(decision, chosen, today=router.today, origin="document")
        draft.query, draft.document = instruction, info
        if draft.form is not None and draft.values:
            draft.fields = [f for f in draft.fields if f.path != target] + [source]
            draft.display = catalog.to_display(draft.form, draft.values)
        return draft

    # ----------------------------------------------------------------- helpers

    async def _answer_only(
        self, skill: Skill, inputs: dict[str, Any], trace: RunTrace, explain: bool
    ) -> tuple[dict[str, StepOutput], list[Any], str | None, str | None, bool, bool]:
        """Knowledge (or tool-level) skill without workflow: one model call with SKILL.md."""
        step = StepTrace(id="answer", type="llm")
        trace.steps.append(step)
        if not explain or self.model is None:
            step.status = "skipped"
            reason = "model disabled" if not explain else "no model configured"
            step.error = reason
            return {}, [], None, f"Skill '{skill.name}' has no workflow and {reason}", True, False
        question = inputs.get("question")
        if not isinstance(question, str) or not question.strip():
            raise InputValidationError("Skills without a workflow need a 'question' string input")
        clock = Stopwatch()
        try:
            response = await self.model.generate(
                ModelRequest(
                    messages=[
                        Message(role="system", content=f"{LLM_GUARDRAILS}\n\n{skill.body}"),
                        Message(role="user", content=question),
                    ],
                    temperature=0,  # the provider's default may be 1 (Infomaniak)
                )
            )
        except Exception as exc:
            step.status, step.error, step.duration_ms = "failed", self.redact(str(exc)), clock.ms
            return {}, [], None, step.error, True, False
        step.duration_ms, step.attempts = clock.ms, 1
        step.usage, step.model = response.usage, response.model
        trace.usage = trace.usage.add(response.usage)
        outputs = {"answer": StepOutput(kind=ValueKind.GENERATED, value=response.text)}
        return outputs, [], response.text, None, False, False

    @staticmethod
    def _result_data(skill: Skill, outputs: dict[str, StepOutput]) -> Any:
        if skill.spec.result:
            out = outputs.get(skill.spec.result)
            return out.value if out else None
        for out in reversed(list(outputs.values())):
            if out.kind in (ValueKind.COMPUTED, ValueKind.RETRIEVED):
                return out.value
        return None

    def _save_trace(self, trace: RunTrace, event: str, route: str | None = None) -> None:
        failed = next((s for s in trace.steps if s.status == "failed"), None)
        log.event(
            event,
            run_id=trace.run_id,
            skill=trace.skill,
            status=trace.status,
            route=route,
            ms=round(trace.duration_ms, 1),
            steps=len(trace.steps),
            failed_step=failed.id if failed else None,
            input_tokens=trace.usage.input_tokens,
            output_tokens=trace.usage.output_tokens,
            cost=trace.usage.estimated_cost,
        )
        if self.traces_dir is None:
            return
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{trace.started_at:%Y%m%dT%H%M%S}-{trace.skill}-{trace.run_id[:8]}"
        data = trace.model_dump_json(indent=2).encode("utf-8")
        if self.traces_key:
            (self.traces_dir / f"{stem}{encryption.SUFFIX}").write_bytes(
                encryption.encrypt(data, self.traces_key)
            )
        else:
            (self.traces_dir / f"{stem}.json").write_bytes(data)
