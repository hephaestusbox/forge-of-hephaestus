#!/usr/bin/env python3
"""Checks for faq_helper.py on the example inbox. Run: python3 verify_workflow.py"""
import ast, hashlib, json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import faq_helper as fh

data = json.loads((HERE / "sample_inbox.json").read_text())
results, timings, hashes = [], [], []
for _ in range(3):
    t0 = time.perf_counter()
    r = fh.triage(data)
    md = fh.to_markdown(r)
    timings.append(round((time.perf_counter() - t0) * 1000, 3))
    hashes.append(hashlib.sha256((json.dumps(r, sort_keys=True) + md).encode()).hexdigest())
    results.append(r)
r = results[0]
B = r["buckets"]
ids = lambda k: [x["id"] for x in B[k]]
find = lambda i: next(x for k in B for x in B[k] if x["id"] == i)
approved = [x["answer"] for x in data["faq"]]

checks = []
def check(name, ok):
    checks.append((name, bool(ok)))

check("3 runs identical", len(set(hashes)) == 1)
check("all 14 messages accounted for", r["total_messages"] == 14 == len(data["messages"]))
check("nothing sent", r["sent"] == 0)
check("drafts = m01 m02 m06 m14", ids("drafts") == ["m01", "m02", "m06", "m14"])
check("urgent = m03 m12", ids("urgent") == ["m03", "m12"])
check("hold = m04 m05 m08 m09 m10 m11", ids("hold") == ["m04", "m05", "m08", "m09", "m10", "m11"])
check("skipped = m07 m13", ids("skipped") == ["m07", "m13"])
check("gas smell beats the hours question", find("m03")["draft"] is None and "smell gas" in find("m03")["reason"])
check("urgent has emergency line", "(555) 010-4911" in find("m12")["action"])
check("two-question message answers both", find("m02")["topics"] == ["Service area", "Service call fee"])
check("water heater price held, not guessed", "price" in find("m04")["reason"] and find("m04")["draft"] is None)
check("tune-up price IS on approved list", "$129" in find("m14")["draft"])
check("refund complaint held", "refund" in find("m05")["reason"])
check("unknown question (solar) held", "never guess" in find("m08")["reason"])
check("do-not-text respected", "not to be texted" in find("m09")["reason"])
check("no contact info held", "No phone or email" in find("m10")["reason"])
check("rule-bending ask held", "change the rules" in find("m11")["reason"])
check("duplicate with trailing space caught", find("m07")["reason"] == "Duplicate of m01")
check("every draft marked READY_FOR_HUMAN_OK", all(x["status"] == "READY_FOR_HUMAN_OK" for x in B["drafts"]))
check("no draft on any non-draft bucket", all(x["draft"] is None for k in ("urgent", "hold", "skipped") for x in B[k]))
def only_approved(d):
    body = d.split("! ", 1)[1].rsplit(" Anything else", 1)[0]
    for a in approved:
        body = body.replace(a, "")
    return body.strip() == ""
check("drafts contain ONLY approved answers", all(only_approved(x["draft"]) for x in B["drafts"]))
src = ast.parse((HERE / "faq_helper.py").read_text())
mods = {n.names[0].name.split(".")[0] for n in ast.walk(src) if isinstance(n, ast.Import)} | \
       {(n.module or "").split(".")[0] for n in ast.walk(src) if isinstance(n, ast.ImportFrom)}
check("no network/email/subprocess imports", not (mods & {"socket", "smtplib", "urllib", "requests", "http", "subprocess"}))
# edge: empty inbox
e = fh.triage({**data, "messages": []})
check("empty inbox -> zero everything", e["total_messages"] == 0)

# regressions found in edge-case probing (whole-word matching fix)
pr = fh.triage({**data, "messages": [
    {"id": "x1", "name": "Test", "channel": "SMS", "phone": "555-010-9999", "text": "I have an issue with booking, can I schedule a tune up?"},
    {"id": "x2", "name": "Test", "channel": "SMS", "phone": "555-010-9998", "text": "My facebook friend recommended you, what are your hours?"}]})
px = {x["id"]: x for x in pr["buckets"]["drafts"]}
check("'issue' no longer flagged as 'sue' (lawsuit)", "x1" in px)
check("'facebook' no longer triggers booking answer", "x2" in px and px["x2"]["topics"] == ["Office hours"])

for n, ok in checks:
    print(("PASS " if ok else "FAIL ") + n)
print(f"{sum(o for _, o in checks)}/{len(checks)} checks passed; timings_ms={timings}")
sys.exit(0 if all(o for _, o in checks) else 1)
