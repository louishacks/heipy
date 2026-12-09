"""Free offline routing replay: for each task, (1) is the reference skill in the 5-skill
shortlist and not declined as out of scope, (2) with the hand-written extraction scripted as
the model's reply, does routing accept it (status ready) or ask for clarification?"""
import asyncio, datetime as dt, json, sys
from pathlib import Path
from peritus import SkillRegistry
from peritus.models import MockAdapter
from peritus.routing import Router, offered, out_of_scope, shortlist

SK = {s.name: s for s in SkillRegistry.discover(Path("skills")).list()}
ROUTABLE = [s for s in SK.values() if s.name != "community"]

async def main():
    stats = {"shortlist_miss": [], "declined": [], "not_ready": [], "ok": 0, "trap_declined": [], "trap_shortlist": [], "ok_alternative": []}
    for f in sys.argv[1:]:
        for line in open(f, encoding="utf-8"):
            t = json.loads(line)
            q, skill = t["query"], t["peritus"]["skill"]
            if t.get("document"):
                continue
            oos = out_of_scope(q)
            cands = [s.name for s in shortlist(q, [s for s in ROUTABLE if offered(q, s)], 5)]
            if not skill:
                (stats["trap_declined"] if oos else stats["trap_shortlist"]).append((t["id"], oos or cands))
                continue
            if oos:
                stats["declined"].append((t["id"], oos)); continue
            accepted = [skill] + [a["skill"] for a in t["peritus"].get("alternatives", [])]
            if not any(a in cands for a in accepted):
                stats["shortlist_miss"].append((t["id"], skill, cands)); continue
            if skill not in cands:  # only an alternative skill is offered (no scripted extraction)
                stats["ok_alternative"].append((t["id"], [a for a in accepted if a in cands])); continue
            if not t.get("qa_inputs"):
                continue
            model = MockAdapter([json.dumps(t["qa_inputs"])] * 4)
            d = await Router(model, today=dt.date(2026, 12, 9)).route(q, list(SK.values()), chosen=SK[skill])
            if d.status != "ready":
                errs = [f"{s.id}: {s.error}"[:200] for s in d.steps if s.status == "failed"]
                stats["not_ready"].append((t["id"], d.status, (d.clarification or "")[:150], errs[:2]))
            else:
                stats["ok"] += 1
    for k, v in stats.items():
        if isinstance(v, int):
            print(k, v); continue
        print(f"{k}: {len(v)}")
        for x in v:
            print("   ", x)

if __name__ == "__main__":
    asyncio.run(main())
