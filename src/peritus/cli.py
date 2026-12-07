"""Command-line interface: `peritus list | inspect | form | validate | run`."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from peritus import catalog, log
from peritus.config import load_env
from peritus.errors import PeritusError, SkillError
from peritus.models import adapter_from_env
from peritus.probe import probe as run_probe
from peritus.runtime import Runtime
from peritus.skills import load_skill
from peritus.trace import Redactor
from peritus.workflow import ExplainStyle

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Peritus skills runtime.")

SkillsDir = Annotated[
    Path | None,
    typer.Option(
        "--skills-dir", help="Skills directory (default: $PERITUS_SKILLS_DIR or ./skills)."
    ),
]


def _runtime(skills_dir: Path | None) -> Runtime:
    env = load_env()
    if skills_dir is not None:
        env["PERITUS_SKILLS_DIR"] = str(skills_dir)
    try:
        log.configure(env)
        return Runtime.from_env(env)
    except (PeritusError, ValueError) as exc:
        _fail(str(exc))
        raise  # unreachable


def _fail(message: str, code: int = 1) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code)


def _echo_json(value: Any) -> None:
    typer.echo(json.dumps(value, indent=2, ensure_ascii=False, default=str))


@app.command("list")
def list_skills(skills_dir: SkillsDir = None) -> None:
    """List the skills found in the skills directory."""
    rt = _runtime(skills_dir)
    skills = rt.list_skills()
    if not skills and not rt.skills.errors:
        typer.echo(f"No skills found in {rt.skills.root}")
    for s in skills:
        version = f" v{s.version}" if s.version else ""
        typer.echo(f"{s.name}{version}  [{s.level.value}]  {s.description.splitlines()[0][:80]}")
    for name in rt.skills.errors:
        typer.echo(f"{name}  [invalid]  run `peritus validate {name}` for details")


@app.command()
def inspect(name: str, skills_dir: SkillsDir = None) -> None:
    """Show a skill's metadata, inputs, tools and workflow as JSON."""
    rt = _runtime(skills_dir)
    try:
        s = rt.get_skill(name)
    except PeritusError as exc:
        _fail(str(exc))
    _echo_json(
        {
            "name": s.name,
            "title": s.title,
            "description": s.description,
            "level": s.level.value,
            "version": s.version,
            "license": s.license,
            "metadata": s.metadata,
            "languages": s.spec.languages,
            "permissions": s.spec.permissions.model_dump(),
            "tools": s.spec.tools,
            "inputs": s.input_schema,
            "outputs": s.output_schema,
            "workflow": [
                st.model_dump(by_alias=True, exclude_defaults=True) for st in s.spec.workflow
            ],
            "path": str(s.path),
        }
    )


@app.command()
def form(
    name: str,
    operation: Annotated[
        str | None, typer.Option("--operation", "-o", help="Operation, if the skill has several.")
    ] = None,
    skills_dir: SkillsDir = None,
) -> None:
    """Show the input form generated from a skill's schema (all operations by default)."""
    rt = _runtime(skills_dir)
    try:
        skill = rt.get_skill(name)
        forms = [catalog.form(skill, operation)] if operation else catalog.forms(skill)
    except (PeritusError, KeyError, ValueError) as exc:
        _fail(str(exc.args[0]) if isinstance(exc, KeyError) else str(exc))
    _echo_json([f.model_dump(mode="json", by_alias=True, exclude_none=True) for f in forms])


@app.command()
def validate(
    target: Annotated[str, typer.Argument(help="Skill name, or a path to a skill directory.")],
    skills_dir: SkillsDir = None,
) -> None:
    """Validate a skill against the Agent Skills spec and the Peritus extension."""
    path = Path(target)
    if path.is_dir():
        try:
            skill = load_skill(path)
        except SkillError as exc:
            for err in exc.errors:
                typer.echo(f"  - {err}", err=True)
            _fail(f"{path.name} is invalid")
        rt = _runtime(path.parent)
        rt.skills.add(skill)  # validate this exact directory
        name = skill.name
    else:
        rt, name = _runtime(skills_dir), target
        try:
            rt.get_skill(name)
        except SkillError as exc:
            for err in exc.errors:
                typer.echo(f"  - {err}", err=True)
            _fail(f"{name} is invalid")
        except PeritusError as exc:
            _fail(str(exc))
    problems = rt.validate_skill(name)
    if problems:
        for p in problems:
            typer.echo(f"  - {p}", err=True)
        _fail(f"{name} cannot run in this runtime")
    typer.echo(f"{name}: valid")


@app.command()
def run(
    name: str,
    input: Annotated[
        Path | None, typer.Option("--input", "-i", help="JSON file with inputs.")
    ] = None,
    inputs: Annotated[str | None, typer.Option("--inputs", help="Inputs as a JSON string.")] = None,
    no_llm: Annotated[bool, typer.Option("--no-llm", help="Deterministic steps only.")] = False,
    simple: Annotated[
        bool, typer.Option("--simple", help="Explain in plain words (same figures and checks).")
    ] = False,
    trace: Annotated[
        Path | None, typer.Option("--trace", help="Write the trace to this file.")
    ] = None,
    skills_dir: SkillsDir = None,
) -> None:
    """Run a skill explicitly and print the structured result as JSON."""
    if input and inputs:
        _fail("use either --input or --inputs, not both")
    try:
        payload = (
            json.loads(input.read_text(encoding="utf-8"))
            if input
            else json.loads(inputs)
            if inputs
            else {}
        )
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"cannot read inputs: {exc}")
    rt = _runtime(skills_dir)
    try:
        style: ExplainStyle = "simple" if simple else "standard"
        result = asyncio.run(rt.run_skill(name, payload, explain=not no_llm, style=style))
    except PeritusError as exc:
        _fail(str(exc))
    if trace:
        trace.write_text(result.trace.model_dump_json(indent=2), encoding="utf-8")
    _echo_json(result.model_dump(mode="json", exclude={"trace"}))
    if result.status == "failed":
        raise typer.Exit(2)


@app.command()
def letter(
    template: Annotated[str, typer.Argument(help="payment-reminder or lease-termination")],
    input: Annotated[Path, typer.Option("--input", "-i", help="JSON file with the values.")],
    output: Annotated[Path, typer.Option("--output", "-o", help="PDF file to write.")],
) -> None:
    """Fill a letter template and write it as a PDF ready to print and send."""
    from peritus import letter_templates, letters

    if template not in letter_templates.TEMPLATES:
        _fail(f"unknown template '{template}' ({', '.join(letter_templates.TEMPLATES)})")
    try:
        values = json.loads(input.read_text(encoding="utf-8"))
        out = letter_templates.build(template, values)
        output.write_bytes(letters.render_pdf(out.letter))
    except (OSError, ValueError) as exc:
        _fail(str(exc))
    typer.echo(f"wrote {output}")
    for note in out.notes:
        typer.echo(f"note: {note}")


@app.command()
def ask(
    query: Annotated[str, typer.Argument(help="A request in natural language.")],
    no_llm: Annotated[bool, typer.Option("--no-llm", help="Route, but skip explanations.")] = False,
    simple: Annotated[
        bool, typer.Option("--simple", help="Explain in plain words (same figures and checks).")
    ] = False,
    trace: Annotated[
        Path | None, typer.Option("--trace", help="Write the trace to this file.")
    ] = None,
    skills_dir: SkillsDir = None,
) -> None:
    """Route a natural-language request to a skill (needs a model), run it, print JSON."""
    rt = _runtime(skills_dir)
    try:
        style: ExplainStyle = "simple" if simple else "standard"
        result = asyncio.run(rt.run(query, explain=not no_llm, style=style))
    except (PeritusError, ValueError) as exc:
        _fail(str(exc))
    if trace:
        trace.write_text(result.trace.model_dump_json(indent=2), encoding="utf-8")
    _echo_json(result.model_dump(mode="json", exclude={"trace"}))
    if result.status == "failed":
        raise typer.Exit(2)


@app.command()
def probe(
    out: Annotated[Path | None, typer.Option("--out", help="Also write the report here.")] = None,
) -> None:
    """Measure the configured model: models list, chat, JSON-schema output, tool calling."""
    env = load_env()
    try:
        adapter = adapter_from_env(env)
    except PeritusError as exc:
        _fail(str(exc))
    if adapter is None:
        _fail("no model configured (set MODEL_PROVIDER in .env)")
    report = asyncio.run(run_probe(adapter, redact=Redactor([env.get("MODEL_API_KEY", "")])))
    _echo_json(report)
    if out:
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


bench_app = typer.Typer(no_args_is_help=True, help="Benchmarks: same tasks, bare and with Peritus.")
app.add_typer(bench_app, name="bench")


@bench_app.command("run")
def bench_run(
    config: Annotated[
        list[str],
        typer.Option(
            "--config",
            help="name=envfile, repeatable. MODEL_* settings come from that file only.",
        ),
    ],
    tasks: Annotated[Path, typer.Option("--tasks")] = Path("benchmarks/tasks.jsonl"),
    modes: Annotated[
        str, typer.Option("--modes", help="Comma-separated: bare, peritus, explained")
    ] = "bare,peritus",
    only: Annotated[
        str | None, typer.Option("--only", help="Comma-separated task ids or categories.")
    ] = None,
    out: Annotated[Path, typer.Option("--out")] = Path("benchmarks/results"),
    pause: Annotated[
        float, typer.Option("--pause", min=0, max=120, help="Seconds between two tasks.")
    ] = 0.0,
) -> None:
    """Run the benchmark and write results.jsonl, summary.json and summary.md."""
    from peritus import bench

    try:
        task_list = bench.load_tasks(tasks)
        if only:
            wanted = {w.strip() for w in only.split(",") if w.strip()}
            task_list = [t for t in task_list if t.id in wanted or t.category in wanted]
        configs = []
        for item in config:
            name, sep, env_file = item.partition("=")
            if not sep or not name or not env_file:
                _fail(f"--config must be name=envfile (got '{item}')")
            configs.append(bench.config_from_file(name.strip(), Path(env_file.strip())))
        run_dir = asyncio.run(
            bench.run_benchmark(
                task_list,
                configs,
                [m.strip() for m in modes.split(",") if m.strip()],
                out,
                task_file=tasks,
                log=typer.echo,
                pause_s=pause,
            )
        )
    except (PeritusError, ValueError) as exc:
        _fail(str(exc))
    typer.echo((run_dir / "summary.md").read_text(encoding="utf-8"))
    typer.echo(f"Results: {run_dir}")


if __name__ == "__main__":
    app()
