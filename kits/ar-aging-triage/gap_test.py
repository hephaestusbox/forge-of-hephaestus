#!/usr/bin/env python3
"""gap_test.py - Honest boundary and real-world failure-mode tests for ar_triage.py.

Nothing is patched to hide these limits; each test runs the real CLI and prints
exact behavior so operators know where manual review is still required.
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GAP_DIR = os.path.join(HERE, "gap_out")
os.makedirs(GAP_DIR, exist_ok=True)


def run_case(name: str, rows: list[list[str]]) -> tuple[dict, list[dict], str]:
    csv_p = os.path.join(GAP_DIR, f"{name}.csv")
    out_p = os.path.join(GAP_DIR, f"{name}_out")
    header = [
        "invoice_id", "customer", "customer_email", "invoice_date",
        "terms", "due_date", "amount", "amount_paid", "status", "promise_date",
    ]
    with open(csv_p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    p = subprocess.run(
        [sys.executable, os.path.join(HERE, "ar_triage.py"), csv_p, "--as-of", "2026-12-19", "--out-dir", out_p, "--no-color"],
        cwd=HERE,
        capture_output=True,
        text=True,
        check=True,
    )
    with open(os.path.join(out_p, "ar_report.json"), "r", encoding="utf-8") as fh:
        rep = json.load(fh)
    with open(os.path.join(out_p, "quarantine.csv"), "r", encoding="utf-8") as fh:
        quar = list(csv.DictReader(fh))
    with open(os.path.join(out_p, "followup_drafts.md"), "r", encoding="utf-8") as fh:
        drafts = fh.read()
    return rep, quar, drafts


def main() -> None:
    print("=== GAP / BOUNDARY TESTS (real CLI runs, as-of 2026-12-19) ===\n")

    # (a) Ambiguous slash dates (US vs EU)
    rep, quar, _ = run_case("slash_dates", [
        ["G-1", "Alpha Co", "a@x.example", "2026-01-01", "Net 30", "03/04/2026", "$1,000.00", "", "open", ""],
        ["G-2", "Beta Co", "b@x.example", "2026-01-01", "Net 30", "18/04/2026", "$1,000.00", "", "open", ""],
    ])
    with open(os.path.join(GAP_DIR, "slash_dates_out", "collections_queue.csv"), "r", encoding="utf-8") as fh:
        qrows = list(csv.DictReader(fh))
    print("(a) Ambiguous slash dates:")
    print(f"    03/04/2026 -> parsed as due_date={qrows[0]['due_date']} ({qrows[0]['days_past_due']}d past due, US MM/DD/YYYY; 30d off if EU DD/MM/YYYY, zero warning)")
    print(f"    18/04/2026 -> quarantined: {quar[0]['reason']} ({quar[0]['detail']})\n")

    # (b) Multi-currency
    rep, quar, _ = run_case("multicurrency", [
        ["G-3", "US Client", "us@x.example", "2026-10-01", "Net 30", "2026-10-31", "$5,000.00", "", "open", ""],
        ["G-4", "EU Client", "eu@x.example", "2026-10-01", "Net 30", "2026-10-31", "€5,000.00", "", "open", ""],
        ["G-5", "UK Client", "uk@x.example", "2026-10-01", "Net 30", "2026-10-31", "GBP 4,000.00", "", "open", ""],
    ])
    print("(b) Multi-currency:")
    print(f"    open_ar=${rep['total_open_ar']} (USD control only); quarantined={len(quar)} ({[q['reason'] for q in quar]})\n")

    # (c) Credit memos & overpayments
    rep, quar, _ = run_case("credits_overpay", [
        ["G-6", "Client A", "a@x.example", "2026-10-01", "Net 30", "2026-10-31", "-$750.00", "", "open", ""],
        ["G-7", "Client B", "b@x.example", "2026-10-01", "Net 30", "2026-10-31", "$1,000.00", "$1,250.00", "open", ""],
    ])
    print("(c) Credit memos & overpayments:")
    for q in quar:
        print(f"    line {q['line_number']}: {q['reason']} -> {q['detail']}")
    print()

    # (d) Customer name drift (no fuzzy matching)
    rep, _, drafts = run_case("name_drift", [
        ["G-8", "Acme Corp", "ap@acme.example", "2026-10-01", "Net 30", "2026-10-31", "$2,000.00", "", "open", ""],
        ["G-9", "Acme Corp.", "ap@acme.example", "2026-10-05", "Net 30", "2026-11-04", "$3,000.00", "", "open", ""],
    ])
    print("(d) Customer name drift ('Acme Corp' vs 'Acme Corp.'):")
    print(f"    consolidated emails generated = {rep['consolidated_drafts']['customer_emails']} (NOT fuzzy-merged; trailing period splits customer into 2 emails)\n")

    # (e) Missing email + disputed-with-broken-promise precedence
    rep, _, drafts = run_case("missing_email_dispute", [
        ["G-10", "NoEmail LLC", "", "2026-10-01", "Net 30", "2026-10-31", "$1,800.00", "", "open", ""],
        ["G-11", "Dispute Co", "d@x.example", "2026-08-01", "Net 30", "2026-08-31", "$9,000.00", "", "disputed", "2026-12-01"],
    ])
    print("(e) Missing email & disputed-with-broken-promise precedence:")
    print(f"    missing email placeholder in draft? {'[MISSING EMAIL' in drafts}")
    print(f"    disputed invoice with past promise_date kept out of drafts? {'G-11' not in drafts} (disputed count={rep['rows_disputed']}, broken_promises={rep['broken_promises']['count']})")


if __name__ == "__main__":
    main()
