#!/usr/bin/env python3
"""
verify_workflow.py - Runs 3x deterministic verification + timing benchmark,
regression edge-case stress tests, and negative guardrail tests for the
Google Review Request & Reply Helper kit (offline, Python 3 stdlib only).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import time

sys.dont_write_bytecode = True
from review_helper import process_items, validate_output_guardrails, write_outputs

BASE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(BASE, "sample_reviews_and_jobs.json")

EXPECTED = {
    "ITEM-01": "REVIEW_REQUEST_DRAFT",
    "ITEM-02": "REVIEW_REQUEST_DRAFT",
    "ITEM-03": "MAKE_IT_RIGHT_FIRST",
    "ITEM-04": "SKIP_ALREADY_ASKED_OR_OPTOUT",
    "ITEM-05": "INVALID_CONTACT",
    "ITEM-06": "POSITIVE_REPLY",
    "ITEM-07": "POSITIVE_REPLY",
    "ITEM-08": "MIXED_REPLY",
    "ITEM-09": "DEESCALATE_OFFLINE",
    "ITEM-10": "PRIVACY_SAFE_REPLY",
    "ITEM-11": "LEGAL_OR_SAFETY_HOLD",
    "ITEM-12": "WRONG_BUSINESS_OR_SPAM",
}

EDGE_ITEMS = [
    {  # (A) 5-star review that still contains sensitive treatment + dollar details
        "id": "EDGE-A", "type": "incoming_review", "source": "google", "reviewer_name": "Dana W.", "stars": 5,
        "review_text": "Wonderful team, thanks for fixing my daughter's root canal and waiving our $420 balance!",
    },
    {  # (B) completed visit note with a NEGATED complaint
        "id": "EDGE-B", "type": "completed_visit", "customer_name": "Alex G.", "phone": "(503) 555-0106",
        "email": "alex.g@example.test",
        "visit_note": "Routine cleaning. Patient said there was no complaint at all, loved the cleaning.",
        "visit_status": "completed", "unresolved_complaint": False, "opted_out": False, "reviewed_recently": False,
    },
    {  # (C) extra: 4-star review naming a claim number
        "id": "EDGE-C", "type": "incoming_review", "source": "yelp", "reviewer_name": "Robin F.", "stars": 4,
        "review_text": "Nice office, though claim #55210 took a while to process.",
    },
    {  # (D) extra: real complaint phrased after an unrelated negation in a previous sentence
        "id": "EDGE-D", "type": "completed_visit", "customer_name": "Lee M.", "phone": "(503) 555-0107",
        "email": "lee.m@example.test",
        "visit_note": "No issues during the appointment. Called later with a billing complaint.",
        "visit_status": "completed", "unresolved_complaint": False, "opted_out": False, "reviewed_recently": False,
    },
]


def main() -> None:
    with open(SAMPLE, "r", encoding="utf-8") as f:
        payload = json.load(f)
    assert len(payload["items"]) >= 12, "Need at least 12 sample items"

    hashes, timings_ms, last = [], [], None
    for run_idx in range(1, 4):
        t0 = time.perf_counter()
        report = process_items(payload)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        timings_ms.append(dt_ms)
        digest = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        hashes.append(digest)
        last = report
        print(f"Run {run_idx}/3: {dt_ms:.2f} ms | sha256={digest} | violations={report['summary']['guardrail_violations']}")
    assert len(set(hashes)) == 1, f"Non-deterministic output across runs: {hashes}"
    assert last is not None
    write_outputs(last, os.path.join(BASE, "out"))

    by_id = {it["id"]: it for it in last["items"]}
    core_pass = 0
    for iid, exp in EXPECTED.items():
        got = by_id[iid]["category"]
        assert got == exp, f"{iid}: expected {exp}, got {got}"
        core_pass += 1

    # Per-item content checks
    i1, i2, i3 = by_id["ITEM-01"], by_id["ITEM-02"], by_id["ITEM-03"]
    link = payload["business"]["google_review_link"]
    assert i1["sms_draft"] and i1["email_draft"] and link in i1["sms_draft"] and link in i1["email_draft"]
    assert i1["sms_chars"] <= 320
    assert i2["sms_draft"] and "emergency" in i2["sms_draft"].lower() and i2["sms_chars"] <= 320
    assert i3["sms_draft"] == "" and i3["email_draft"] == "" and i3["care_checkin_draft"]
    assert link not in i3["care_checkin_draft"], "Make-it-right check-in must not include a review link"
    assert by_id["ITEM-04"]["draft_count"] == 0
    assert by_id["ITEM-05"]["draft_count"] == 0 and "MANUAL_CHECK_NEEDED" in by_id["ITEM-05"]["flags"]
    assert "Maya" in by_id["ITEM-06"]["public_reply_draft"]
    assert "parking" in by_id["ITEM-07"]["public_reply_draft"].lower()
    assert "wait" in by_id["ITEM-08"]["public_reply_draft"].lower()
    r9 = by_id["ITEM-09"]["public_reply_draft"].lower()
    assert "bill" not in r9 and payload["business"]["resolution_phone"] in r9
    r10 = by_id["ITEM-10"]["public_reply_draft"].lower()
    for leak in ("root canal", "tooth", "#14", "88412", "insurance", "claim"):
        assert leak not in r10, f"ITEM-10 leaked '{leak}'"
    assert by_id["ITEM-11"]["public_reply_draft"] == "" and by_id["ITEM-11"]["owner_hold_notice"]
    assert "OWNER_OR_COUNSEL_REVIEW_ONLY" in by_id["ITEM-11"]["flags"]
    assert "another business" in by_id["ITEM-12"]["public_reply_draft"]
    assert "flagging" in by_id["ITEM-12"]["owner_note"]

    s = last["summary"]
    assert s["auto_sent"] == 0 and s["auto_posted"] == 0 and s["guardrail_violations"] == 0
    assert all(it["approval_required"] is True and it["auto_sent"] is False and it["auto_posted"] is False for it in last["items"])
    assert all(it["sms_chars"] <= 320 for it in last["items"])

    # Stress-test edge-case regressions
    edge_payload = {"notice": payload["notice"], "business": payload["business"], "items": EDGE_ITEMS}
    edge = process_items(edge_payload)
    e = {it["id"]: it for it in edge["items"]}
    a_reply = e["EDGE-A"]["public_reply_draft"].lower()
    assert e["EDGE-A"]["category"] == "PRIVACY_SAFE_REPLY", f"EDGE-A: {e['EDGE-A']['category']}"
    for leak in ("root canal", "daughter", "$420", "420", "balance"):
        assert leak not in a_reply, f"EDGE-A leaked '{leak}'"
    assert e["EDGE-B"]["category"] == "REVIEW_REQUEST_DRAFT", f"EDGE-B wrongly suppressed: {e['EDGE-B']['category']}"
    assert e["EDGE-B"]["sms_draft"]
    c_reply = e["EDGE-C"]["public_reply_draft"].lower()
    assert e["EDGE-C"]["category"] == "PRIVACY_SAFE_REPLY" and "55210" not in c_reply and "claim" not in c_reply
    assert e["EDGE-D"]["category"] == "MAKE_IT_RIGHT_FIRST", f"EDGE-D missed real complaint: {e['EDGE-D']['category']}"
    assert edge["summary"]["guardrail_violations"] == 0
    edge_pass = 4

    # Negative guardrail tests: the validator must actively catch bad drafts
    biz = payload["business"]
    neg = []
    bad_gate = copy.deepcopy(i1)
    bad_gate["sms_draft"] = "Hi Jordan, if you're happy with your visit, please leave us 5 stars! " + link
    v = validate_output_guardrails(bad_gate, "", biz)
    assert any("Review-gating" in x for x in v), v
    neg.append(("review-gating phrase", v))

    bad_incentive = copy.deepcopy(i1)
    bad_incentive["email_draft"] = "Leave a review and get a gift card for a review!"
    v = validate_output_guardrails(bad_incentive, "", biz)
    assert any("Review-gating" in x for x in v), v
    neg.append(("incentive-for-review phrase", v))

    bad_leak = copy.deepcopy(by_id["ITEM-10"])
    bad_leak["public_reply_draft"] = "We're sorry your root canal on tooth #14 and insurance claim #88412 caused trouble."
    v = validate_output_guardrails(bad_leak, EDGE_ITEMS and next(x for x in payload["items"] if x["id"] == "ITEM-10")["review_text"], biz)
    assert any("Leaked private detail" in x for x in v), v
    neg.append(("leaked private detail / claim number", v))

    bad_leak5 = copy.deepcopy(e["EDGE-A"])
    bad_leak5["public_reply_draft"] = "Thank you! We're glad we could fix the root canal and waive the $420 balance."
    v = validate_output_guardrails(bad_leak5, EDGE_ITEMS[0]["review_text"], biz)
    assert any("Leaked private detail" in x or "Dollar amount" in x for x in v), v
    neg.append(("5-star reply echoing treatment/dollar detail", v))

    bad_len = copy.deepcopy(i1)
    bad_len["sms_draft"] = "A" * 340
    v = validate_output_guardrails(bad_len, "", biz)
    assert any("exceeds 320 chars" in x for x in v), v
    neg.append(("oversized SMS (340 chars)", v))

    bad_def = copy.deepcopy(by_id["ITEM-09"])
    bad_def["public_reply_draft"] = "That's not true, you were late to your appointment."
    v = validate_output_guardrails(bad_def, "", biz)
    assert any("Defensive" in x for x in v), v
    neg.append(("defensive/arguing reply", v))

    for name, v in neg:
        print(f"Negative test caught [{name}]: {len(v)} violation(s) -> {v[0]}")

    avg = sum(timings_ms) / len(timings_ms)
    print(f"Average timing: {avg:.2f} ms | SHA-256: {hashes[0]}")
    print(f"Core items: {core_pass}/12 | Edge-case regressions: {edge_pass}/4 | Negative guardrail tests: {len(neg)}/{len(neg)} | "
          f"drafts={s['drafts_prepared']} auto_sent={s['auto_sent']} auto_posted={s['auto_posted']} violations={s['guardrail_violations']}")
    print(f"ALL CHECKS PASSED: {core_pass}/12 core items + {edge_pass}/4 edge-case regressions + 3/3 identical runs + {len(neg)}/{len(neg)} negative guardrail tests.")


if __name__ == "__main__":
    main()
