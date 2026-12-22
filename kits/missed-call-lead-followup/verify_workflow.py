#!/usr/bin/env python3
"""
verify_workflow.py — Runs 3x deterministic verification + regression edge-case tests
+ guardrail negative tests for the Missed-Call & New-Lead Instant Follow-Up kit.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from followup_helper import process_leads, validate_draft_guardrails

BASE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(BASE, "sample_leads.json")

EXPECTED_CATEGORIES = {
    "LEAD-01": "URGENT_SERVICE",
    "LEAD-02": "URGENT_SERVICE",
    "LEAD-03": "SAFETY_EMERGENCY",
    "LEAD-04": "STANDARD_LEAD",
    "LEAD-05": "STANDARD_LEAD",
    "LEAD-06": "OUT_OF_AREA",
    "LEAD-07": "SPAM_SKIP",
    "LEAD-08": "DUPLICATE_MERGED",
    "LEAD-09": "STANDARD_LEAD",
    "LEAD-10": "INVALID_CONTACT",
}


def main() -> None:
    with open(SAMPLE, "r", encoding="utf-8") as f:
        payload = json.load(f)

    hashes = []
    timings_ms = []
    last_report = None

    for run_idx in range(1, 4):
        t0 = time.perf_counter()
        report = process_leads(payload)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        timings_ms.append(dt_ms)
        digest = hashlib.sha256(json.dumps(report, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        hashes.append(digest)
        last_report = report
        print(f"Run {run_idx}/3: {dt_ms:.2f} ms | sha256={digest} | violations={report['summary']['guardrail_violations']}")

    assert len(set(hashes)) == 1, f"Non-deterministic output across runs: {hashes}"
    assert last_report is not None

    by_id = {it["id"]: it for it in last_report["items"]}
    for lid, expected_cat in EXPECTED_CATEGORIES.items():
        actual = by_id[lid]["category"]
        assert actual == expected_cat, f"{lid}: expected {expected_cat}, got {actual}"

    # Hard invariants
    assert last_report["summary"]["auto_sent"] == 0
    assert last_report["summary"]["guardrail_violations"] == 0
    assert all(it["approval_required"] is True and it["auto_sent"] is False for it in last_report["items"])
    assert by_id["LEAD-03"]["followup_24h_draft"] == ""
    assert "911" in by_id["LEAD-03"]["immediate_sms_draft"]
    assert by_id["LEAD-07"]["immediate_sms_draft"] == ""
    assert by_id["LEAD-08"]["immediate_sms_draft"] == ""
    assert by_id["LEAD-09"]["after_hours"] is True and "closed" in by_id["LEAD-09"]["immediate_sms_draft"].lower()
    assert by_id["LEAD-10"]["immediate_sms_draft"] == ""

    # Regression edge cases caught during lab testing:
    # 1. Negated safety phrase ("no smell of gas") should NOT trigger false emergency
    # 2. Repeat caller who dropped first call then called back 3 min later with a burst pipe MUST escalate
    edge_payload = {
        "notice": "REGRESSION EDGE CASE DATA",
        "business": payload["business"],
        "leads": [
            {
                "id": "EDGE-A",
                "source": "web_form",
                "received_at": "2026-12-22T11:00:00",
                "caller_name": "Tom B.",
                "phone": "(503) 555-0191",
                "email": "",
                "zip": "97214",
                "message": "Furnace makes a loud clicking sound. There is no smell of gas, just noisy."
            },
            {
                "id": "EDGE-B1",
                "source": "missed_call_no_voicemail",
                "received_at": "2026-12-22T11:05:00",
                "caller_name": "",
                "phone": "(503) 555-0192",
                "email": "",
                "zip": "",
                "message": ""
            },
            {
                "id": "EDGE-B2",
                "source": "missed_call_voicemail",
                "received_at": "2026-12-22T11:08:00",
                "caller_name": "Lisa W.",
                "phone": "(503) 555-0192",
                "email": "",
                "zip": "97214",
                "message": "Sorry my first call dropped! There is a burst pipe flooding our laundry room!"
            }
        ]
    }
    edge_rep = process_leads(edge_payload)
    edge_by_id = {it["id"]: it for it in edge_rep["items"]}
    assert edge_by_id["EDGE-A"]["category"] == "STANDARD_LEAD", f"EDGE-A false-positived: {edge_by_id['EDGE-A']['category']}"
    assert edge_by_id["EDGE-B2"]["category"] == "SAFETY_EMERGENCY", f"EDGE-B2 was suppressed: {edge_by_id['EDGE-B2']['category']}"

    # Negative guardrail tests
    v_price = validate_draft_guardrails("We can replace it for $450 tomorrow!", "", "")
    assert len(v_price) == 1 and "Price figure" in v_price[0]
    v_len = validate_draft_guardrails("A" * 340, "", "")
    assert len(v_len) == 1 and "exceeds 320 chars" in v_len[0]

    print(f"ALL CHECKS PASSED: 10/10 core leads + 2/2 regression edge cases + 3/3 identical runs (avg {sum(timings_ms)/len(timings_ms):.2f} ms) + 2/2 negative guardrail tests.")


if __name__ == "__main__":
    main()
