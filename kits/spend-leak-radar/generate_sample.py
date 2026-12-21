#!/usr/bin/env python3
"""
generate_sample.py - Generates SYNTHETIC business card statement CSVs and ground truth
for testing spend_leak_radar.py. Seed: 20261221. All data is 100% synthetic.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import random


SEED = 20261221
HEADERS = ["Date", "Description", "Amount", "Card", "Category", "Type", "Currency", "Status"]


def build_sample(out_csv: str, truth_json: str) -> None:
    rng = random.Random(SEED)
    rows = []

    def add(date_s, desc, amt_s, card="OPS-4410", cat="Software", tx_type="Debit", ccy="USD", status="Posted"):
        rows.append([date_s, desc, amt_s, card, cat, tx_type, ccy, status])

    months = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]

    # 1. Clean monthly subscriptions (negative-debits convention, like Chase/Mercury)
    for m in months:
        add(f"{m}-02", "GOOGLE *WORKSPACE MOUNTAIN VIEW CA", "-144.00", "OPS-4410", "Software")
        add(f"{m}-04", "INTUIT *QUICKBOOKS ONLINE", "-90.00", "OPS-4410", "Accounting")
        add(f"{m}-06", "GUSTO PAYROLL SAN FRANCISCO CA", "-120.00", "OPS-4410", "Payroll")
        add(f"{m}-08", "CLOUDFLARE.COM/BILL SAN FRANCISCO CA", "-25.00", "ENG-1190", "Infrastructure")
        add(f"{m}-11", "LINEAR.APP SAN FRANCISCO CA", "-32.00", "ENG-1190", "Software")
        add(f"{m}-14", "1PASSWORD *BUSINESS", "-64.00", "OPS-4410", "Security")
        # Card autopay payments (must be excluded)
        add(f"{m}-25", "AUTOPAY PAYMENT - THANK YOU", "2500.00", "OPS-4410", "Payment", "Payment")

    # Quarterly clean subscription
    for d in ("2026-06-15", "2026-09-15", "2026-12-15"):
        add(d, "BACKBLAZE QUARTERLY ARCHIVE", "-150.00", "ENG-1190", "Infrastructure")

    # 2. Planted PRICE_CREEP (3 vendors)
    for i, m in enumerate(months):
        slack_amt = "-72.00" if i < 3 else "-96.00"
        add(f"{m}-05", f"SLACK *PRO PLAN #{4100 + i} SAN FRANCISCO CA", slack_amt, "OPS-4410", "Software")

        hub_amt = "-90.00" if i < 4 else "-119.00"
        add(f"{m}-09", f"HUBSPOT.COM/BILL INV-{8800 + i} BOSTON MA", hub_amt, "MKT-8821", "Marketing")

        canva_amt = "-15.00" if i < 3 else "-18.00"
        add(f"{m}-16", "CANVA *PRO", canva_amt, "MKT-8821", "Design")

    # 3. Planted SHADOW_DUPLICATE_CARD (2 vendors billed on 2 cards each)
    for i, m in enumerate(months):
        add(f"{m}-07", f"NOTION LABS INC *{1000 + i} SAN FRANCISCO CA", "-24.00", "OPS-4410", "Software")
        add(f"{m}-18", f"NOTION LABS INC *{2000 + i} SAN FRANCISCO CA", "-24.00", "MKT-8821", "Software")

        add(f"{m}-10", f"FIGMA *DESIGN #{300 + i} SAN FRANCISCO CA", "-45.00", "OPS-4410", "Design")
        add(f"{m}-20", f"FIGMA *DESIGN #{700 + i} SAN FRANCISCO CA", "-30.00", "ENG-1190", "Design")

    # 4. Planted DOUBLE_CHARGE (2 un-refunded)
    add("2026-11-12", "ADOBE *CREATIVE CLOUD SAN JOSE CA", "-89.99", "OPS-4410", "Software")
    add("2026-11-13", "ADOBE *CREATIVE CLOUD SAN JOSE CA", "-89.99", "OPS-4410", "Software")

    add("2026-12-03", "FEDEX OFFICE #0812 PORTLAND OR", "-142.50", "OPS-4410", "Shipping")
    add("2026-12-03", "FEDEX OFFICE #0812 PORTLAND OR", "-142.50", "OPS-4410", "Shipping")

    # 5. Refunded double charge (MUST NOT be flagged as DOUBLE_CHARGE)
    add("2026-10-05", "ZOOM.US 888-799-9666 SAN JOSE CA", "-45.00", "OPS-4410", "Software")
    add("2026-10-05", "ZOOM.US 888-799-9666 SAN JOSE CA", "-45.00", "OPS-4410", "Software")
    add("2026-10-08", "ZOOM.US 888-799-9666 SAN JOSE CA", "45.00", "OPS-4410", "Software", "Refund")

    # 6. Planted LARGE_OUTLIER (AWS spike in Dec)
    aws_vals = ["-182.40", "-188.10", "-191.00", "-185.50", "-194.20", "-740.00"]
    for m, val in zip(months, aws_vals):
        add(f"{m}-10", "AWS CLOUD SERVICES SEATTLE WA", val, "ENG-1190", "Infrastructure")

    # 7. Planted FEE_LEAK (2 fee groups)
    for d in ("2026-07-22", "2026-09-19", "2026-11-24"):
        add(d, "MERCURY OUTGOING WIRE FEE", "-25.00", "OPS-4410", "Bank Fees")
    add("2026-08-14", "AMEX FOREIGN TRANSACTION FEE", "-18.40", "MKT-8821", "Bank Fees")
    add("2026-11-02", "AMEX FOREIGN TRANSACTION FEE", "-21.60", "MKT-8821", "Bank Fees")

    # 8. Normal one-off business purchases (no leaks)
    one_offs = [
        ("SQ *BLUE BOTTLE COFFEE", "OPS-4410", "Meals", 8, 26),
        ("TST* PINE STATE BISCUITS", "OPS-4410", "Meals", 18, 54),
        ("OFFICE DEPOT #412", "OPS-4410", "Supplies", 22, 110),
        ("HOME DEPOT #1092", "OPS-4410", "Supplies", 35, 160),
        ("UPS STORE #2210", "MKT-8821", "Shipping", 14, 65),
        ("DELTA AIR LINES", "OPS-4410", "Travel", 240, 520),
        ("STAMPS.COM POSTAGE", "MKT-8821", "Shipping", 19, 49),
        ("BEST BUY #0488", "ENG-1190", "Hardware", 45, 290),
    ]
    start_d = dt.date(2026, 7, 1)
    for _ in range(88):
        merch, card, cat, lo, hi = rng.choice(one_offs)
        day_off = rng.randint(0, 170)
        tx_d = start_d + dt.timedelta(days=day_off)
        amt = rng.randint(lo * 100, hi * 100) / 100.0
        add(tx_d.isoformat(), merch, f"-{amt:.2f}", card, cat)

    # 9. Pending/declined and $0 authorizations (must be skipped cleanly)
    add("2026-12-19", "STRIPE *TEST HOLD", "-99.00", "OPS-4410", "Software", "Debit", "USD", "Pending")
    add("2026-12-19", "STRIPE *TEST HOLD", "-99.00", "OPS-4410", "Software", "Debit", "USD", "Declined")
    add("2026-12-20", "ADOBE *CREATIVE CLOUD SAN JOSE CA", "-89.99", "OPS-4410", "Software", "Debit", "USD", "Void")
    add("2026-10-11", "VERCEL TRIAL AUTH", "0.00", "ENG-1190", "Software")
    add("2026-11-04", "ANTHROPIC CARD CHECK", "0.00", "ENG-1190", "Software")

    # 10. Malformed rows (must be quarantined with exact line numbers)
    add("2026-02-30", "BROKEN DATE VENDOR", "-55.00", "OPS-4410", "Software")
    add("2026-11-15", "CORRUPT AMOUNT VENDOR", "TBD", "OPS-4410", "Software")
    add("2026-11-16", "   ", "-42.00", "MKT-8821", "Misc")
    add("2026-11-17", "HETZNER ONLINE GMBH", "-38.50", "ENG-1190", "Infrastructure", "Debit", "EUR", "Posted")
    add("2026-11-18", "NAN AMOUNT VENDOR", "NaN", "ENG-1190", "Software")

    rng.shuffle(rows)

    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        w.writerows(rows)

    truth = {
        "synthetic_seed": SEED,
        "total_rows": len(rows),
        "expected_quarantined": 5,
        "expected_skipped_non_posted": 3,
        "expected_skipped_zero": 2,
        "expected_excluded_payments": 6,
        "expected_refund_offsets": 1,
        "expected_double_charges": {
            "ADOBE": "89.99",
            "FEDEX OFFICE": "142.50",
        },
        "expected_price_creep": {
            "SLACK": "288.00",
            "HUBSPOT": "348.00",
            "CANVA": "36.00",
        },
        "expected_shadow_cards": {
            "NOTION LABS INC": "288.00",
            "FIGMA": "360.00",
        },
        "expected_outliers": ["AWS CLOUD SERVICES"],
        "expected_fee_leaks": {
            "MERCURY OUTGOING WIRE FEE": "75.00",
            "AMEX FOREIGN TRANSACTION FEE": "40.00",
        },
        "must_not_flag_double": ["ZOOM"],
    }
    with open(truth_json, "w", encoding="utf-8") as f:
        json.dump(truth, f, indent=2)
    print(f"Generated {out_csv} ({len(rows)} rows) and {truth_json}")


def build_bench_10k(out_csv: str) -> None:
    rng = random.Random(SEED + 1)
    merchants = [f"SYNTH VENDOR {i:03d}" for i in range(120)]
    cards = ["OPS-4410", "MKT-8821", "ENG-1190", "FIN-2205"]
    start_d = dt.date(2026, 1, 1)
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for i in range(10000):
            d = (start_d + dt.timedelta(days=rng.randint(0, 350))).isoformat()
            m = rng.choice(merchants)
            amt = f"-{rng.randint(500, 45000) / 100:.2f}"
            w.writerow([d, m, amt, rng.choice(cards), "Ops", "Debit", "USD", "Posted"])
    print(f"Generated {out_csv} (10000 rows)")


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    build_sample(os.path.join(base, "sample_statement.csv"), os.path.join(base, "sample_truth.json"))
    build_bench_10k(os.path.join(base, "bench_10k.csv"))
