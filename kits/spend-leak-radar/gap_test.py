#!/usr/bin/env python3
"""
gap_test.py - Honest known-boundary tests documenting what spend_leak_radar.py
CANNOT catch automatically (false-positive and false-negative edges).
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(BASE, "spend_leak_radar.py")


def run_case(name: str, rows: list[list[str]]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, f"{name}.csv")
        out = os.path.join(tmp, "out")
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Date", "Description", "Amount", "Card"])
            w.writerows(rows)
        subprocess.run([sys.executable, SCRIPT, p, "--out-dir", out, "--no-color"], check=True, capture_output=True)
        with open(os.path.join(out, "spend_report.json")) as rf:
            rep = json.load(rf)
        with open(os.path.join(out, "findings.csv")) as ff:
            findings = list(csv.DictReader(ff))
        return {"report": rep, "findings": findings}


def main() -> int:
    # Gap 1: Same-day legitimate identical flat-rate purchases (e.g., two $25 airport parking / flat-rate courier runs)
    g1 = run_case("legit_same_day", [
        ["2026-11-04", "CITY EXPRESS COURIER", "-25.00", "OPS-4410"],
        ["2026-11-04", "CITY EXPRESS COURIER", "-25.00", "OPS-4410"],
    ])
    print("GAP 1 (Legitimate identical flat-rate same-day purchases):")
    print(f"  Flagged as DOUBLE_CHARGE: {g1['report']['finding_counts'].get('DOUBLE_CHARGE', 0)} (expected false positive — requires human review before disputing)")

    # Gap 2: Merchant rebrand / descriptor drift across months
    g2 = run_case("descriptor_drift", [
        ["2026-07-05", "ACME DESIGN CO", "-49.00", "OPS-4410"],
        ["2026-08-05", "ACME DESIGN CO", "-49.00", "OPS-4410"],
        ["2026-09-05", "ACME CLOUD TECHNOLOGIES LLC", "-79.00", "OPS-4410"],
        ["2026-10-05", "ACME CLOUD TECHNOLOGIES LLC", "-79.00", "OPS-4410"],
    ])
    print("GAP 2 (Merchant legal-name rebrand mid-year):")
    print(f"  PRICE_CREEP flagged: {g2['report']['finding_counts'].get('PRICE_CREEP', 0)} (0 — different normalized merchant keys cannot be linked without a vendor alias table)")

    # Gap 3: Annual subscription in a 6-month export (only 1 charge visible)
    g3 = run_case("annual_in_6mo", [
        ["2026-09-12", "ANNUAL ERP SUITE", "-2400.00", "OPS-4410"],
    ])
    print("GAP 3 (Annual subscription inside a 6-month CSV export):")
    print(f"  Recurring vendors detected: {g3['report']['recurring_vendors_count']} (0 — needs >=3 charges or a multi-year export to detect cadence)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
