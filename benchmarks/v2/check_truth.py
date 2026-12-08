"""Pre-freeze consistency check: run each skill on hand-written inputs (`qa_inputs`), without
any model, and compare with the independently derived expected value. A disagreement is
investigated against the source; the task is fixed only if the task is wrong."""
import asyncio, json, sys
from pathlib import Path
from peritus import Runtime, SkillRegistry
from peritus.bench import resolve
from peritus.tools import default_registry

ROOT = Path(sys.argv[2])
DATA_SKILLS = {"chf-exchange-rates", "swiss-demographics", "swiss-economic-indicators", "swiss-purchasing-power"}


async def main():
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    ok = bad = skipped = 0
    for line in open(sys.argv[1], encoding="utf-8"):
        t = json.loads(line)
        if t["expect"] != "value" or t["peritus"]["skill"] in DATA_SKILLS:
            skipped += 1
            continue
        try:
            res = await rt.run_skill(t["peritus"]["skill"], t["qa_inputs"], explain=False)
            got = resolve(res.data, t["peritus"]["path"]) * t["peritus"]["scale"]
        except Exception as e:  # noqa: BLE001
            got = f"ERROR {type(e).__name__}: {e}"[:300]
        exp = t["expected"]["value"]
        tol = t["expected"]["abs_tol"] or 0
        good = isinstance(got, (int, float)) and abs(got - exp) <= tol + 1e-9
        if not good and isinstance(got, (int, float)) and t["expected"]["rel_tol"]:
            good = abs(got - exp) / abs(exp) <= t["expected"]["rel_tol"]
        if good:
            ok += 1
        else:
            bad += 1
            print(f"DIFF {t['id']} {t['peritus']['skill']}: expected {exp} got {got} | {t['truth'][:100]}")
    print(f"agree {ok}, disagree {bad}, not checked {skipped}")

asyncio.run(main())
