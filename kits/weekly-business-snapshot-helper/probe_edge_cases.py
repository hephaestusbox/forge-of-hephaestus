#!/usr/bin/env python3
"""Edge-case probes using Example Test Data. Prints observations; exits 1 on unexpected results."""
import sys
sys.dont_write_bytecode = True
import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import snapshot_helper as sh

BASE = json.loads((HERE / "sample_week.json").read_text(encoding="utf-8"))

def empty(**kw):
    d = copy.deepcopy(BASE)
    d.update(expenses=[], jobs=[], activity=[], reviews=[])
    d.update(kw)
    return d

def ex(i, amount, vendor="Home Depot", description="mulch", dt="2026-12-14", **kw):
    return dict(id=i, date=dt, vendor=vendor, amount=amount, description=description,
                has_receipt=kw.pop("has_receipt", True), **kw)

def summary(r):
    rows = [f"{e['id']}:{e['amount']} {e['category']} [{e['disposition']}]" for e in r["sorted_receipts"]]
    return ("; ".join(rows) + f" | net expenses={r['totals']['net_expenses']}"
            f" cashflow={r['totals']['estimated_net_cashflow']}")

failures = 0
def run(name, fn, expected=None):
    global failures
    try:
        actual, ok = fn()
    except Exception as exc:
        actual, ok = f"{type(exc).__name__}: {exc}", expected == "error"
    if ok is None:
        status = "NOTE"
    elif ok:
        status = "PASS"
    else:
        status = "FAIL"
        failures += 1
    print(f"{status} | {name} | {actual}")

def expenses_case(rows, check):
    def fn():
        r = sh.build_snapshot(empty(expenses=copy.deepcopy(rows)))
        return summary(r), check(r)
    return fn

def main():
    same_day = [ex("A", "100.00"), ex("B", "$100.00", "  HOME   DEPOT "),
                ex("C", "-25.00", refund_of="A")]
    run("same-day duplicate plus partial refund",
        expenses_case(same_day, lambda r: r["totals"]["net_expenses"] == "75.00"
                      and r["sorted_receipts"][1]["disposition"] == "possible_duplicate"
                      and r["sorted_receipts"][2]["disposition"] == "included"))

    full = [ex("A", "100.00"), ex("B", "-100.00", refund_of="A")]
    run("same-day full refund is not a duplicate",
        expenses_case(full, lambda r: r["totals"]["net_expenses"] == "0.00"))

    def traps():
        cases = [
            ("Vegas Fuel Stop", "fuel"), ("Refuel Depot", "refuel"), ("Stool Shop", "stool"),
            ("Home Depot", "Vegas display"), ("Home Depot", "refuel"), ("Home Depot", "stool"),
            ("Home Depot", "gas"), ("Home Depot", "tool"),
        ]
        got = [sh.categorize(v, d) for v, d in cases]
        want = [sh.UNCATEGORIZED] * 3 + ["Materials & Supplies"] * 3 + ["Fuel & Vehicle", "Equipment & Tools"]
        return "; ".join(f"{v} / {d} -> {g}" for (v, d), g in zip(cases, got)), got == want
    run("category word traps", traps)

    run("empty week", lambda: (lambda r: (
        f"quiet={r['quiet']} totals={set(r['totals'].values())} average={r['average_rating']}",
        r["quiet"] and set(r["totals"].values()) == {"0.00"} and r["average_rating"] is None
    ))(sh.build_snapshot(empty())))

    run("refund only: negative expense total",
        expenses_case([ex("A", "-30.00")], lambda r: r["totals"]["net_expenses"] == "-30.00"
                      and r["totals"]["estimated_net_cashflow"] == "30.00"))

    run("negative cashflow",
        expenses_case([ex("A", "90.00")], lambda r: r["totals"]["estimated_net_cashflow"] == "-90.00"))

    run("personal refund stays excluded",
        expenses_case([ex("A", "30.00", personal=True), ex("B", "-10.00", refund_of="A")],
                      lambda r: r["totals"]["net_expenses"] == "0.00"
                      and r["totals"]["personal_excluded"] == "20.00"))

    run("cumulative refunds exceed purchase",
        expenses_case([ex("A", "100.00"), ex("B", "-60.00", refund_of="A"), ex("C", "-50.00", refund_of="A")],
                      lambda r: r["totals"]["net_expenses"] == "40.00"
                      and r["sorted_receipts"][2]["disposition"] == "owner_review"))

    refund_first = [ex("B", "-25.00", dt="2026-12-15", refund_of="A"), ex("A", "100.00")]
    run("refund listed before original purchase",
        expenses_case(refund_first, lambda r: r["totals"]["net_expenses"] == "75.00"))

    run("refund linked to a duplicate charge",
        expenses_case([ex("A", "100.00"), ex("B", "100.00"), ex("C", "-100.00", refund_of="B")],
                      lambda r: any(f["id"] == "C" for f in r["flagged_for_owner"])))

    run("refund linked to purchase outside this week",
        expenses_case([ex("A", "100.00", dt="2026-12-01"), ex("B", "-20.00", refund_of="A")],
                      lambda r: r["totals"]["net_expenses"] == "-20.00"))

    def personal_string():
        r = sh.build_snapshot(empty(expenses=[ex("A", "30.00", personal="true")]))
        return summary(r), r["sorted_receipts"][0]["disposition"] != "included"
    run("personal marker written as text 'true'", personal_string)

    run("duplicate with conflicting personal marker",
        expenses_case([ex("A", "30.00"), ex("B", "30.00", personal=True)],
                      lambda r: any(f["id"] in ("A", "B") and f["kind"] in ("personal", "personal_conflict") for f in r["flagged_for_owner"])))

    def duplicate_invoice():
        j = copy.deepcopy(BASE["jobs"][3])
        k = copy.deepcopy(j)
        k["id"] = "J99"
        r = sh.build_snapshot(empty(jobs=[j, k]))
        return (f"gross={r['totals']['gross_revenue']} drafts={len(r['drafts'])} flags={len(r['flagged_for_owner'])}",
                len(r["drafts"]) == 1 and any(f["kind"] == "possible_duplicate_invoice" for f in r["flagged_for_owner"]))
    run("same invoice entered twice under different ids", duplicate_invoice)

    def negative_review():
        reviews = [
            {"id": "R1", "date": "2026-12-18", "name": "Test Person", "rating": 5, "text": "The crew stole my rake."},
            {"id": "R2", "date": "2026-12-18", "name": "Test Person", "rating": 5, "text": "Great work, not a single problem."},
        ]
        r = sh.build_snapshot(empty(reviews=reviews))
        return "; ".join(f"{x['text']} -> {x['status']}" for x in r["reviews"]), None
    run("review wording limits", negative_review)

    def invalid():
        out = []
        ok = True
        for v in ["12.345", "NaN", "", True, "1,20", "--5"]:
            try:
                sh.cents(v)
                out.append(f"{v!r} accepted")
                ok = False
            except ValueError:
                out.append(f"{v!r} rejected")
        return "; ".join(out), ok
    run("unclear money values rejected", invalid)

    print(f"{failures} probe(s) failed")
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
