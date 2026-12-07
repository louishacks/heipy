"""The Peritus runtime: load skills, validate inputs, run workflows, return structured results."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from peritus import catalog, prefill
from peritus.errors import InputValidationError, PeritusError, SkillError
from peritus.models import ModelAdapter, adapter_from_env
from peritus.models.base import Message, ModelRequest
from peritus.result import RunResult, StepOutput, ValueKind
from peritus.routing import Router
from peritus.skills import Skill, SkillRegistry
from peritus.tools import ToolRegistry, default_registry
from peritus.trace import Redactor, RunTrace, StepTrace, Stopwatch, preview
from peritus.workflow import LLM_GUARDRAILS, WorkflowExecutor

MAX_INPUT_BYTES = 1_000_000


class Runtime:
    def __init__(
        self,
        skills: SkillRegistry,
        tools: ToolRegistry | None = None,
        model: ModelAdapter | None = None,
        *,
        traces_dir: Path | None = None,
        secrets: list[str] | None = None,
        retry_delay_s: float = 0.5,
    ) -> None:
        self.skills = skills
        self.tools = tools if tools is not None else default_registry()
        self.model = model
        self.traces_dir = Path(traces_dir) if traces_dir else None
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
        traces = env.get("PERITUS_TRACES_DIR")
        return cls(
            SkillRegistry.discover(Path(env.get("PERITUS_SKILLS_DIR", "skills"))),
            tools=tools,
            model=adapter_from_env(env),
            traces_dir=Path(traces) if traces else None,
            secrets=[env.get("MODEL_API_KEY", ""), env.get("ANTHROPIC_API_KEY", "")],
        )

    # ----------------------------------------------------------------- inspection

    def list_skills(self) -> list[Skill]:
        return self.skills.list()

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
            except PeritusError as exc:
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
    ) -> RunResult:
        """Run one skill explicitly, without asking the model to choose it.

        `explain=False` skips every model step and returns deterministic results only.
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
            run = await self._executor.run(skill, inputs, trace, explain=explain, request=request)
            outputs, sources, answer = run.outputs, run.sources, run.answer
            error = run.error
            failed = run.failed_step is not None
            partial = bool(run.optional_failures)
        else:
            outputs, sources, answer, error, failed, partial = await self._answer_only(
                skill, inputs, trace, explain
            )

        status = "failed" if failed else "partial" if partial else "success"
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
        self._save_trace(trace)
        return result

    def run_skill_sync(
        self, name: str, inputs: dict[str, Any] | None = None, *, explain: bool = True
    ) -> RunResult:
        return asyncio.run(self.run_skill(name, inputs, explain=explain))

    async def run(self, query: str, *, explain: bool = True) -> RunResult:
        """Route a natural-language request to a skill, then run it.

        The model selects a skill (or none) and extracts its inputs; inputs are validated
        and checked against the request deterministically. If no skill fits, or a value is
        missing, nothing runs and the result says why (status "no_match" or
        "needs_clarification"). Prefer `run_skill` when the caller knows the skill.
        """
        if self.model is None:
            raise PeritusError("Automatic routing needs a model (set MODEL_PROVIDER)")
        clock = Stopwatch()
        decision = await Router(self.model).route(query, self.skills.list())
        route = {
            "skill": decision.skill,
            "inputs": decision.inputs,
            "confidence": decision.confidence,
            "reason": decision.reason,
            "candidates": decision.candidates,
        }
        if decision.status == "ready" and decision.skill is not None:
            result = await self.run_skill(
                decision.skill, decision.inputs or {}, explain=explain, request=query
            )
            result.trace.steps = decision.steps + result.trace.steps
            result.trace.usage = decision.usage.add(result.trace.usage)
            result.trace.duration_ms = clock.ms
            result.route = route
            self._save_trace(result.trace)
            return result

        run_id = uuid.uuid4().hex
        answer = decision.clarification or ("None of the available skills can handle this request.")
        trace = RunTrace(
            run_id=run_id,
            skill=decision.skill or "",
            status=decision.status,
            inputs=self.redact(preview({"query": query})),
            steps=decision.steps,
            usage=decision.usage,
            duration_ms=clock.ms,
            error=decision.reason if decision.status == "no_match" else decision.clarification,
        )
        self._save_trace(trace)
        return RunResult(
            run_id=run_id,
            skill=decision.skill or "",
            status=decision.status,
            answer=answer,
            route=route,
            trace=trace,
        )

    async def prefill(self, query: str, *, skill: str | None = None) -> prefill.Draft:
        """Choose a skill (unless `skill` is given) and fill its form from `query`,
        without running anything. The draft says where each value comes from and what
        deserves a second look; run the confirmed values with `run_skill`."""
        if self.model is None:
            raise PeritusError("Pre-filling a form needs a model (set MODEL_PROVIDER)")
        router = Router(self.model)
        chosen = self.skills.get(skill) if skill is not None else None
        decision = await router.route(query, self.skills.list(), chosen=chosen)
        picked = self.skills.get(decision.skill) if decision.skill else None
        return prefill.draft_from_decision(decision, picked, today=router.today)

    # ----------------------------------------------------------------- helpers

    async def _answer_only(
        self, skill: Skill, inputs: dict[str, Any], trace: RunTrace, explain: bool
    ) -> tuple[dict[str, StepOutput], list, str | None, str | None, bool, bool]:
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
                    ]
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

    def _save_trace(self, trace: RunTrace) -> None:
        if self.traces_dir is None:
            return
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        path = (
            self.traces_dir
            / f"{trace.started_at:%Y%m%dT%H%M%S}-{trace.skill}-{trace.run_id[:8]}.json"
        )
        path.write_text(trace.model_dump_json(indent=2), encoding="utf-8")
