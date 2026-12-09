"""tasks-compta-v1.jsonl: the frozen accounting set (tasks-compta.jsonl, sha256 9d8f4836...)
with only `peritus.skill`/`path`/`scale` adapted to the skills as built. Queries, expected
values, tolerances and expected outcomes are unchanged. The original guessed paths
(["result"], ["depreciation"], ...) before any code existed; four depreciation tasks named
swiss-closing-entries, but pro-rata depreciation shipped in swiss-depreciation."""
import json, re, sys, hashlib
src, out = sys.argv[1], sys.argv[2]
raw = open(src, "rb").read()
assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest().startswith("9d8f4836"), "not the frozen file"
P = {
 "cpt-acc-01": ["figures", "profit"], "cpt-acc-02": ["figures", "total_assets"], "cpt-acc-03": ["figures", "current_assets"],
 "cpt-acc-04": ["figures", "equity"], "cpt-acc-05": ["figures", "profit"], "cpt-acc-06": ["figures", "liabilities"],
 "cpt-acc-07": ["figures", "fixed_assets"], "cpt-acc-08": ["figures", "profit"], "cpt-acc-09": ["figures", "profit"],
 "cpt-rev-01": ["capital", "capital_loss"], "cpt-rev-02": ["capital", "capital_loss"], "cpt-rev-03": ["capital", "capital_loss_shortfall"],
 "cpt-rev-04": ["capital", "over_indebted"], "cpt-rev-05": ["capital", "over_indebtedness"], "cpt-rev-06": ["figures", "imbalance"],
 "cpt-rev-07": ["changes", {"account": "1100"}, "change_ratio"], "cpt-rev-08": ["figures", "gross_margin"],
 "cpt-rev-09": ["capital", "capital_loss"], "cpt-rev-10": ["capital", "capital_loss"],
 "cpt-bank-01": ["bank", "difference"], "cpt-bank-02": ["bank", "statement_closing"],
 "cpt-pro-05": ["withholding_tax"], "cpt-pro-06": ["withholding_tax"], "cpt-pro-07": ["distributable"],
}
# Another skill that answers as well: the gross margin is also a figure of the annual accounts.
# Capital loss and over-indebtedness asked from a few figures: also swiss-capital-loss.
ALT = {"cpt-rev-08": [{"skill": "swiss-annual-accounts", "path": ["figures", "gross_margin"], "scale": 100.0}],
       "cpt-rev-05": [{"skill": "swiss-capital-loss", "path": ["over_indebtedness"]}],
       "cpt-rev-09": [{"skill": "swiss-capital-loss", "path": ["capital_loss"]}],
       "cpt-rev-10": [{"skill": "swiss-capital-loss", "path": ["capital_loss"]}]}
SCALE = {"cpt-rev-07": 100.0, "cpt-rev-08": 100.0}
QA = {  # hand extraction of the prose tasks, for the replay only
 "cpt-clo-01": {"cost": 60000, "rate": 0.30, "method": "declining", "acquired": "2026-07-01", "year_end": "2026-12-31"},
 "cpt-clo-02": {"cost": 48000, "useful_life": 5, "method": "straight_line", "acquired": "2026-04-01", "year_end": "2026-12-31"},
 "cpt-clo-03": {"cost": 4000, "rate": 0.40, "method": "declining", "acquired": "2026-10-01", "year_end": "2026-12-31"},
 "cpt-clo-04": {"cost": 90000, "rate": 0.20, "method": "declining", "acquired": "2025-01-01", "year_end": "2025-12-31", "year": 2026},
 "cpt-clo-05": {"operation": "prepaid_expense", "amount": 6000, "period_start": "2026-11-01", "period_end": "2027-04-30", "closing_date": "2026-12-31"},
 "cpt-clo-06": {"operation": "accrued_expense", "principal": 200000, "interest_rate": 0.025, "period_start": "2026-07-01", "period_end": "2027-06-30", "closing_date": "2026-12-31"},
 "cpt-clo-07": {"operation": "accrued_expense", "amount": 6500, "period_start": "2026-01-01", "period_end": "2026-12-31", "closing_date": "2026-06-30"},
 "cpt-clo-08": {"operation": "prepaid_expense", "amount": 3600, "period_start": "2026-09-01", "period_end": "2027-08-31", "closing_date": "2026-12-31"},
 "cpt-clo-09": {"operation": "delcredere", "receivables_domestic": 80000, "rate_domestic": 0.05, "receivables_foreign": 20000, "rate_foreign": 0.10, "current_allowance": 4500},
 "cpt-clo-10": {"operation": "delcredere", "receivables_domestic": 150000, "rate_domestic": 0.05, "current_allowance": 9000},
 "cpt-clo-11": {"operation": "tax_provision", "profit_before_tax": 120000, "tax_rate": 0.14},
 "cpt-pro-01": {"profit": 80000, "share_capital": 100000, "statutory_retained_earnings": 45000},
 "cpt-pro-02": {"profit": 80000, "share_capital": 100000, "statutory_retained_earnings": 48000},
 "cpt-pro-03": {"profit": 80000, "share_capital": 200000, "statutory_retained_earnings": 20000, "loss_carried_forward": 30000},
 "cpt-pro-04": {"profit": 400000, "share_capital": 1000000, "statutory_retained_earnings": 150000, "holding": True},
 "cpt-pro-05": {"dividend": 50000},
 "cpt-pro-06": {"net_dividend": 65000},
 "cpt-pro-07": {"profit": 9000, "carried_forward": 18000, "share_capital": 100000, "statutory_retained_earnings": 12000},
}
rows = []
for line in raw.decode("utf-8").splitlines():
    if not line.strip():
        continue
    t = json.loads(line)
    tid = t["id"]
    if t["peritus"]["skill"]:
        if tid in ("cpt-clo-01", "cpt-clo-02", "cpt-clo-03", "cpt-clo-04"):
            t["peritus"]["skill"] = "swiss-depreciation"
        t["peritus"]["path"] = P.get(tid, ["result"])
        t["peritus"]["scale"] = SCALE.get(tid, 1.0)
        if tid in ALT:
            t["peritus"]["alternatives"] = ALT[tid]
        # hand extraction for the replay: the pasted table (and camt) as text
        q = t["query"]
        lines = q.split("\n")
        if len(lines) > 3:
            body = lines[1:-1]
            xml = [l for l in body if l.lstrip().startswith("<")]
            csv = [l for l in body if (";" in l or "," in l) and not l.lstrip().startswith("<")]
            t["qa_inputs"] = {"text": "\n".join(csv)}
            if xml:
                t["qa_inputs"]["bank_statement"] = "\n".join(xml)
    if tid in QA:
        t["qa_inputs"] = QA[tid]
    rows.append(t)
with open(out, "w", encoding="utf-8", newline="\n") as f:
    for t in rows:
        f.write(json.dumps(t, ensure_ascii=False) + "\n")
print(len(rows))
