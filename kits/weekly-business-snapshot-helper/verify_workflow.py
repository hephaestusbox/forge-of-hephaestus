#!/usr/bin/env python3
"""Offline checks for the weekly snapshot helper. All inputs are Example Test Data.
Run: python3 verify_workflow.py
"""
import sys
sys.dont_write_bytecode = True

import ast
import copy
import hashlib
import json
import time
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import snapshot_helper as sh

source = HERE / "sample_week.json"
before = source.read_bytes()
data = json.loads(before)
original = copy.deepcopy(data)

checks = []
def check(name, fn):
    try:
        ok = bool(fn())
    except Exception as exc:
        ok = False
        print(f"ERROR {name}: {type(exc).__name__}: {exc}")
    checks.append((name, ok))

timings, hashes, outputs = [], [], []
for _ in range(3):
    t0 = time.perf_counter()
    result = sh.build_snapshot(data)
    blob = (sh.serialize(result) + sh.to_markdown(result)).encode("utf-8")
    timings.append(round((time.perf_counter() - t0) * 1000, 3))
    hashes.append(hashlib.sha256(blob).hexdigest())
    outputs.append(blob)
r = sh.build_snapshot(data)
T = r["totals"]
E = {e["id"]: e for e in r["sorted_receipts"]}
D = {d["id"]: d for d in r["drafts"]}
flags = lambda kind: [f["id"] for f in r["flagged_for_owner"] if f["kind"] == kind]

def week(**kw):
    d = copy.deepcopy(data)
    d.update(expenses=[], jobs=[], activity=[], reviews=[])
    d.update(copy.deepcopy(kw))
    return d

def ex(i, amount, vendor="Home Depot", description="mulch", dt="2026-12-14", **kw):
    return dict(id=i, date=dt, vendor=vendor, amount=amount, description=description,
                has_receipt=kw.pop("has_receipt", True), **kw)

def build_ex(*rows):
    return sh.build_snapshot(week(expenses=list(rows)))

def rejected(fn):
    try:
        fn()
    except ValueError:
        return True
    return False

check("3 runs produce byte-identical JSON and Markdown", lambda: len(set(hashes)) == 1 and outputs[0] == outputs[1] == outputs[2])
check("all 35 sample records accounted for and labeled Example Test Data",
      lambda: r["label"] == "Example Test Data" and len(data["expenses"]) == 16 and len(data["jobs"]) == 8
      and len(data["activity"]) == 6 and len(data["reviews"]) == 5
      and (r["counts"]["expenses"], r["counts"]["jobs"], r["counts"]["reviews"]) == (16, 8, 5)
      and not r["skipped"])
check("all six approved spending categories", lambda: {i: E[i]["category"] for i in ["E01","E02","E03","E04","E05","E06"]} == {
    "E01":"Materials & Supplies", "E02":"Fuel & Vehicle", "E03":"Equipment & Tools",
    "E04":"Software & Admin", "E05":"Marketing", "E06":"Meals"})
check("unknown vendors always go to owner review", lambda:
      E["E10"]["category"] == sh.UNCATEGORIZED and flags("uncategorized") == ["E10"]
      and sh.categorize("Unknown Shop", "truck fuel") == sh.UNCATEGORIZED)
check("whole-word category matching", lambda:
      [sh.categorize("Home Depot", s) for s in ["Vegas display", "refuel", "stool", "gas", "tool"]]
      == ["Materials & Supplies"] * 3 + ["Fuel & Vehicle", "Equipment & Tools"])
check("duplicate detected despite spacing, casing and currency format", lambda:
      flags("possible_duplicate") == ["E07"] and E["E07"]["duplicate_of"] == "E01"
      and T["possible_duplicates_excluded"] == "186.40")
check("different dates or amounts are not duplicates", lambda:
      build_ex(ex("A","10"), ex("B","10",dt="2026-12-15"), ex("C","10.01"))["counts"]["possible_duplicates"] == 0)
check("missing receipt threshold includes $75.00 but not $74.99", lambda:
      flags("missing_receipt") == ["E03","E05"]
      and [f["id"] for f in build_ex(ex("A","74.99",has_receipt=False), ex("B","75.00",has_receipt=False))["flagged_for_owner"]] == ["B"])
check("partial refund reduces its original category", lambda:
      E["E08"]["type"] == "refund" and E["E08"]["category"] == "Materials & Supplies"
      and T["refunds"] == "40.00" and r["categories"]["Materials & Supplies"] == "238.50")
check("personal purchases and their refunds excluded", lambda:
      flags("personal") == ["E09","E14"] and T["personal_excluded"] == "51.17"
      and build_ex(ex("A","30",personal=True), ex("B","-10",refund_of="A"))["totals"]["net_expenses"] == "0.00")

def revenue():
    gross = sum(Decimal(j["invoice_amount"]) for j in data["jobs"])
    paid = sum(Decimal(j["amount_paid"]) for j in data["jobs"])
    return ((T["gross_revenue"], T["collected"], T["uncollected"], T["overdue"]) == ("5300.00","2910.00","2390.00","1590.00")
            and gross == Decimal(T["gross_revenue"]) and paid == Decimal(T["collected"])
            and gross - paid == Decimal(T["uncollected"]))
check("exact gross revenue, collected and uncollected reconciliation", revenue)

def expense_math():
    included = ["E01","E02","E03","E04","E05","E06","E10","E11","E12","E13","E15","E16"]
    gross = sum(Decimal(e["amount"].replace("$","")) for e in data["expenses"] if e["id"] in included)
    all_rows = sum(Decimal(e["amount"].replace("$","")) for e in data["expenses"])
    return (gross == Decimal("821.69") == Decimal(T["gross_business_expenses"])
            and Decimal(T["net_expenses"]) == gross - Decimal("40.00") == Decimal("781.69")
            and sum(Decimal(v) for v in r["categories"].values()) == Decimal(T["net_expenses"])
            and all_rows == Decimal(T["net_expenses"]) + Decimal(T["personal_excluded"]) + Decimal(T["possible_duplicates_excluded"]))
check("exact expenses, refunds, categories and exclusions reconciliation", expense_math)
check("estimated net cashflow is collected minus net expenses", lambda:
      Decimal(T["estimated_net_cashflow"]) == Decimal("2910.00") - Decimal("781.69") == Decimal("2128.31"))
check("payment reminders use only remaining unpaid balances", lambda:
      [d["id"] for d in r["drafts"] if d["kind"] == "payment_reminder"] == ["J04","J05","J07"]
      and "$680.00" in D["J04"]["text"] and "$550.00" in D["J05"]["text"]
      and "was due" in D["J04"]["text"] and "is due" in D["J07"]["text"])

def invoice_holds():
    a = copy.deepcopy(data["jobs"][3]); a["disputed"] = True
    b = copy.deepcopy(data["jobs"][4]); b["email"] = ""; b["phone"] = ""
    x = sh.build_snapshot(week(jobs=[a,b]))
    return flags("invoice_hold") == ["J08"] and "J08" not in D and not x["drafts"] and len(x["flagged_for_owner"]) == 2
check("do-not-contact, disputed and missing-contact invoices held", invoice_holds)
check("only positive five-star reviews get thank-you drafts", lambda:
      [d["id"] for d in r["drafts"] if d["kind"] == "review_thank_you"] == ["R01","R02"]
      and flags("review_hold") == ["R03","R04","R05"])
check("calls, missed calls and bookings counted", lambda:
      r["activity"] == {"calls":3,"missed_calls":1,"bookings":2,"cancelled_bookings":1}
      and flags("missed_call") == ["A03"])

def empty():
    x = sh.build_snapshot(week())
    return x["quiet"] and set(x["totals"].values()) == {"0.00"} and x["average_rating"] is None and not x["drafts"]
check("empty week is quiet with zero totals", empty)
check("negative totals and negative cashflow preserved", lambda:
      build_ex(ex("A","-30.25"))["totals"]["net_expenses"] == "-30.25"
      and build_ex(ex("A","90.10"))["totals"]["estimated_net_cashflow"] == "-90.10"
      and sh.money(-9025) == "-$90.25" and sh.decimal_money(12345) == "123.45"
      and sh.cents("0.10") + sh.cents("0.20") == 30)

def refund_limits():
    x = build_ex(ex("A","100"), ex("B","-100",refund_of="A"), ex("C","-1",refund_of="A"))
    y = build_ex(ex("A","100"), ex("B","100"), ex("C","-25",refund_of="A"))
    return (x["totals"]["net_expenses"] == "0.00" and x["sorted_receipts"][2]["disposition"] == "owner_review"
            and y["totals"]["net_expenses"] == "75.00" and y["counts"]["possible_duplicates"] == 1)
check("same-day refunds distinguished from duplicates; excess refunds held", refund_limits)
check("invalid money and repeated record ids rejected", lambda:
      all(rejected(lambda v=v: sh.cents(v)) for v in ["12.345","NaN","",True,"1,20","--5",None])
      and rejected(lambda: build_ex(ex("A","1"),ex("A","2"))))

def outside():
    x = build_ex(ex("A","10",dt="2026-12-13"), ex("B","20",dt="2026-12-18"), ex("C","30",dt="2026-12-19"))
    return x["totals"]["net_expenses"] == "20.00" and [s["id"] for s in x["skipped"]] == ["A","C"]
check("week boundaries included; outside records skipped", outside)

def refund_duplicate():
    rows = [ex("A","100"), ex("B","100"), ex("C","-100",refund_of="B")]
    results = [build_ex(*rows), build_ex(rows[2],rows[0],rows[1])]
    return all(x["totals"]["net_expenses"] == "100.00"
               and any(f["id"] == "C" and f["kind"] == "refund_review" for f in x["flagged_for_owner"]) for x in results)
check("regression: refund of a possible duplicate held in any row order", refund_duplicate)
check("regression: text personal markers recognized; unclear markers rejected", lambda:
      build_ex(ex("A","30",personal="true"))["totals"]["personal_excluded"] == "30.00"
      and build_ex(ex("A","30",personal="yes"))["totals"]["net_expenses"] == "0.00"
      and build_ex(ex("A","30",personal="false"))["totals"]["net_expenses"] == "30.00"
      and rejected(lambda: build_ex(ex("A","30",personal="maybe"))))
check("regression: conflicting personal marker on duplicate flagged", lambda:
      [f["id"] for f in build_ex(ex("A","30"),ex("B","30",personal=True))["flagged_for_owner"]
       if f["kind"] == "personal_conflict"] == ["A"])

def dup_invoice():
    a = copy.deepcopy(data["jobs"][3]); b = copy.deepcopy(a); b["id"] = "J99"
    x = sh.build_snapshot(week(jobs=[a,b]))
    return len(x["drafts"]) == 1 and any(f["kind"] == "possible_duplicate_invoice" for f in x["flagged_for_owner"])
check("regression: duplicate invoice flagged and second reminder held", dup_invoice)

ALLOWED = {"__future__","sys","json","re","unicodedata","datetime","decimal","pathlib",
           "ast","copy","hashlib","time","snapshot_helper"}
def offline():
    for name in ["snapshot_helper.py","verify_workflow.py","probe_edge_cases.py"]:
        tree = ast.parse((HERE / name).read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                if any(a.name.split(".")[0] not in ALLOWED for a in n.names):
                    return False
            elif isinstance(n, ast.ImportFrom):
                if n.level or (n.module or "").split(".")[0] not in ALLOWED:
                    return False
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in {"__import__","eval","exec","compile"}:
                return False
    return True
check("AST: all checker files use only allowed offline standard-library imports", offline)
check("zero sends, charges or book changes; every draft waits; input unchanged", lambda:
      len(r["drafts"]) == 5
      and all(d["status"] == "READY_FOR_HUMAN_OK" and d["sent"] is False for d in r["drafts"])
      and r["sent"] == r["accounting_changes"] == r["charges"] == 0
      and data == original and source.read_bytes() == before)

for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
for i, (h, ms) in enumerate(zip(hashes, timings), 1):
    print(f"Run {i}: SHA-256 {h}  {ms:.3f} ms")
passed = sum(ok for _, ok in checks)
print(f"{passed}/{len(checks)} checks passed")
sys.exit(0 if passed == len(checks) else 1)
