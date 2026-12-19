#!/usr/bin/env python3
"""generate_sample.py - Generates SYNTHETIC AR test data with independent ground truth.

Seed: 20261219 (fictional B2B customers only; zero real client data).
Computes sample_truth.json using its own independent math (does NOT import ar_triage.py).
Also creates bench_5k.csv (5,000 synthetic rows) for throughput timing.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import random
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
AS_OF = dt.date(2026, 12, 19)
TWO_DP = Decimal("0.01")

CUSTOMERS = [
    ("Northwind Packaging LLC", "ap@northwindpack.example"),
    ("Alder Creek Logistics", "billing@aldercreek.example"),
    ("Redwood Mechanical Inc", "finance@redwoodmech.example"),
    ("Cascade Precision Tools", "payables@cascadetools.example"),
    ("Harborline Cold Storage", "ap@harborlinecold.example"),
    ("Summit Millwork Supply", "accounts@summitmill.example"),
    ("Ironwood Fabrication Co", "billing@ironwoodfab.example"),
    ("Clearwater Fleet Services", "ap@clearwaterfleet.example"),
    ("Pinehurst Commercial HVAC", "finance@pinehursthvac.example"),
    ("Bluebell Specialty Foods", "ap@bluebellfoods.example"),
    ("Cedarstone Roofing Group", "billing@cedarstoneroof.example"),
    ("Copperfield Electrical", "payables@copperfield.example"),
    ("Meadowbrook Landscaping", "ap@meadowbrook.example"),
    ("Silverline Freight Co", "billing@silverlinefreight.example"),
    ("Oakridge Paper & Box", "ap@oakridgebox.example"),
    ("Granite Peak Plumbing", "accounts@graniteplumb.example"),
    ("Vanguard Sign & Print", "ap@vanguardsign.example"),
    ("Sunbelt Janitorial Pro", "billing@sunbeltclean.example"),
    ("Bayside Marine Repair", "ap@baysidemarine.example"),
    ("Keystone Warehouse Ops", "finance@keystoneops.example"),
]

HEADER = [
    "invoice_id", "customer", "customer_email", "invoice_date",
    "terms", "due_date", "amount", "amount_paid", "status", "promise_date",
]


def q2(v: Decimal) -> Decimal:
    return v.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def fmt_date_variant(d: dt.date, idx: int) -> str:
    m = idx % 5
    if m == 0:
        return d.isoformat()
    if m == 1:
        return d.strftime("%m/%d/%Y")
    if m == 2:
        return d.strftime("%b %d, %Y")
    if m == 3:
        return d.strftime("%d-%b-%Y")
    return d.strftime("%Y/%m/%d")


def fmt_money_variant(v: Decimal, idx: int) -> str:
    m = idx % 4
    if m == 0:
        return f"${v:,.2f}"
    if m == 1:
        return f"{v:.2f}"
    if m == 2:
        return f"USD {v:,.2f}"
    return f"${v:.2f}"


def generate_sample():
    rng = random.Random(20261219)
    rows: list[list[str]] = []

    truth_buckets = {b: {"count": 0, "amount": Decimal("0.00")} for b in ("CURRENT", "1-30d", "31-60d", "61-90d", "90+d")}
    truth_paid = 0
    truth_void = 0
    truth_disputed_count = 0
    truth_disputed_amt = Decimal("0.00")
    truth_broken_count = 0
    truth_broken_amt = Decimal("0.00")
    truth_active_promises = 0
    truth_cust_open: dict[str, Decimal] = {}
    truth_dunning_custs: set[str] = set()
    truth_dunning_invs = 0
    truth_quarantine: list[dict] = []

    inv_seq = 1000

    def next_id() -> str:
        nonlocal inv_seq
        inv_seq += 1
        return f"INV-{inv_seq}"

    def add_active(
        cust_idx: int,
        days_past_due: int,
        amt: Decimal,
        paid: Decimal = Decimal("0.00"),
        *,
        derive_due: bool = False,
        term_days: int = 30,
        status: str = "open",
        promise_offset: int | None = None,
        style: int = 0,
    ):
        inv_id = next_id()
        cust, email = CUSTOMERS[cust_idx]
        due = AS_OF - dt.timedelta(days=days_past_due)
        inv_date = due - dt.timedelta(days=term_days)
        bal = q2(amt - paid)

        prom_str = ""
        broken = False
        active_p = False
        if promise_offset is not None:
            p_date = AS_OF + dt.timedelta(days=promise_offset)
            prom_str = p_date.isoformat()
            if promise_offset < 0:
                broken = True
            else:
                active_p = True

        due_str = "" if derive_due else fmt_date_variant(due, style)
        terms_str = f"Net {term_days}" if term_days > 0 else "Due on receipt"

        rows.append([
            inv_id, cust, email, fmt_date_variant(inv_date, style + 1),
            terms_str, due_str, fmt_money_variant(amt, style),
            fmt_money_variant(paid, style + 1) if paid > 0 else "",
            status, prom_str,
        ])

        nonlocal truth_disputed_count, truth_disputed_amt, truth_broken_count, truth_broken_amt
        nonlocal truth_active_promises, truth_dunning_invs
        if status == "disputed":
            truth_disputed_count += 1
            truth_disputed_amt += bal
            return

        if days_past_due <= 0:
            b = "CURRENT"
        elif days_past_due <= 30:
            b = "1-30d"
        elif days_past_due <= 60:
            b = "31-60d"
        elif days_past_due <= 90:
            b = "61-90d"
        else:
            b = "90+d"

        truth_buckets[b]["count"] += 1
        truth_buckets[b]["amount"] += bal
        truth_cust_open[cust] = truth_cust_open.get(cust, Decimal("0.00")) + bal

        if broken:
            truth_broken_count += 1
            truth_broken_amt += bal
            truth_dunning_custs.add(cust)
            truth_dunning_invs += 1
        elif active_p and days_past_due > 0:
            truth_active_promises += 1
        elif days_past_due > 0:
            truth_dunning_custs.add(cust)
            truth_dunning_invs += 1

    boundary_specs = [
        (0, 0, Decimal("2400.00"), Decimal("0.00"), False, 30),
        (1, 1, Decimal("3150.00"), Decimal("0.00"), False, 30),
        (2, 30, Decimal("4200.00"), Decimal("1000.00"), False, 30),
        (3, 31, Decimal("5600.00"), Decimal("0.00"), True, 30),
        (4, 60, Decimal("6800.00"), Decimal("0.00"), False, 15),
        (5, 61, Decimal("7450.00"), Decimal("2000.00"), False, 30),
        (6, 90, Decimal("8900.00"), Decimal("0.00"), True, 0),
        (7, 91, Decimal("11200.00"), Decimal("0.00"), False, 30),
    ]
    for i, (ci, dpd, amt, paid, drv, td) in enumerate(boundary_specs):
        add_active(ci, dpd, amt, paid, derive_due=drv, term_days=td, style=i)

    # Concentration risk customer (Northwind Packaging LLC, idx 0): large overdue + broken promise
    add_active(0, 98, Decimal("68500.00"), Decimal("8500.00"), promise_offset=-5, style=1)
    add_active(0, 64, Decimal("42000.00"), Decimal("0.00"), style=2)
    add_active(0, 22, Decimal("24500.00"), Decimal("0.00"), style=3)
    add_active(0, -10, Decimal("18000.00"), Decimal("0.00"), style=0)

    # Additional broken promises (3 more -> 4 total)
    add_active(1, 75, Decimal("14800.00"), Decimal("0.00"), promise_offset=-3, style=2)
    add_active(2, 48, Decimal("9650.00"), Decimal("1650.00"), promise_offset=-1, style=0)
    add_active(3, 112, Decimal("22400.00"), Decimal("0.00"), promise_offset=-7, style=1)

    # Active future promises (4 overdue invoices promised for today/future -> held from dunning)
    add_active(4, 35, Decimal("6100.00"), Decimal("0.00"), promise_offset=0, style=0)
    add_active(5, 42, Decimal("5400.00"), Decimal("0.00"), promise_offset=3, style=1)
    add_active(6, 19, Decimal("3800.00"), Decimal("0.00"), promise_offset=5, style=2)
    add_active(7, 68, Decimal("7900.00"), Decimal("0.00"), promise_offset=7, style=3)

    # Disputed invoices (6 -> excluded from dunning & active open aging)
    for k, dpd in enumerate([12, 38, 55, 72, 95, 110]):
        add_active((k + 8) % len(CUSTOMERS), dpd, Decimal(str(2500 + k * 900)) + Decimal("0.50"), status="disputed", style=k)

    # Paid (18) + Open-with-full-payment (2 -> counted as paid) + Void (8) = 28
    for k in range(18):
        inv_id = next_id()
        cust, email = CUSTOMERS[k % len(CUSTOMERS)]
        amt = q2(Decimal(str(rng.randint(800, 9500))) + Decimal("0.00"))
        due = AS_OF - dt.timedelta(days=rng.randint(5, 80))
        rows.append([inv_id, cust, email, (due - dt.timedelta(days=30)).isoformat(), "Net 30", due.isoformat(), f"${amt:,.2f}", f"${amt:,.2f}", "paid", ""])
        truth_paid += 1

    for k in range(2):
        inv_id = next_id()
        cust, email = CUSTOMERS[(k + 3) % len(CUSTOMERS)]
        amt = Decimal("1750.00") if k == 0 else Decimal("2300.00")
        due = AS_OF - dt.timedelta(days=15 + k * 10)
        rows.append([inv_id, cust, email, (due - dt.timedelta(days=30)).isoformat(), "Net 30", due.isoformat(), f"${amt:,.2f}", f"${amt:,.2f}", "open", ""])
        truth_paid += 1

    for k in range(8):
        inv_id = next_id()
        cust, email = CUSTOMERS[(k + 5) % len(CUSTOMERS)]
        due = AS_OF - dt.timedelta(days=rng.randint(10, 60))
        rows.append([inv_id, cust, email, (due - dt.timedelta(days=30)).isoformat(), "Net 30", due.isoformat(), "$1,200.00", "", "void", ""])
        truth_void += 1

    # Fill 147 more valid open rows -> 200 valid rows total
    fill_plan = [
        (-45, -1, 65),
        (2, 29, 38),
        (32, 59, 22),
        (62, 89, 14),
        (92, 165, 8),
    ]
    style_idx = 0
    for lo, hi, count in fill_plan:
        for _ in range(count):
            ci = rng.randint(1, len(CUSTOMERS) - 1)
            dpd = rng.randint(lo, hi)
            amt = q2(Decimal(str(rng.randint(450, 5800))) + Decimal(str(rng.choice([0, 25, 50, 75]))) / Decimal("100"))
            paid = q2(amt * Decimal("0.25")) if rng.random() < 0.2 else Decimal("0.00")
            derive = rng.random() < 0.15
            add_active(ci, dpd, amt, paid, derive_due=derive, term_days=rng.choice([15, 30, 45]), style=style_idx)
            style_idx += 1

    first_valid_id = rows[0][0]
    bad_rows = [
        ("duplicate_invoice_id", [first_valid_id, "Alder Creek Logistics", "ap@x.example", "2026-10-01", "Net 30", "2026-10-31", "$1,500.00", "", "open", ""]),
        ("duplicate_invoice_id", [rows[1][0], "Redwood Mechanical Inc", "ap@x.example", "2026-10-05", "Net 30", "2026-11-04", "$2,200.00", "", "open", ""]),
        ("non_usd_currency", [next_id(), "EuroParts GmbH", "ap@eu.example", "2026-10-01", "Net 30", "2026-10-31", "€4,500.00", "", "open", ""]),
        ("non_usd_currency", [next_id(), "Thames Supply Ltd", "ap@uk.example", "2026-10-05", "Net 30", "2026-11-04", "£3,100.00", "", "open", ""]),
        ("non_usd_currency", [next_id(), "Maple Leaf Co", "ap@ca.example", "2026-10-10", "Net 30", "2026-11-09", "CAD 2,800.00", "", "open", ""]),
        ("credit_memo_or_negative", [next_id(), "Summit Millwork Supply", "ap@x.example", "2026-11-01", "Net 30", "2026-12-01", "-$850.00", "", "open", ""]),
        ("credit_memo_or_negative", [next_id(), "Ironwood Fabrication Co", "ap@x.example", "2026-11-05", "Net 30", "2026-12-05", "($1,200.00)", "", "open", ""]),
        ("overpayment_or_unapplied_credit", [next_id(), "Cascade Precision Tools", "ap@x.example", "2026-10-15", "Net 30", "2026-11-14", "$1,000.00", "$1,250.00", "open", ""]),
        ("overpayment_or_unapplied_credit", [next_id(), "Harborline Cold Storage", "ap@x.example", "2026-10-20", "Net 30", "2026-11-19", "$2,500.00", "$2,600.00", "partial", ""]),
        ("invalid_date", [next_id(), "Copperfield Electrical", "ap@x.example", "2026-10-01", "Net 30", "2026-02-30", "$1,900.00", "", "open", ""]),
        ("invalid_date", [next_id(), "Granite Peak Plumbing", "ap@x.example", "2026-10-01", "Net 30", "ASAP", "$2,100.00", "", "open", ""]),
        ("invalid_date", [next_id(), "Oakridge Paper & Box", "ap@x.example", "2026-10-01", "Net 30", "2026-11-01", "$1,400.00", "", "open", "next Friday"]),
        ("missing_due_date", [next_id(), "Bayside Marine Repair", "ap@x.example", "2026-10-01", "TBD", "", "$3,300.00", "", "open", ""]),
        ("missing_due_date", [next_id(), "Keystone Warehouse Ops", "ap@x.example", "", "Net 30", "", "$2,700.00", "", "open", ""]),
        ("due_before_invoice_date", [next_id(), "Vanguard Sign & Print", "ap@x.example", "2026-11-20", "Net 30", "2026-11-01", "$1,600.00", "", "open", ""]),
        ("non_numeric_amount", [next_id(), "Sunbelt Janitorial Pro", "ap@x.example", "2026-10-01", "Net 30", "2026-10-31", "TBD", "", "open", ""]),
        ("unknown_status", [next_id(), "Meadowbrook Landscaping", "ap@x.example", "2026-10-01", "Net 30", "2026-10-31", "$1,800.00", "", "in_review_maybe", ""]),
        ("missing_customer", [next_id(), "", "ap@x.example", "2026-10-01", "Net 30", "2026-10-31", "$1,100.00", "", "open", ""]),
        ("column_count_mismatch", [next_id(), "Bluebell Specialty Foods", "ap@x.example", "2026-10-01", "Net 30", "Nov 15", "2026", "1450.00", "", "open", ""]),
        ("column_count_mismatch", [next_id(), "Silverline Freight Co", "ap@x.example", "2026-10-02", "Net 30", "Dec 01", "2026", "2100.00", "", "open", ""]),
    ]

    csv_path = os.path.join(HERE, "sample_ar.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for r in rows:
            w.writerow(r)
        for idx, (reason, bad) in enumerate(bad_rows):
            line_no = 2 + len(rows) + idx
            w.writerow(bad)
            truth_quarantine.append({"line_number": line_no, "reason": reason})

    total_open = sum((v["amount"] for v in truth_buckets.values()), Decimal("0.00"))
    total_overdue = sum((truth_buckets[b]["amount"] for b in ("1-30d", "31-60d", "61-90d", "90+d")), Decimal("0.00"))
    overdue_count = sum(truth_buckets[b]["count"] for b in ("1-30d", "31-60d", "61-90d", "90+d"))
    conc_custs = sorted([
        c for c, amt in truth_cust_open.items()
        if total_open > 0 and q2((amt / total_open) * Decimal("100")) >= Decimal("20")
    ])

    truth = {
        "as_of": AS_OF.isoformat(),
        "rows_total": len(rows) + len(bad_rows),
        "rows_active_open": sum(v["count"] for v in truth_buckets.values()),
        "rows_disputed": truth_disputed_count,
        "rows_paid": truth_paid,
        "rows_void": truth_void,
        "rows_quarantined": len(bad_rows),
        "buckets": {
            b: {"count": v["count"], "amount": f"{q2(v['amount']):.2f}"}
            for b, v in truth_buckets.items()
        },
        "total_open_ar": f"{q2(total_open):.2f}",
        "total_overdue_ar": f"{q2(total_overdue):.2f}",
        "overdue_count": overdue_count,
        "disputed_total": f"{q2(truth_disputed_amt):.2f}",
        "broken_promises": {"count": truth_broken_count, "amount": f"{q2(truth_broken_amt):.2f}"},
        "active_promises_held": truth_active_promises,
        "concentration_customers": conc_custs,
        "dunning_customer_emails": len(truth_dunning_custs),
        "dunning_invoices": truth_dunning_invs,
        "quarantine": truth_quarantine,
    }
    truth_path = os.path.join(HERE, "sample_truth.json")
    with open(truth_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(truth, fh, indent=2)
        fh.write("\n")

    bench_path = os.path.join(HERE, "bench_5k.csv")
    rng_b = random.Random(20261219 + 5000)
    with open(bench_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for i in range(1, 5001):
            inv_id = f"B-{i:05d}"
            cust, email = CUSTOMERS[i % len(CUSTOMERS)]
            if i % 60 == 0:
                w.writerow([inv_id, cust, email, "2026-10-01", "Net 30", "2026-02-30", "$1,200.00", "", "open", ""])
                continue
            dpd = rng_b.randint(-45, 130)
            due = AS_OF - dt.timedelta(days=dpd)
            inv_d = due - dt.timedelta(days=30)
            amt = q2(Decimal(str(rng_b.randint(200, 9500))) + Decimal("0.50"))
            paid = q2(amt * Decimal("0.30")) if i % 5 == 0 else Decimal("0.00")
            status = "paid" if i % 11 == 0 else ("disputed" if i % 37 == 0 else "open")
            w.writerow([
                inv_id, cust, email, inv_d.isoformat(), "Net 30", due.isoformat(),
                f"${amt:,.2f}", f"${paid:,.2f}" if paid > 0 else "", status, "",
            ])

    print(
        f"Generated sample_ar.csv ({truth['rows_total']} rows: {truth['rows_active_open']} open, "
        f"{truth['rows_disputed']} disputed, {truth['rows_paid']} paid, {truth['rows_void']} void, "
        f"{truth['rows_quarantined']} quarantined), sample_truth.json, and bench_5k.csv (5,000 rows)."
    )


if __name__ == "__main__":
    generate_sample()
