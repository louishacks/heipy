"""HTTP API for the skill library (FastAPI, optional `api` extra).

The API exposes what a client needs to show the library, pre-fill a form and compute:

    GET  /health                       skills loaded, model configured or not
    GET  /privacy                      what the server keeps, where content goes
    GET  /skills?category=&q=          skill cards (q: keyword search, no model)
    GET  /skills/{name}                card and forms of one skill
    GET  /skills/{name}/form?operation= one form
    POST /prefill                      {query, skill?} -> draft (model chooses and fills)
    POST /prefill/document             file (+ instruction, skill, operation) -> draft
    POST /skills/{name}/run            confirmed values -> result with sources

Nothing is computed before the person confirms: `/prefill*` only return drafts, and
`/run` takes the values as confirmed (typed percentages are converted back to ratios).
Model keys stay on the server (`Runtime.from_env`); the budget cap of the model adapter
applies to every pre-fill. Paths to server files are refused: a skill that reads files
gets its data from an uploaded document instead (`path` inputs are hidden and rejected).

API keys, rate limits, body size and headers come from `peritus.security`
(`PERITUS_API_*` variables, all optional). The API keeps no content: run traces are off
unless `PERITUS_API_KEEP_TRACES` is set, uploads are read in memory, nothing is logged.

Run with: `uv run --extra api uvicorn peritus.api:app --no-access-log` (configured from
`.env`); see docs/deployment-security.md for a public deployment.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from peritus import catalog, documents, prefill
from peritus.config import load_env
from peritus.errors import InputValidationError, PeritusError, SkillNotFoundError
from peritus.runtime import Runtime
from peritus.security import SecurityMiddleware, SecuritySettings, privacy_info
from peritus.skills import Skill

FILE_FIELD = "path"  # input of file-reading skills that names a file on the server
MAX_UPLOAD = documents.MAX_BYTES


class PrefillBody(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    skill: str | None = None


class RunBody(BaseModel):
    values: dict[str, Any]
    operation: str | None = None
    as_typed: bool = True  # values as shown in the form: percentages, not ratios
    explain: bool = True
    request: str | None = Field(default=None, max_length=4000)  # the person's own words
    proposed: dict[str, Any] | None = None  # the draft's values, to record the edits


def _reads_files(skill: Skill) -> bool:
    return skill.spec.permissions.filesystem


def _public_form(skill: Skill, form: catalog.Form) -> catalog.Form:
    if not _reads_files(skill):
        return form
    fields = [f for f in form.fields if f.name != FILE_FIELD]
    schema = dict(form.json_schema)
    schema["properties"] = {
        k: v for k, v in (schema.get("properties") or {}).items() if k != FILE_FIELD
    }
    return form.model_copy(update={"fields": fields, "json_schema": schema})


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def create_app(
    runtime: Runtime,
    *,
    cors_origins: list[str] | None = None,
    security: SecuritySettings | None = None,
    privacy: dict[str, Any] | None = None,
) -> FastAPI:
    security = security or SecuritySettings()
    api = FastAPI(
        title="Peritus",
        summary="Skill library: forms, pre-filled drafts and sourced, verified results.",
        version="0.1.0",
    )
    # Added first, so CORS (added after) wraps it: a 401 or 429 still carries CORS headers.
    api.add_middleware(SecurityMiddleware, settings=security)
    if cors_origins:
        api.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Authorization", "X-API-Key"],
            expose_headers=["Retry-After"],
        )
    privacy = privacy if privacy is not None else privacy_info({}, security)

    def skill_or_404(name: str) -> Skill:
        try:
            return runtime.get_skill(name)
        except SkillNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "skills": len(runtime.list_skills()),
            "invalid_skills": sorted(runtime.skills.errors),
            "model": runtime.model.model_id if runtime.model is not None else None,
        }

    @api.get("/privacy")
    def get_privacy() -> dict[str, Any]:
        return privacy

    @api.get("/skills")
    def list_skills(category: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
        skills = runtime.list_skills()
        cards = catalog.search(q, skills, limit=50) if q else catalog.catalog(skills)
        return [_dump(c) for c in cards if category is None or c.category == category]

    @api.get("/skills/{name}")
    def get_skill(name: str) -> dict[str, Any]:
        skill = skill_or_404(name)
        return {
            "card": _dump(catalog.card(skill)),
            "forms": [_dump(_public_form(skill, f)) for f in catalog.forms(skill)],
        }

    @api.get("/skills/{name}/form")
    def get_form(name: str, operation: str | None = None) -> dict[str, Any]:
        skill = skill_or_404(name)
        try:
            return _dump(_public_form(skill, catalog.form(skill, operation)))
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc

    def need_model() -> None:
        if runtime.model is None:
            raise HTTPException(503, "No model is configured (MODEL_PROVIDER)")

    def public_draft(draft: prefill.Draft) -> dict[str, Any]:
        if draft.form is not None and draft.skill is not None:
            draft = draft.model_copy(
                update={"form": _public_form(runtime.get_skill(draft.skill), draft.form)}
            )
        return _dump(draft)

    @api.post("/prefill")
    async def prefill_query(body: PrefillBody) -> dict[str, Any]:
        need_model()
        if body.skill is not None:
            skill_or_404(body.skill)
        try:
            draft = await runtime.prefill(body.query, skill=body.skill)
        except (ValueError, InputValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except PeritusError as exc:
            raise HTTPException(502, str(exc)) from exc
        return public_draft(draft)

    @api.post("/prefill/document")
    async def prefill_document(
        file: Annotated[UploadFile, File()],
        instruction: Annotated[str | None, Form(max_length=4000)] = None,
        skill: Annotated[str | None, Form()] = None,
        operation: Annotated[str | None, Form()] = None,
    ) -> dict[str, Any]:
        if skill is not None:
            skill_or_404(skill)
        data = await file.read(MAX_UPLOAD + 1)
        try:
            # Parsing is CPU-bound (PDF): keep it off the event loop.
            doc = await run_in_threadpool(documents.read_document, file.filename or "upload", data)
            draft = await runtime.prefill_document(
                doc, instruction=instruction, skill=skill, operation=operation
            )
        except (ValueError, InputValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except PeritusError as exc:
            status = 503 if runtime.model is None else 502
            raise HTTPException(status, str(exc)) from exc
        return public_draft(draft)

    @api.post("/skills/{name}/run")
    async def run(name: str, body: RunBody) -> dict[str, Any]:
        skill = skill_or_404(name)
        values = dict(body.values)
        if _reads_files(skill) and values.get(FILE_FIELD) is not None:
            raise HTTPException(403, "Files on the server cannot be read: upload the document")
        if body.as_typed:
            try:
                form = catalog.form(skill, body.operation or values.get("operation"))
            except KeyError as exc:
                raise HTTPException(422, exc.args[0]) from exc
            values = catalog.from_display(form, values)
        errors = catalog.field_errors(skill.input_schema, values)
        if errors:
            raise HTTPException(422, {"errors": [_dump(e) for e in errors]})
        try:
            result = await runtime.run_skill(
                name, values, explain=body.explain, request=body.request
            )
        except PeritusError as exc:
            raise HTTPException(422, str(exc)) from exc
        edits = prefill.edits(body.proposed, values) if body.proposed is not None else None
        return {"result": result.model_dump(mode="json"), "inputs": values, "edits": edits}

    return api


def _app_from_env() -> FastAPI:
    env = load_env()
    origins = [o.strip() for o in env.get("PERITUS_API_CORS_ORIGINS", "").split(",") if o.strip()]
    security = SecuritySettings.from_env(env)
    runtime = Runtime.from_env(env)
    if not security.keep_traces:
        runtime.traces_dir = None  # traces hold the person's values: not kept by the API
    return create_app(
        runtime, cors_origins=origins, security=security, privacy=privacy_info(env, security)
    )


def __getattr__(name: str) -> Any:
    # `uvicorn peritus.api:app` builds the app on first access, so importing the module
    # (tests, tooling) never reads .env or starts a model adapter.
    if name == "app":
        return _app_from_env()
    raise AttributeError(name)


__all__ = ["create_app"]
