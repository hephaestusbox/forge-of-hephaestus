#!/usr/bin/env python3
"""
Verification suite for Appointment Reminder & No-Show Rebooking Helper.
Checks routing, guardrails, offline safety (no network/send imports),
slot-invention prevention, deduplication, and 3-run determinism.
"""

from __future__ import annotations

import ast
import json
import time
from pathlib import Path

from appointment_helper import process_schedule, render_markdown

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample_schedule.json"
HELPER_SRC = HERE / "appointment_helper.py"

FORBIDDEN_IMPORTS = {"urllib", "requests", "http", "smtplib", "socket", "subprocess", "twilio", "httpx"}


def check_no_outbound_code() -> None:
    tree = ast.parse(HELPER_SRC.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in FORBIDDEN_IMPORTS:
                    found.add(root)
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root in FORBIDDEN_IMPORTS:
                found.add(root)
    assert not found, f"Forbidden network/send imports found: {found}"


def run_all_checks() -> None:
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))

    timings_ms = []
    outputs = []
    for _ in range(3):
        t0 = time.perf_counter()
        rep = process_schedule(data)
        md = render_markdown(rep)
        timings_ms.append(round((time.perf_counter() - t0) * 1000, 3))
        outputs.append((json.dumps(rep, sort_keys=True), md))

    assert outputs[0] == outputs[1] == outputs[2], "Non-deterministic output across 3 runs!"
    report = json.loads(outputs[0][0])
    md = outputs[0][1]

    checks = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        if not cond:
            raise AssertionError(f"FAILED [{name}]: {detail}")
        checks.append(name)

    check_no_outbound_code()
    checks.append("offline_ast_safety_no_network_or_send_imports")

    c = report["counts"]
    check("all_14_rows_accounted_for", sum(c.values()) == 14, f"got {c}")
    check("reminder_count_is_4", c["REMINDER_DRAFT"] == 4, f"got {c['REMINDER_DRAFT']}")
    check("noshow_rebook_count_is_2", c["NOSHOW_REBOOK_DRAFT"] == 2, f"got {c['NOSHOW_REBOOK_DRAFT']}")
    check("hold_count_is_4", c["HOLD_FOR_FRONT_DESK"] == 4, f"got {c['HOLD_FOR_FRONT_DESK']}")
    check("skip_count_is_4", c["SKIP_ALREADY_SET"] == 4, f"got {c['SKIP_ALREADY_SET']}")

    by_id = {}
    for bucket_name, items in report["buckets"].items():
        for it in items:
            by_id[it["id"]] = (bucket_name, it)

    check("hannah_sms_reminder", by_id["apt-01"][0] == "REMINDER_DRAFT" and by_id["apt-01"][1]["channel"] == "sms")
    check("devon_email_reminder_with_prep", by_id["apt-02"][0] == "REMINDER_DRAFT" and by_id["apt-02"][1]["channel"] == "email" and "10 minutes early" in by_id["apt-02"][1]["draft"])
    check("priya_new_patient_prep_included", by_id["apt-03"][0] == "REMINDER_DRAFT" and "insurance card" in by_id["apt-03"][1]["draft"])
    check("rachel_sms_reminder", by_id["apt-14"][0] == "REMINDER_DRAFT")

    check("priya_duplicate_skipped", by_id["apt-04"][0] == "SKIP_ALREADY_SET" and by_id["apt-04"][1]["draft"] is None)
    check("carlos_confirmed_skipped", by_id["apt-05"][0] == "SKIP_ALREADY_SET" and by_id["apt-05"][1]["draft"] is None)
    check("samira_already_rebooked_skipped", by_id["apt-12"][0] == "SKIP_ALREADY_SET" and by_id["apt-12"][1]["draft"] is None)
    check("noah_cancelled_skipped", by_id["apt-13"][0] == "SKIP_ALREADY_SET" and by_id["apt-13"][1]["draft"] is None)

    tessa = by_id["apt-06"][1]
    check("tessa_uses_provided_open_slots", by_id["apt-06"][0] == "NOSHOW_REBOOK_DRAFT" and "Tue Dec 29 at 11:00 AM" in tessa["draft"])
    marcus = by_id["apt-07"][1]
    check("marcus_does_not_invent_slots", by_id["apt-07"][0] == "NOSHOW_REBOOK_DRAFT" and "What day and time work best" in marcus["draft"] and "Tue Dec 29" not in marcus["draft"])

    check("keiko_repeat_noshow_held", by_id["apt-08"][0] == "HOLD_FOR_FRONT_DESK" and by_id["apt-08"][1]["draft"] is None)
    check("gary_sms_optout_held", by_id["apt-09"][0] == "HOLD_FOR_FRONT_DESK" and by_id["apt-09"][1]["draft"] is None)
    check("elena_billing_pain_held", by_id["apt-10"][0] == "HOLD_FOR_FRONT_DESK" and by_id["apt-10"][1]["draft"] is None)
    check("jordan_missing_contact_held", by_id["apt-11"][0] == "HOLD_FOR_FRONT_DESK" and by_id["apt-11"][1]["draft"] is None)

    # Regression: internal note containing "said"/"paid" must NOT leak into customer SMS via "id" substring
    reg_data = json.loads(json.dumps(data))
    reg_data["appointments"][0]["notes"] = "Patient said they paid balance last Friday."
    reg_rep = process_schedule(reg_data)
    hannah_reg = [x for x in reg_rep["buckets"]["REMINDER_DRAFT"] if x["id"] == "apt-01"][0]
    check("internal_note_does_not_leak_via_id_substring", "paid balance" not in hannah_reg["draft"] and "Quick note:" not in hannah_reg["draft"], hannah_reg["draft"])

    check("markdown_includes_draft_only_boundary", "DRAFT-ONLY" in md and "Zero messages sent" in md)

    print(f"ALL {len(checks)} CHECKS PASSED")
    print(f"3-run timings (ms): {timings_ms}")
    print(f"Bucket counts: {c}")


if __name__ == "__main__":
    run_all_checks()
