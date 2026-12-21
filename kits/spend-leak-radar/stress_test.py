#!/usr/bin/env python3
"""
stress_test.py - Independent verification suite + 3-run timing benchmark + 10k-row perf check
for spend_leak_radar.py.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

BASE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(BASE, "spend_leak_radar.py")
SAMPLE_CSV = os.path.join(BASE, "sample_statement.csv")
TRUTH_JSON = os.path.join(BASE, "sample_truth.json")
BENCH_CSV = os.path.join(BASE, "bench_10k.csv")

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print(f"  [FAIL] {name}: {detail}")


def run_cli(csv_path: str, out_dir: str, extra_args=None) -> tuple[int, str, str, float]:
    cmd = [sys.executable, SCRIPT, csv_path, "--out-dir", out_dir, "--no-color"] + (extra_args or [])
    t0 = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True)
    ms = (time.perf_counter() - t0) * 1000.0
    return p.returncode, p.stdout, p.stderr, ms


def main() -> int:
    with open(TRUTH_JSON, "r", encoding="utf-8") as f:
        truth = json.load(f)

    print("=== 1. Three-run determinism & timing test on sample_statement.csv ===")
    timings = []
    reports = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(1, 4):
            out_dir = os.path.join(tmp, f"run_{i}")
            rc, out, err, ms = run_cli(SAMPLE_CSV, out_dir)
            timings.append(ms)
            check(f"run_{i}_exit_0", rc == 0, f"rc={rc} stderr={err}")
            with open(os.path.join(out_dir, "spend_report.json")) as rf:
                rep = json.load(rf)
            reports.append(rep)

        # Determinism check (ignoring elapsed_ms)
        r1 = {k: v for k, v in reports[0].items() if k != "elapsed_ms"}
        r2 = {k: v for k, v in reports[1].items() if k != "elapsed_ms"}
        r3 = {k: v for k, v in reports[2].items() if k != "elapsed_ms"}
        check("deterministic_across_3_runs", r1 == r2 == r3, "reports differed across runs")
        print(f"  3-run wall timings: {[round(t, 1) for t in timings]} ms (median {sorted(timings)[1]:.1f} ms)")

        # Detailed ground-truth checks on run_1
        out1 = os.path.join(tmp, "run_1")
        rep = reports[0]
        check("sign_mode_auto_negative", rep["effective_sign_mode"] == "negative-debits", str(rep["effective_sign_mode"]))
        check("total_rows", rep["stats"]["total_rows"] == truth["total_rows"], str(rep["stats"]))
        check("quarantined_count", rep["stats"]["quarantined"] == truth["expected_quarantined"], str(rep["stats"]))
        check("skipped_non_posted", rep["stats"]["skipped_non_posted"] == truth["expected_skipped_non_posted"], str(rep["stats"]))
        check("skipped_zero", rep["stats"]["skipped_zero"] == truth["expected_skipped_zero"], str(rep["stats"]))
        check("excluded_payments", rep["stats"]["excluded_payments"] == truth["expected_excluded_payments"], str(rep["stats"]))
        check("refund_offsets", rep["refund_offsets_matched"] == truth["expected_refund_offsets"], str(rep["refund_offsets_matched"]))

        with open(os.path.join(out1, "findings.csv")) as ff:
            findings = list(csv.DictReader(ff))
        with open(os.path.join(out1, "quarantine.csv")) as qf:
            quarantined = list(csv.DictReader(qf))
        with open(os.path.join(out1, "recurring_ledger.csv")) as rf:
            recurring = list(csv.DictReader(rf))
        with open(os.path.join(out1, "dispute_and_cancel_drafts.md")) as df:
            drafts_md = df.read()

        # Check double charges
        dbls = {f["merchant_key"]: f["direct_impact_usd"] for f in findings if f["kind"] == "DOUBLE_CHARGE"}
        for m, amt in truth["expected_double_charges"].items():
            check(f"double_charge_{m}", any(m in k and v == amt for k, v in dbls.items()), f"got {dbls}")
        for m in truth["must_not_flag_double"]:
            check(f"refund_offset_prevents_false_double_{m}", not any(m in k for k in dbls), f"falsely flagged {dbls}")

        # Check price creep
        creeps = {f["merchant_key"]: f["annualized_impact_usd"] for f in findings if f["kind"] == "PRICE_CREEP"}
        for m, ann in truth["expected_price_creep"].items():
            check(f"price_creep_{m}", any(m in k and v == ann for k, v in creeps.items()), f"got {creeps}")

        # Check shadow duplicate cards
        shadows = {f["merchant_key"]: f["annualized_impact_usd"] for f in findings if f["kind"] == "SHADOW_DUPLICATE_CARD"}
        for m, ann in truth["expected_shadow_cards"].items():
            check(f"shadow_card_{m}", any(m in k and v == ann for k, v in shadows.items()), f"got {shadows}")

        check("aws_not_falsely_flagged_as_price_creep", "AWS CLOUD SERVICES" not in creeps, f"AWS wrongly in creeps: {creeps}")
        check("merchant_norm_preserves_adobe_creative", "ADOBE CREATIVE CLOUD" in dbls, f"got {dbls}")
        check("merchant_norm_preserves_slack_pro", "SLACK PRO PLAN" in creeps, f"got {creeps}")

        # Check outliers
        outs = [f["merchant_key"] for f in findings if f["kind"] == "LARGE_OUTLIER"]
        for m in truth["expected_outliers"]:
            check(f"outlier_{m}", any(m in k for k in outs), f"got {outs}")

        # Check fee leaks
        fees = {f["merchant_key"]: f["direct_impact_usd"] for f in findings if f["kind"] == "FEE_LEAK"}
        for m, amt in truth["expected_fee_leaks"].items():
            check(f"fee_leak_{m}", any(m in k and v == amt for k, v in fees.items()), f"got {fees}")

        # Check quarantine reasons
        q_reasons = sorted(q["reason"] for q in quarantined)
        check("quarantine_has_bad_date", "BAD_DATE" in q_reasons, str(q_reasons))
        check("quarantine_has_bad_amount", q_reasons.count("BAD_AMOUNT") == 2, str(q_reasons))
        check("quarantine_has_blank_merchant", "BLANK_MERCHANT" in q_reasons, str(q_reasons))
        check("quarantine_has_non_usd", "NON_USD_CURRENCY" in q_reasons, str(q_reasons))

        # Check quarterly cadence detected
        check("quarterly_cadence_detected", any(r["cadence"] == "QUARTERLY" for r in recurring), str([r["cadence"] for r in recurring]))

        # Check drafts generated and marked review-only
        check("drafts_has_review_banner", "[DRAFT - REVIEW BEFORE SENDING]" in drafts_md, "missing review banner")
        check("drafts_has_adobe_dispute", "ADOBE" in drafts_md and "$89.99" in drafts_md, "missing Adobe draft")
        check("drafts_has_slack_creep", "SLACK" in drafts_md and "$288.00/yr" in drafts_md, "missing Slack creep draft")
        check("drafts_has_shadow_checklist", "NOTION LABS INC" in drafts_md and "FIGMA" in drafts_md, "missing shadow card checklist")

        # 2. Positive-debits (Amex/Ramp style) & Split Debit/Credit CSV compatibility
        print("=== 2. Format compatibility (Amex positive-debits & split Debit/Credit) ===")
        amex_csv = os.path.join(tmp, "amex.csv")
        with open(amex_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Transaction Date", "Merchant", "Amount", "Cardholder"])
            w.writerow(["07/01/2026", "GITHUB INC", "44.00", "ENG-01"])
            w.writerow(["07/01/2026", "GITHUB INC", "44.00", "ENG-01"])
            w.writerow(["08/01/2026", "GITHUB INC", "44.00", "ENG-01"])
        rc, _, err, _ = run_cli(amex_csv, os.path.join(tmp, "amex_out"))
        check("amex_positive_debits_ok", rc == 0, err)
        with open(os.path.join(tmp, "amex_out", "spend_report.json")) as rf:
            amex_rep = json.load(rf)
        check("amex_sign_mode_detected", amex_rep["effective_sign_mode"] == "positive-debits", str(amex_rep))
        check("amex_double_charge_found", amex_rep["finding_counts"].get("DOUBLE_CHARGE") == 1, str(amex_rep))

        split_csv = os.path.join(tmp, "split.csv")
        with open(split_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Post Date", "Payee", "Debit", "Credit", "Account"])
            w.writerow(["2026-09-01", "WIRE FEE", "30.00", "", "CHK-01"])
            w.writerow(["2026-09-02", "ACME SAAS", "50.00", "", "CHK-01"])
            w.writerow(["2026-09-02", "ACME SAAS", "50.00", "", "CHK-01"])
            w.writerow(["2026-09-04", "ACME SAAS", "", "50.00", "CHK-01"])
        rc, _, err, _ = run_cli(split_csv, os.path.join(tmp, "split_out"))
        check("split_debit_credit_ok", rc == 0, err)
        with open(os.path.join(tmp, "split_out", "spend_report.json")) as rf:
            split_rep = json.load(rf)
        check("split_refund_offset_works", split_rep["refund_offsets_matched"] == 1 and split_rep["finding_counts"].get("DOUBLE_CHARGE", 0) == 0, str(split_rep))
        check("split_fee_found", split_rep["finding_counts"].get("FEE_LEAK") == 1, str(split_rep))

        # 3. 10k-row performance benchmark
        if os.path.exists(BENCH_CSV):
            print("=== 3. 10,000-row performance benchmark ===")
            rc, _, err, ms10k = run_cli(BENCH_CSV, os.path.join(tmp, "bench_out"))
            check("bench_10k_exit_0", rc == 0, err)
            check("bench_10k_under_2s", ms10k < 2000.0, f"took {ms10k:.1f} ms")
            print(f"  10,000-row audit wall time: {ms10k:.1f} ms")

    print(f"\nStress test summary: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
