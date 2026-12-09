"""Pre-freeze check: run each skill on the hand-written `qa_inputs` (no model) and compare with
the independently derived expected value. Disagreements are investigated against the source."""
import asyncio, json, sys
from pathlib import Path
from peritus import Runtime, SkillRegistry
from peritus.bench import resolve, _result_number
from peritus.tools import default_registry

async def main():
    rt = Runtime(SkillRegistry.discover(Path(sys.argv[2]) / "skills"), default_registry(), None)
    ok = bad = 0
    for line in open(sys.argv[1], encoding="utf-8"):
        t = json.loads(line)
        if t["expect"] != "value" or not t.get("qa_inputs"):
            continue
        try:
            res = await rt.run_skill(t["peritus"]["skill"], t["qa_inputs"], explain=False)
            if res.status not in ("success", "partial"):
                raise RuntimeError(f"{res.status}: {res.error}")
            got = _result_number(resolve(res.data, t["peritus"]["path"]))
            got = got * t["peritus"]["scale"] if got is not None else None
        except Exception as e:  # noqa: BLE001
            got = f"ERROR {type(e).__name__}: {e}"[:400]
        e = t["expected"]
        good = isinstance(got, float) and (abs(got - e["value"]) <= (e["abs_tol"] or 0) + 1e-9 or
               (e["rel_tol"] is not None and abs(got - e["value"]) <= e["rel_tol"] * abs(e["value"])))
        ok += good; bad += not good
        if not good:
            print(f"DIFF {t['id']} {t['peritus']['skill']}: expected {e['value']} got {got} | {t['truth'][:90]}")
    print(f"agree {ok}, disagree {bad}")
if __name__ == "__main__":
    asyncio.run(main())
