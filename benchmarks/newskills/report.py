"""Per-skill report of one or more benchmark runs (no model call).

    uv run python benchmarks/newskills/report.py <run_dir> [<run_dir> ...]

Prints, per expected skill and configuration/mode: correct / tasks, silent errors and tokens
per correct answer (everything spent on the skill's tasks, wrong ones included, divided by the
correct ones). Then every Peritus-mode miss on one line, with the routed skill and the reason
routing gave, so a failure can be traced to routing, extraction, a check or the tool.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def main(dirs: list[str]) -> None:
    rows = []
    for d in dirs:
        for line in (Path(d) / "results.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    keys = sorted({f"{r['config']}/{r['mode']}" for r in rows})
    cells: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"tasks": 0, "correct": 0, "silent": 0, "tokens": 0}
    )
    for r in rows:
        skill = r.get("expected_skill") or "(trap: clarify/decline)"
        c = cells[skill, f"{r['config']}/{r['mode']}"]
        c["tasks"] += 1
        c["correct"] += int(r["correct"])
        c["silent"] += int(r.get("outcome") == "silent_error")
        c["tokens"] += (r.get("input_tokens") or 0) + (r.get("output_tokens") or 0)
    print("| Skill | " + " | ".join(keys) + " |")
    print("|---|" + "---|" * len(keys))
    for skill in sorted({s for s, _ in cells}):
        out = []
        for k in keys:
            c = cells.get((skill, k))
            if not c:
                out.append("-")
                continue
            per = round(c["tokens"] / c["correct"]) if c["correct"] else "n/a"
            out.append(f"{c['correct']}/{c['tasks']} s{c['silent']} t{per}")
        print(f"| {skill} | " + " | ".join(out) + " |")
    totals: dict[str, dict[str, float]] = defaultdict(lambda: {"n": 0, "ok": 0, "tok": 0, "cost": 0.0})
    for r in rows:
        t = totals[f"{r['config']}/{r['mode']}"]
        t["n"] += 1
        t["ok"] += int(r["correct"])
        t["tok"] += (r.get("input_tokens") or 0) + (r.get("output_tokens") or 0)
        t["cost"] += r.get("cost") or 0.0
    print("\nTotals: " + "; ".join(
        f"{k} {int(t['ok'])}/{int(t['n'])}, {t['tok'] / max(t['ok'], 1):.0f} tok/correct, "
        f"cost {t['cost']:.3f}" for k, t in sorted(totals.items())
    ))
    print("\nMisses (Peritus modes): task | config | outcome | status | routed | value / expected | reason")
    for r in rows:
        if r["mode"] == "bare" or r["correct"]:
            continue
        why = "; ".join(r.get("route_errors") or []) or (r.get("error") or "")
        print(
            f"{r['task']} | {r['config']} | {r.get('outcome')} | {r['status']} | {r.get('skill')} | "
            f"{r.get('value')} / {r.get('expected')} | {why[:160]}".replace("\n", " ")
        )


if __name__ == "__main__":
    main(sys.argv[1:])
