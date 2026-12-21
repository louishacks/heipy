"""HTTP API for the skill library (FastAPI, optional `api` extra).

The API exposes what a client needs to show the library, pre-fill a form and compute:

    GET  /health                       skills loaded, model configured or not
    GET  /privacy                      what the server keeps, where content goes
    GET  /skills?category=&q=&lang=    skill cards (q: keyword search, no model)
    GET  /skills/{name}?lang=          card and forms of one skill (lang: fr, de, it, en)
    GET  /skills/{name}/form?operation=&lang= one form
    POST /prefill                      {query, skill?} -> draft (model chooses and fills)
    POST /prefill/document             file (+ instruction, skill, operation) -> draft
    POST /skills/{name}/run            confirmed values -> result with sources
                                       (style "simple": plain-language explanation;
                                       `phrases`: the tools' English sentences in
                                       fr/de/it, see heipy.phrases)
    POST /share                        confirmed values -> stateless share token
    POST /share/open                   token -> the run again, recomputed
    GET  /letters                      letter templates and their input schemas
    POST /letters/render               a Letter (from a skill) -> PDF
    POST /letters/{template}           template values -> PDF (?format=json: letter + notes)
    POST /qr-bill/pdf                  QR-bill data (+ invoice header) -> A4 PDF with payment part
    POST /prereview/export?format=     closing pre-review -> PDF note to sign or Excel workbook
    POST /prereview/reminder           closing pre-review -> reminder email to the client (text)
    POST /prereview/read               one Excel or PDF file -> its text (CSV for a sheet)
    POST /prereview/sort               paths + first characters of dropped files -> client files
    POST /calendar                     deadlines -> .ics file
    GET  /community/example            a complete community skill draft (Skill Creator)
    POST /community/check              community skill draft -> problems, tests, GitHub links
    POST /community/preview            draft + values -> result of every step (live preview)
    GET  /  and  /static/*             the Playground (static files in `heipy/web`)
    GET  /{lang}/, /{lang}/skills/{name}, /{lang}/journeys/{id}, /{lang}/create
                                       server-rendered pages (heipy.pages), fr/de/it/en
    GET  /embed/{name}?lang=           one calculator alone, for an iframe (widget.js)
    GET  /sitemap.xml, /robots.txt     for search engines

Nothing is computed before the person confirms: `/prefill*` only return drafts, and
`/run` takes the values as confirmed (typed percentages are converted back to ratios).
Model keys stay on the server (`Runtime.from_env`); the budget cap of the model adapter
applies to every pre-fill. Paths to server files are refused: a skill that reads files
gets its data from an uploaded document instead (`path` inputs are hidden and rejected).

API keys, rate limits, body size and headers come from `heipy.security`
(`HEIPY_API_*` variables, all optional). The API keeps no content: run traces are off
unless `HEIPY_API_KEEP_TRACES` is set, uploads are read in memory, nothing is logged.

Run with: `uv run --extra api uvicorn heipy.api:app --no-access-log` (configured from
`.env`); see docs/deployment-security.md for a public deployment.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from heipy import (
    catalog,
    community,
    contact,
    documents,
    dossier_export,
    dossier_files,
    ics,
    landing,
    letter_templates,
    letters,
    log,
    pages,
    phrases,
    prefill,
    qr_pdf,
    scoreboard,
    share,
)
from heipy.config import load_env
from heipy.errors import HeipyError, InputValidationError, SkillNotFoundError, ToolError
from heipy.runtime import Runtime
from heipy.security import Limiter, SecurityMiddleware, SecuritySettings, privacy_info
from heipy.skills import Skill
from heipy.workflow import ExplainStyle

# Inputs of file-reading skills that name a file on the server: never set through the API.
FILE_FIELDS = frozenset({"path", "other_path"})
MAX_UPLOAD = documents.MAX_BYTES
WEB_DIR = Path(__file__).parent / "web"  # the Playground: static files, no build step
# Committed run summaries for the Benchmark page (`HEIPY_BENCHMARKS_DIR`).
BENCHMARKS_DIR = Path("benchmarks")


class PrefillBody(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    skill: str | None = None
    model: str | None = Field(default=None, max_length=200)  # one of GET /models


class RunBody(BaseModel):
    values: dict[str, Any]
    operation: str | None = None
    as_typed: bool = True  # values as shown in the form: percentages, not ratios
    explain: bool = True
    request: str | None = Field(default=None, max_length=4000)  # the person's own words
    proposed: dict[str, Any] | None = None  # the draft's values, to record the edits
    style: ExplainStyle = "standard"  # "simple": explain in plain words
    model: str | None = Field(default=None, max_length=200)  # one of GET /models


class ShareBody(BaseModel):
    skill: str
    values: dict[str, Any]
    operation: str | None = None
    as_typed: bool = True


class OpenShareBody(BaseModel):
    token: str = Field(min_length=3, max_length=share.MAX_TOKEN)
    # Off by default: the values in a link are not checked by anyone, and a generated text
    # about them would appear on this site. The recipient can ask for an explanation.
    explain: bool = False
    style: ExplainStyle = "standard"
    model: str | None = Field(default=None, max_length=200)  # one of GET /models


class CommunityBody(BaseModel):
    draft: dict[str, Any]


class PreviewBody(BaseModel):
    draft: dict[str, Any]
    values: dict[str, Any] = Field(default_factory=dict, max_length=50)


class CalendarBody(BaseModel):
    calendar: str = Field(default="Heipy", min_length=1, max_length=100)
    deadlines: list[ics.Deadline] = Field(min_length=1, max_length=ics.MAX_DEADLINES)


def _reads_files(skill: Skill) -> bool:
    return skill.spec.permissions.filesystem


def _public_form(skill: Skill, form: catalog.Form) -> catalog.Form:
    if not _reads_files(skill):
        return form
    fields = [f for f in form.fields if f.name not in FILE_FIELDS]
    schema = dict(form.json_schema)
    schema["properties"] = {
        k: v for k, v in (schema.get("properties") or {}).items() if k not in FILE_FIELDS
    }
    return form.model_copy(update={"fields": fields, "json_schema": schema})


def _columns(text: str | None) -> dict[str, str] | None:
    """The columns chosen by the person, sent as JSON: {"employees/name": "Nom", ...}."""
    if text is None:
        return None
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise HTTPException(422, "columns: not JSON") from exc
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and len(k) <= 200 and len(v) <= 500
        for k, v in value.items()
    ):
        raise HTTPException(422, "columns: an object of strings is expected")
    return value


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def create_app(
    runtime: Runtime,
    *,
    cors_origins: list[str] | None = None,
    web: bool = True,
    security: SecuritySettings | None = None,
    privacy: dict[str, Any] | None = None,
    rate_limiter: Limiter | None = None,
    public_url: str | None = None,
    community_repo: str = community.DEFAULT_REPO,
    benchmarks_dir: Path | None = None,
    contact_sender: Callable[[contact.Message], None] | None = None,
) -> FastAPI:
    security = security or SecuritySettings()
    api = FastAPI(
        title="Heipy",
        summary="Skill library: forms, pre-filled drafts and sourced, verified results.",
        version="0.1.0",
    )
    # Added first, so CORS (added after) wraps it: a 401 or 429 still carries CORS headers.
    api.add_middleware(
        SecurityMiddleware,
        settings=security,
        limiter=rate_limiter,
        model_configured=runtime.model is not None,
    )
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
            skill = runtime.get_skill(name)
        except SkillNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        if not community.listed(skill):
            raise HTTPException(404, f"Skill '{name}' is withdrawn until its rules are reviewed")
        return skill

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "skills": len(runtime.list_skills()),
            "invalid_skills": sorted(runtime.skills.errors),
            "model": runtime.model.model_id if runtime.model is not None else None,
        }

    @api.get("/models")
    def list_models() -> dict[str, Any]:
        """The models a person may pick (MODEL_CHOICES); the default first."""
        default = runtime.model.model_id if runtime.model is not None else None
        ids = list(runtime.model_choices) or ([default] if default else [])
        return {
            "default": default,
            "choices": [{"id": i, "label": i.rsplit("/", 1)[-1]} for i in ids],
        }

    def runtime_for(model_id: str | None) -> Runtime:
        try:
            return runtime.with_model(model_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @api.get("/privacy")
    def get_privacy() -> dict[str, Any]:
        return privacy

    @api.get("/skills")
    def list_skills(
        category: str | None = None,
        q: str | None = None,
        lang: str | None = None,
        trust: str | None = None,
    ) -> list[dict[str, Any]]:
        skills = [
            s
            for s in runtime.list_skills()
            if community.listed(s) and trust in (None, community.trust(s))
        ]
        cards = catalog.search(q, skills, limit=50) if q else catalog.catalog(skills)
        by_name = {s.name: s for s in skills}
        return [
            _dump(catalog.localize_card(by_name[c.name], c, lang))
            for c in cards
            if category is None or c.category == category
        ]

    @api.get("/skills/{name}")
    def get_skill(name: str, lang: str | None = None) -> dict[str, Any]:
        skill = skill_or_404(name)
        return {
            "card": _dump(catalog.localize_card(skill, catalog.card(skill), lang)),
            "example": catalog.ask_example(skill.name, lang),
            "forms": [
                _dump(_public_form(skill, catalog.localize_form(skill, f, lang)))
                for f in catalog.forms(skill)
            ],
        }

    @api.get("/skills/{name}/form")
    def get_form(
        name: str, operation: str | None = None, lang: str | None = None
    ) -> dict[str, Any]:
        skill = skill_or_404(name)
        try:
            form = catalog.localize_form(skill, catalog.form(skill, operation), lang)
            return _dump(_public_form(skill, form))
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
            draft = await runtime_for(body.model).prefill(body.query, skill=body.skill)
        except (ValueError, InputValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except HeipyError as exc:
            raise HTTPException(502, str(exc)) from exc
        return public_draft(draft)

    @api.post("/prefill/document")
    async def prefill_document(
        file: Annotated[UploadFile, File()],
        instruction: Annotated[str | None, Form(max_length=4000)] = None,
        skill: Annotated[str | None, Form()] = None,
        operation: Annotated[str | None, Form()] = None,
        columns: Annotated[str | None, Form(max_length=20_000)] = None,
        model: Annotated[str | None, Form(max_length=200)] = None,
    ) -> dict[str, Any]:
        rt = runtime_for(model)
        if skill is not None:
            skill_or_404(skill)
        chosen = _columns(columns)
        data = await file.read(MAX_UPLOAD + 1)
        try:
            # Parsing is CPU-bound (PDF): keep it off the event loop.
            doc = await run_in_threadpool(documents.read_document, file.filename or "upload", data)
            draft = await rt.prefill_document(
                doc, instruction=instruction, skill=skill, operation=operation, columns=chosen
            )
        except (ValueError, InputValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except HeipyError as exc:
            status = 503 if runtime.model is None else 502
            raise HTTPException(status, str(exc)) from exc
        return public_draft(draft)

    def confirmed_values(
        skill: Skill, values: dict[str, Any], operation: str | None, as_typed: bool
    ) -> dict[str, Any]:
        values = dict(values)
        if _reads_files(skill) and any(values.get(f) is not None for f in FILE_FIELDS):
            raise HTTPException(403, "Files on the server cannot be read: upload the document")
        if as_typed:
            try:
                form = catalog.form(skill, operation or values.get("operation"))
            except KeyError as exc:
                raise HTTPException(422, exc.args[0]) from exc
            values = catalog.from_display(form, values)
        errors = catalog.field_errors(skill.input_schema, values)
        if errors:
            raise HTTPException(422, {"errors": [_dump(e) for e in errors]})
        return values

    def may_explain(http: Request, explain: bool) -> bool:
        # A run let through without a key (HEIPY_API_PUBLIC_RUNS) never calls the model.
        return explain and not getattr(http.state, "heipy_public_run", False)

    async def run_confirmed(
        name: str,
        values: dict[str, Any],
        explain: bool,
        request: str | None,
        style: ExplainStyle,
        model: str | None = None,
    ) -> dict[str, Any]:
        rt = runtime_for(model)
        try:
            result = await rt.run_skill(name, values, explain=explain, request=request, style=style)
        except HeipyError as exc:
            raise HTTPException(422, str(exc)) from exc
        return result.model_dump(mode="json")

    @api.post("/skills/{name}/run")
    async def run(name: str, body: RunBody, http: Request) -> dict[str, Any]:
        skill = skill_or_404(name)
        values = confirmed_values(skill, body.values, body.operation, body.as_typed)
        explain = may_explain(http, body.explain)
        result = await run_confirmed(name, values, explain, body.request, body.style, body.model)
        edits = prefill.edits(body.proposed, values) if body.proposed is not None else None
        return {
            "result": result,
            "inputs": values,
            "edits": edits,
            "phrases": phrases.by_language(result),
        }

    # ------------------------------------------------------------- share links

    @api.post("/share")
    def create_share(body: ShareBody) -> dict[str, Any]:
        skill = skill_or_404(body.skill)
        if _reads_files(skill):
            raise HTTPException(422, "Results computed from a file cannot be shared as a link")
        values = confirmed_values(skill, body.values, body.operation, body.as_typed)
        try:
            token = share.encode(skill.name, values)
        except share.ShareError as exc:
            raise HTTPException(413, str(exc)) from exc
        return {"token": token, "fragment": f"share={token}", "inputs": values}

    @api.post("/share/open")
    async def open_share(body: OpenShareBody, http: Request) -> dict[str, Any]:
        try:
            shared = share.decode(body.token)
        except share.ShareError as exc:
            raise HTTPException(422, str(exc)) from exc
        skill = skill_or_404(shared.skill)
        if _reads_files(skill):
            raise HTTPException(422, "Results computed from a file cannot be shared as a link")
        values = confirmed_values(skill, shared.values, None, as_typed=False)
        explain = may_explain(http, body.explain)
        result = await run_confirmed(skill.name, values, explain, None, body.style, body.model)
        return {
            "result": result,
            "inputs": values,
            "shared_on": shared.shared_on.isoformat(),
            "phrases": phrases.by_language(result),
        }

    # ------------------------------------------------------------- letters

    def pdf_response(letter: letters.Letter, filename: str) -> Response:
        try:
            pdf = letters.render_pdf(letter)
        except letters.LetterError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"'},
        )

    @api.get("/letters")
    def list_letters() -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "title": t.title,
                "schema": t.input_model.model_json_schema(),
                "form": _dump(
                    catalog.form_from_schema(t.name, t.title, t.input_model.model_json_schema())
                ),
            }
            for t in letter_templates.TEMPLATES.values()
        ]

    @api.post("/letters/render")
    def render_letter(letter: letters.Letter) -> Response:
        return pdf_response(letter, "letter")

    @api.post("/letters/{template}", response_model=None)
    def build_letter(
        template: str, values: dict[str, Any], format: Literal["pdf", "json"] = "pdf"
    ) -> Response | dict[str, Any]:
        if template not in letter_templates.TEMPLATES:
            raise HTTPException(404, f"Unknown letter template '{template}'")
        try:
            out = letter_templates.build(template, values)
        except ValueError as exc:  # pydantic ValidationError is a ValueError
            raise HTTPException(422, str(exc)) from exc
        if format == "json":
            check = letters.check(out.letter)
            return {**_dump(out), "check": _dump(check)}
        return pdf_response(out.letter, template)

    # ------------------------------------------------------------- QR-bill PDF

    @api.post("/qr-bill/pdf")
    def qr_bill_pdf(req: qr_pdf.QrPdfRequest) -> Response:
        try:
            pdf = qr_pdf.render(req)
        except ToolError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="qr-bill.pdf"'},
        )

    @api.post("/prereview/export")
    def prereview_export(
        req: dossier_export.ExportRequest, format: Literal["pdf", "xlsx"] = "pdf"
    ) -> Response:
        """The pre-review computed again from the documents, as a file. Nothing is kept."""
        try:
            result = dossier_export.compute(req)
            data = (dossier_export.pdf if format == "pdf" else dossier_export.xlsx)(req, result)
        except ToolError as exc:
            raise HTTPException(422, str(exc)) from exc
        media = {
            "pdf": "application/pdf",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }[format]
        name = f"prereview-{result.year_end.isoformat()}.{format}"
        return Response(
            data,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @api.post("/prereview/read")
    async def prereview_read(file: Annotated[UploadFile, File()]) -> dict[str, str]:
        """An Excel or PDF file as text, for the page to sort and check. Nothing is kept."""
        data = await file.read(MAX_UPLOAD + 1)
        try:
            text = await run_in_threadpool(dossier_files.open_file, file.filename or "upload", data)
        except (ValueError, InputValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"text": text}

    @api.post("/prereview/sort")
    def prereview_sort(req: dossier_files.SortRequest) -> dossier_files.SortResult:
        """What each dropped file is, grouped by client and year. Only file starts are sent."""
        return dossier_files.sort(req)

    @api.post("/prereview/reminder")
    def prereview_reminder(req: dossier_export.ExportRequest) -> dossier_export.Reminder:
        """Missing documents and open questions as an email to read and send. Nothing is kept."""
        try:
            return dossier_export.reminder(req)
        except ToolError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------- calendar

    @api.get("/community/example")
    def community_example() -> dict[str, Any]:
        """A complete community skill draft, to start from in the Skill Creator."""
        data: dict[str, Any] = community.load_text(community.EXAMPLE.read_text(encoding="utf-8"))
        return data

    @api.post("/community/check")
    def community_check(body: CommunityBody) -> dict[str, Any]:
        """Check a community skill draft and run its tests (no model, no network). When it
        is valid, also return its YAML file and the GitHub links to propose it."""
        report = community.check(body.draft)
        out: dict[str, Any] = report.model_dump(mode="json")
        draft, _ = community.parse_draft(body.draft)
        if draft is not None:
            out["proposal"] = community.proposal(draft, repo=community_repo)
        return out

    @api.post("/community/preview")
    def community_preview(body: PreviewBody) -> dict[str, Any]:
        """Run a draft's steps on one set of values (the Skill Creator's live result)."""
        return community.preview(body.draft, body.values)

    @api.post("/calendar")
    def calendar(body: CalendarBody) -> Response:
        text = ics.to_ics(body.deadlines, calendar=body.calendar)
        return Response(
            text,
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'},
        )

    if web:
        # The Playground: GET / and /static/*. It calls the routes above from the browser.
        api.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

        @api.get("/", include_in_schema=False)
        def playground() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

        _add_pages(
            api, runtime, security, public_url, benchmarks_dir or BENCHMARKS_DIR, contact_sender
        )

    return api


def _add_pages(
    api: FastAPI,
    runtime: Runtime,
    security: SecuritySettings,
    public_url: str | None,
    benchmarks_dir: Path,
    contact_sender: Callable[[contact.Message], None] | None = None,
) -> None:
    """Server-rendered pages: home, catalogue, one page per skill and language, journeys,
    pages about the project and their contact form, embeds, sitemap."""
    site = pages.Site(
        runtime.list_skills(), public_form=_public_form, embed_enabled=bool(security.embed_origins)
    )

    examples: dict[str, dict[str, landing.Answer]] = {}

    def base(request: Request) -> str:
        # HEIPY_PUBLIC_URL when set: behind a proxy the request may not know its own URL.
        return (public_url or str(request.base_url)).rstrip("/")

    def html(text: str | None, request: Request, lang: str) -> HTMLResponse:
        if text is None:
            return HTMLResponse(pages.not_found_page(lang, base(request)), status_code=404)
        return HTMLResponse(text)

    # Before /{lang}: these paths would match it.
    @api.get("/sitemap.xml", include_in_schema=False)
    def sitemap(request: Request) -> Response:
        return Response(pages.sitemap(site, base(request)), media_type="application/xml")

    @api.get("/robots.txt", include_in_schema=False)
    def robots(request: Request) -> PlainTextResponse:
        return PlainTextResponse(pages.robots(base(request)))

    @api.get("/{lang}", include_in_schema=False)
    def lang_root(lang: str) -> Response:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return RedirectResponse(f"/{lang}/", status_code=308)

    @api.get("/{lang}/", include_in_schema=False)
    def index(lang: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        board = scoreboard.cached(benchmarks_dir)
        if "answers" not in examples:  # first visit: run the examples once, no model
            examples["answers"] = landing.example_answers(runtime)
        return HTMLResponse(
            landing.home_page(site, board, lang, base(request), examples["answers"])
        )

    @api.get("/{lang}/skills/", include_in_schema=False)
    def catalog_page(lang: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return HTMLResponse(pages.catalog_page(site, lang, base(request)))

    @api.get("/{lang}/skills", include_in_schema=False)
    def catalog_redirect(lang: str) -> Response:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return RedirectResponse(f"/{lang}/skills/", status_code=308)

    @api.get("/{lang}/create", include_in_schema=False)
    def creator(lang: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return HTMLResponse(pages.creator_page(lang, base(request)))

    @api.get("/{lang}/prereview", include_in_schema=False)
    def prereview(lang: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return HTMLResponse(pages.prereview_page(lang, base(request)))

    @api.get("/{lang}/benchmarks", include_in_schema=False)
    def benchmarks(lang: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        board = scoreboard.cached(benchmarks_dir)
        return HTMLResponse(pages.benchmarks_page(board, lang, base(request)))

    @api.get("/{lang}/skills/{name}", include_in_schema=False)
    def skill_page(
        lang: str, name: str, request: Request, journey: str | None = None
    ) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return html(pages.skill_page(site, lang, name, base(request), journey), request, lang)

    @api.get("/{lang}/journeys/{journey_id}", include_in_schema=False)
    def journey_page(lang: str, journey_id: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        return html(pages.journey_page(site, lang, journey_id, base(request)), request, lang)

    @api.post("/{lang}/contact", include_in_schema=False)
    def contact_post(
        lang: str,
        request: Request,
        topic: Annotated[str, Form(max_length=40)] = "",
        name: Annotated[str, Form(max_length=1000)] = "",
        email: Annotated[str, Form(max_length=1000)] = "",
        organisation: Annotated[str, Form(max_length=1000)] = "",
        message: Annotated[str, Form(max_length=20000)] = "",
        website: Annotated[str, Form(max_length=1000)] = "",
    ) -> HTMLResponse:
        if lang not in pages.LANGS or contact_sender is None:
            raise HTTPException(404, "Not found")
        msg = contact.parse(
            {"topic": topic, "name": name, "email": email,
             "organisation": organisation, "message": message}
        )  # fmt: skip
        if msg is None:
            outcome, status = "invalid", 422
        elif website:  # filled only by bots: answer as if sent, send nothing
            outcome, status = "sent", 200
        else:
            try:
                contact_sender(msg)
                outcome, status = "sent", 200
            except Exception as exc:  # SMTP or network: the person may try again later
                log.event("contact_failed", error=type(exc).__name__)
                outcome, status = "failed", 502
        page = landing.contact_result_page(lang, base(request), topic, outcome)
        return HTMLResponse(page, status_code=status)

    @api.get("/embed/{name}", include_in_schema=False)
    def embed(name: str, request: Request, lang: str = "fr") -> HTMLResponse:
        lang = lang if lang in pages.LANGS else "fr"
        return html(pages.embed_page(site, lang, name), request, lang)

    # Last: any other /{lang}/{slug} (after /embed/{name}, which it would match).
    @api.get("/{lang}/{slug}", include_in_schema=False)
    def info_page(lang: str, slug: str, request: Request) -> HTMLResponse:
        if lang not in pages.LANGS:
            raise HTTPException(404, "Not found")
        text = landing.info_page(site, lang, slug, base(request), contact_sender is not None)
        return html(text, request, lang)


def _app_from_env() -> FastAPI:
    env = load_env()
    log.configure(env)
    origins = [o.strip() for o in env.get("HEIPY_API_CORS_ORIGINS", "").split(",") if o.strip()]
    security = SecuritySettings.from_env(env)
    runtime = Runtime.from_env(env)
    if not security.keep_traces:
        runtime.traces_dir = None  # traces hold the person's values: not kept by the API
    elif runtime.traces_dir and not runtime.traces_key:
        raise ValueError(
            "HEIPY_API_KEEP_TRACES needs HEIPY_TRACES_KEY: the API keeps traces only "
            "encrypted (generate a key with `heipy keygen`)"
        )
    return create_app(
        runtime,
        cors_origins=origins,
        security=security,
        privacy=privacy_info(env, security),
        public_url=(env.get("HEIPY_PUBLIC_URL") or "").strip() or None,
        community_repo=(env.get("HEIPY_COMMUNITY_REPO") or "").strip() or community.DEFAULT_REPO,
        benchmarks_dir=Path(env.get("HEIPY_BENCHMARKS_DIR") or BENCHMARKS_DIR),
        contact_sender=contact.smtp_sender(smtp)
        if (smtp := contact.SmtpSettings.from_env(env))
        else None,
    )


def __getattr__(name: str) -> Any:
    # `uvicorn heipy.api:app` builds the app on first access, so importing the module
    # (tests, tooling) never reads .env or starts a model adapter.
    if name == "app":
        return _app_from_env()
    raise AttributeError(name)


__all__ = ["create_app"]
