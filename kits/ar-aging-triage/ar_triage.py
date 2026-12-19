#!/usr/bin/env python3
"""ar_triage.py - Accounts Receivable Aging & Late-Invoice Collections Triage.

$0 local workflow (Python standard library only, zero external APIs or pip installs).
Reads a messy open-invoices CSV export, computes exact Decimal open balances,
sorts actionable invoices into standard AR aging buckets (CURRENT / 1-30d / 31-60d /
61-90d / 90+d), protects disputed and actively promised invoices from accidental
dunning, flags broken promises and customer concentration risk, quarantines malformed
rows without guessing, and writes:
  - aging_summary.csv      (per-customer AR aging table)
  - collections_queue.csv  (prioritized invoice follow-up queue)
  - followup_drafts.md     (one consolidated plain-text email draft per overdue customer)
  - quarantine.csv         (every unreadable row with line number and reason)
  - ar_report.json         (machine-readable summary)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

VERSION = "1.0.0"

BUCKETS = ("CURRENT", "1-30d", "31-60d", "61-90d", "90+d")
OVERDUE_BUCKETS = ("1-30d", "31-60d", "61-90d", "90+d")

ACTIVE_STATUSES = {"", "open", "unpaid", "partial", "partially_paid", "overdue", "sent", "due"}
PAID_STATUSES = {"paid", "closed", "settled", "collected"}
VOID_STATUSES = {"void", "voided", "cancelled", "canceled", "written_off", "writeoff"}
DISPUTED_STATUSES = {"disputed", "dispute", "on_hold", "hold"}

NON_USD_RE = re.compile(
    r"(?:€|£|¥|₹|\b(?:EUR|GBP|CAD|AUD|JPY|CHF|MXN|INR|NZD|SEK|NOK)\b)",
    re.IGNORECASE,
)
MONEY_CLEAN_RE = re.compile(r"^\s*([+-]?)\s*(?:USD\s*)?\$?\s*([+-]?)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:USD)?\s*$", re.IGNORECASE)
PAREN_NEG_RE = re.compile(r"^\s*\(\s*(?:USD\s*)?\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*\)\s*$", re.IGNORECASE)

TERM_NET_RE = re.compile(r"^(?:net|n)[\s\-_]*(\d{1,3})(?:\s*days?)?$", re.IGNORECASE)
TERM_DAYS_RE = re.compile(r"^(\d{1,3})\s*(?:d|day|days)$", re.IGNORECASE)
TERM_RECEIPT_RE = re.compile(r"^(?:due\s+on\s+receipt|upon\s+receipt|cod|immediate|net\s*0|0)$", re.IGNORECASE)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
)

HEADER_ALIASES = {
    "invoice_id": ("invoice_id", "invoice_no", "invoice_number", "inv_id", "inv_no", "number", "id"),
    "customer": ("customer", "customer_name", "client", "client_name", "company", "account"),
    "customer_email": ("customer_email", "email", "contact_email", "billing_email"),
    "invoice_date": ("invoice_date", "issue_date", "issued_date", "date", "created_date"),
    "terms": ("terms", "payment_terms", "net_terms"),
    "due_date": ("due_date", "payment_due", "due"),
    "amount": ("amount", "invoice_amount", "total", "total_amount", "invoice_total"),
    "amount_paid": ("amount_paid", "paid", "paid_amount", "payments", "credits_applied"),
    "status": ("status", "invoice_status", "state"),
    "promise_date": ("promise_date", "promised_date", "promise_to_pay", "ptp_date"),
}

TIER_ORDER = {
    "ESCALATE_BROKEN_PROMISE": 0,
    "ESCALATE": 1,
    "FIRM_FOLLOWUP": 2,
    "GENTLE_REMINDER": 3,
    "WAIT_PROMISED": 4,
    "HOLD_DISPUTED": 5,
    "NOT_DUE": 6,
}

TWO_DP = Decimal("0.01")


def q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def fmt_money(val: Decimal) -> str:
    v = q2(val)
    if v < 0:
        return f"-${abs(v):,.2f}"
    return f"${v:,.2f}"


def parse_date(raw: str) -> tuple[dt.date | None, str | None]:
    s = (raw or "").strip()
    if not s:
        return None, None
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date(), None
        except ValueError:
            continue
    return None, f"invalid date '{s}' (expected YYYY-MM-DD or MM/DD/YYYY)"


def parse_money(raw: str, *, allow_blank_zero: bool = False) -> tuple[Decimal | None, str | None]:
    s = (raw or "").strip()
    if not s:
        if allow_blank_zero:
            return Decimal("0.00"), None
        return None, "missing_amount"
    if NON_USD_RE.search(s):
        return None, f"non_usd_currency ({s})"
    m_paren = PAREN_NEG_RE.match(s)
    if m_paren:
        try:
            return -q2(Decimal(m_paren.group(1).replace(",", ""))), None
        except InvalidOperation:
            return None, f"non_numeric_amount ({s})"
    m = MONEY_CLEAN_RE.match(s)
    if not m:
        return None, f"non_numeric_amount ({s})"
    sign1, sign2, num = m.group(1), m.group(2), m.group(3)
    if sign1 and sign2:
        return None, f"non_numeric_amount ({s})"
    sign = sign1 or sign2
    try:
        return q2(Decimal(f"{sign}{num.replace(',', '')}")), None
    except InvalidOperation:
        return None, f"non_numeric_amount ({s})"


def parse_terms(raw: str) -> int | None:
    s = (raw or "").strip()
    if not s:
        return None
    if TERM_RECEIPT_RE.match(s):
        return 0
    m = TERM_NET_RE.match(s) or TERM_DAYS_RE.match(s)
    if m:
        return int(m.group(1))
    return None


def classify_bucket(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "CURRENT"
    if days_past_due <= 30:
        return "1-30d"
    if days_past_due <= 60:
        return "31-60d"
    if days_past_due <= 90:
        return "61-90d"
    return "90+d"


def resolve_headers(raw_header: list[str]) -> dict[str, int]:
    norm = [h.strip().lower().replace(" ", "_").replace("-", "_") for h in raw_header]
    mapping: dict[str, int] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in norm:
                mapping[canonical] = norm.index(alias)
                break
    return mapping


def get_field(row: list[str], col_map: dict[str, int], key: str) -> str:
    idx = col_map.get(key)
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def process_ar(
    csv_path: str,
    as_of: dt.date,
    out_dir: str,
    concentration_pct: Decimal = Decimal("20"),
) -> dict:
    t0 = time.perf_counter()

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError("Input CSV is empty.")

        col_map = resolve_headers(header)
        missing_req = [k for k in ("invoice_id", "customer", "amount") if k not in col_map]
        if missing_req:
            raise ValueError(f"Missing required CSV columns: {', '.join(missing_req)}")
        if "due_date" not in col_map and not ("invoice_date" in col_map and "terms" in col_map):
            raise ValueError("CSV must contain due_date (or invoice_date + terms).")

        expected_cols = len(header)
        seen_ids: set[str] = set()

        rows_total = 0
        paid_count = 0
        paid_total = Decimal("0.00")
        void_count = 0
        disputed_rows: list[dict] = []
        active_rows: list[dict] = []
        quarantine_rows: list[dict] = []

        def quarantine(line_no: int, reason: str, detail: str, raw_row: list[str]) -> None:
            quarantine_rows.append({
                "line_number": line_no,
                "reason": reason,
                "detail": detail,
                "raw_row": " | ".join(raw_row),
            })

        for line_no, row in enumerate(reader, start=2):
            if not any(cell.strip() for cell in row):
                continue
            rows_total += 1

            if len(row) != expected_cols:
                hint = (
                    f"expected {expected_cols} columns, got {len(row)} "
                    "(check for unquoted comma in date, customer, or amount)"
                )
                quarantine(line_no, "column_count_mismatch", hint, row)
                continue

            inv_id = get_field(row, col_map, "invoice_id")
            customer = get_field(row, col_map, "customer")
            email = get_field(row, col_map, "customer_email")
            raw_inv_date = get_field(row, col_map, "invoice_date")
            raw_terms = get_field(row, col_map, "terms")
            raw_due = get_field(row, col_map, "due_date")
            raw_amount = get_field(row, col_map, "amount")
            raw_paid = get_field(row, col_map, "amount_paid")
            raw_status = get_field(row, col_map, "status").lower().replace(" ", "_")
            raw_promise = get_field(row, col_map, "promise_date")

            if not inv_id:
                quarantine(line_no, "missing_invoice_id", "invoice_id is blank", row)
                continue
            if inv_id in seen_ids:
                quarantine(line_no, "duplicate_invoice_id", f"duplicate invoice_id '{inv_id}'", row)
                continue
            seen_ids.add(inv_id)

            if not customer:
                quarantine(line_no, "missing_customer", "customer is blank", row)
                continue

            # Status classification
            if raw_status in VOID_STATUSES:
                void_count += 1
                continue
            if raw_status in PAID_STATUSES:
                amt_chk, err_chk = parse_money(raw_amount)
                if err_chk is not None or amt_chk is None:
                    quarantine(line_no, err_chk.split(" ")[0], err_chk, row)
                    continue
                paid_count += 1
                paid_total += amt_chk
                continue
            if raw_status not in ACTIVE_STATUSES and raw_status not in DISPUTED_STATUSES:
                quarantine(line_no, "unknown_status", f"unrecognized status '{raw_status}'", row)
                continue

            # Money parsing
            amount, amt_err = parse_money(raw_amount)
            if amt_err is not None or amount is None:
                reason = amt_err.split(" ")[0] if amt_err else "non_numeric_amount"
                quarantine(line_no, reason, amt_err or "invalid amount", row)
                continue
            if amount < 0:
                quarantine(
                    line_no,
                    "credit_memo_or_negative",
                    f"negative invoice amount {fmt_money(amount)} (apply credit memo separately)",
                    row,
                )
                continue
            if amount == 0:
                quarantine(line_no, "zero_amount_invoice", "invoice amount is $0.00", row)
                continue

            amount_paid, paid_err = parse_money(raw_paid, allow_blank_zero=True)
            if paid_err is not None or amount_paid is None:
                reason = paid_err.split(" ")[0] if paid_err else "non_numeric_amount"
                quarantine(line_no, reason, f"amount_paid: {paid_err}", row)
                continue
            if amount_paid < 0:
                quarantine(line_no, "negative_payment", f"negative amount_paid {fmt_money(amount_paid)}", row)
                continue
            if amount_paid > amount:
                quarantine(
                    line_no,
                    "overpayment_or_unapplied_credit",
                    f"amount_paid {fmt_money(amount_paid)} exceeds invoice amount {fmt_money(amount)}",
                    row,
                )
                continue

            balance = q2(amount - amount_paid)
            if balance == 0:
                paid_count += 1
                paid_total += amount
                continue

            # Date parsing
            inv_date, inv_d_err = parse_date(raw_inv_date)
            if inv_d_err:
                quarantine(line_no, "invalid_date", f"invoice_date: {inv_d_err}", row)
                continue

            due_date, due_d_err = parse_date(raw_due)
            if due_d_err:
                quarantine(line_no, "invalid_date", f"due_date: {due_d_err}", row)
                continue

            derived_due = False
            if due_date is None:
                term_days = parse_terms(raw_terms)
                if inv_date is not None and term_days is not None:
                    due_date = inv_date + dt.timedelta(days=term_days)
                    derived_due = True
                else:
                    quarantine(
                        line_no,
                        "missing_due_date",
                        "due_date blank and cannot derive from invoice_date + terms",
                        row,
                    )
                    continue

            if inv_date is not None and due_date < inv_date:
                quarantine(
                    line_no,
                    "due_before_invoice_date",
                    f"due_date {due_date.isoformat()} precedes invoice_date {inv_date.isoformat()}",
                    row,
                )
                continue

            promise_date, prom_err = parse_date(raw_promise)
            if prom_err:
                quarantine(line_no, "invalid_date", f"promise_date: {prom_err}", row)
                continue

            days_past_due = (as_of - due_date).days
            bucket = classify_bucket(days_past_due)
            is_disputed = raw_status in DISPUTED_STATUSES

            broken_promise = False
            active_promise = False
            if promise_date is not None:
                if promise_date < as_of:
                    broken_promise = True
                else:
                    active_promise = True

            if is_disputed:
                tier = "HOLD_DISPUTED"
            elif broken_promise:
                tier = "ESCALATE_BROKEN_PROMISE"
            elif active_promise and days_past_due > 0:
                tier = "WAIT_PROMISED"
            elif bucket == "90+d":
                tier = "ESCALATE"
            elif bucket in ("61-90d", "31-60d"):
                tier = "FIRM_FOLLOWUP"
            elif bucket == "1-30d":
                tier = "GENTLE_REMINDER"
            else:
                tier = "NOT_DUE"

            rec = {
                "line_number": line_no,
                "invoice_id": inv_id,
                "customer": customer,
                "customer_email": email,
                "invoice_date": inv_date.isoformat() if inv_date else "",
                "due_date": due_date.isoformat(),
                "derived_due": derived_due,
                "amount": amount,
                "amount_paid": amount_paid,
                "balance_due": balance,
                "days_past_due": days_past_due,
                "bucket": bucket,
                "status": "disputed" if is_disputed else ("partial" if amount_paid > 0 else "open"),
                "promise_date": promise_date.isoformat() if promise_date else "",
                "broken_promise": broken_promise,
                "active_promise": active_promise,
                "action_tier": tier,
            }
            if is_disputed:
                disputed_rows.append(rec)
            else:
                active_rows.append(rec)

    bucket_counts = {b: 0 for b in BUCKETS}
    bucket_totals = {b: Decimal("0.00") for b in BUCKETS}
    for r in active_rows:
        bucket_counts[r["bucket"]] += 1
        bucket_totals[r["bucket"]] += r["balance_due"]

    total_open_ar = sum(bucket_totals.values(), Decimal("0.00"))
    total_overdue_ar = sum((bucket_totals[b] for b in OVERDUE_BUCKETS), Decimal("0.00"))
    overdue_count = sum(bucket_counts[b] for b in OVERDUE_BUCKETS)
    disputed_total = sum((r["balance_due"] for r in disputed_rows), Decimal("0.00"))
    broken_promises = [r for r in active_rows if r["broken_promise"]]
    broken_promise_total = sum((r["balance_due"] for r in broken_promises), Decimal("0.00"))
    active_promises = [r for r in active_rows if r["active_promise"] and r["days_past_due"] > 0]

    cust_map: dict[str, dict] = {}
    for r in active_rows:
        c = r["customer"]
        if c not in cust_map:
            cust_map[c] = {
                "customer": c,
                "customer_email": r["customer_email"],
                "CURRENT": Decimal("0.00"),
                "1-30d": Decimal("0.00"),
                "31-60d": Decimal("0.00"),
                "61-90d": Decimal("0.00"),
                "90+d": Decimal("0.00"),
                "total_due": Decimal("0.00"),
                "overdue_due": Decimal("0.00"),
                "invoice_count": 0,
                "overdue_count": 0,
                "oldest_past_due": 0,
                "has_broken_promise": False,
                "dunning_invoices": [],
            }
        entry = cust_map[c]
        if not entry["customer_email"] and r["customer_email"]:
            entry["customer_email"] = r["customer_email"]
        entry[r["bucket"]] += r["balance_due"]
        entry["total_due"] += r["balance_due"]
        entry["invoice_count"] += 1
        if r["days_past_due"] > 0:
            entry["overdue_due"] += r["balance_due"]
            entry["overdue_count"] += 1
            if r["days_past_due"] > entry["oldest_past_due"]:
                entry["oldest_past_due"] = r["days_past_due"]
        if r["broken_promise"]:
            entry["has_broken_promise"] = True
        if r["action_tier"] in ("ESCALATE_BROKEN_PROMISE", "ESCALATE", "FIRM_FOLLOWUP", "GENTLE_REMINDER"):
            entry["dunning_invoices"].append(r)

    customer_summaries = []
    concentration_alerts = []
    for entry in cust_map.values():
        pct = q2((entry["total_due"] / total_open_ar) * Decimal("100")) if total_open_ar > 0 else Decimal("0.00")
        entry["pct_of_ar"] = pct
        flags = []
        if entry["has_broken_promise"]:
            flags.append("BROKEN_PROMISE")
        if pct >= concentration_pct:
            flags.append(f"CONCENTRATION>={concentration_pct}%")
            concentration_alerts.append({
                "customer": entry["customer"],
                "total_due": str(q2(entry["total_due"])),
                "pct_of_ar": str(pct),
            })
        if entry["90+d"] > 0:
            flags.append("90+d_PAST_DUE")
        entry["risk_flags"] = ";".join(flags)
        customer_summaries.append(entry)

    customer_summaries.sort(key=lambda e: (-e["overdue_due"], -e["total_due"], e["customer"]))
    concentration_alerts.sort(key=lambda e: (-Decimal(e["total_due"]), e["customer"]))

    queue_rows = [r for r in active_rows if r["action_tier"] != "NOT_DUE"] + disputed_rows
    queue_rows.sort(
        key=lambda r: (
            TIER_ORDER[r["action_tier"]],
            -r["days_past_due"],
            -r["balance_due"],
            r["invoice_id"],
        )
    )

    os.makedirs(out_dir, exist_ok=True)

    aging_path = os.path.join(out_dir, "aging_summary.csv")
    with open(aging_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "customer", "customer_email", "current", "days_1_30", "days_31_60",
            "days_61_90", "days_90_plus", "total_due", "overdue_due", "pct_of_ar",
            "open_invoices", "overdue_invoices", "oldest_past_due_days", "risk_flags",
        ])
        for e in customer_summaries:
            w.writerow([
                e["customer"],
                e["customer_email"],
                f"{q2(e['CURRENT']):.2f}",
                f"{q2(e['1-30d']):.2f}",
                f"{q2(e['31-60d']):.2f}",
                f"{q2(e['61-90d']):.2f}",
                f"{q2(e['90+d']):.2f}",
                f"{q2(e['total_due']):.2f}",
                f"{q2(e['overdue_due']):.2f}",
                f"{e['pct_of_ar']:.2f}",
                e["invoice_count"],
                e["overdue_count"],
                e["oldest_past_due"],
                e["risk_flags"],
            ])

    queue_path = os.path.join(out_dir, "collections_queue.csv")
    with open(queue_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "action_tier", "invoice_id", "customer", "customer_email", "due_date",
            "days_past_due", "bucket", "amount", "amount_paid", "balance_due",
            "status", "promise_date", "broken_promise",
        ])
        for r in queue_rows:
            w.writerow([
                r["action_tier"],
                r["invoice_id"],
                r["customer"],
                r["customer_email"],
                r["due_date"],
                r["days_past_due"],
                r["bucket"],
                f"{q2(r['amount']):.2f}",
                f"{q2(r['amount_paid']):.2f}",
                f"{q2(r['balance_due']):.2f}",
                r["status"],
                r["promise_date"],
                "yes" if r["broken_promise"] else "no",
            ])

    drafts_path = os.path.join(out_dir, "followup_drafts.md")
    dunning_customers = [e for e in customer_summaries if e["dunning_invoices"]]
    draft_count = len(dunning_customers)
    dunning_invoice_count = sum(len(e["dunning_invoices"]) for e in dunning_customers)
    with open(drafts_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"# Consolidated Collections Follow-Up Drafts (As of {as_of.isoformat()})\n\n")
        fh.write(
            f"Generated {draft_count} consolidated customer emails covering "
            f"{dunning_invoice_count} actionable overdue invoices.\n"
            "Disputed invoices and active promise-to-pay invoices are automatically excluded.\n\n"
        )
        for idx, e in enumerate(dunning_customers, start=1):
            invs = sorted(e["dunning_invoices"], key=lambda r: (-r["days_past_due"], r["invoice_id"]))
            worst_tier = min((r["action_tier"] for r in invs), key=lambda t: TIER_ORDER[t])
            total_dunning = sum((r["balance_due"] for r in invs), Decimal("0.00"))
            to_addr = e["customer_email"] or "[MISSING EMAIL - look up before sending]"

            if worst_tier == "ESCALATE_BROKEN_PROMISE":
                subj = f"Action needed: missed payment commitment ({fmt_money(total_dunning)} past due)"
                opening = (
                    f"Hi {e['customer']} team,\n\n"
                    f"We did not receive the payment previously scheduled for the overdue balance below "
                    f"({fmt_money(total_dunning)} across {len(invs)} invoice(s)). "
                    "Please confirm the wire/ACH confirmation number today or share a firm payment date."
                )
            elif worst_tier == "ESCALATE":
                subj = f"Final notice: {fmt_money(total_dunning)} past due (90+ days)"
                opening = (
                    f"Hi {e['customer']} team,\n\n"
                    f"Your account has {fmt_money(total_dunning)} past due, including balances over 90 days old. "
                    "Please remit payment within 5 business days or contact us immediately to avoid a service hold."
                )
            elif worst_tier == "FIRM_FOLLOWUP":
                subj = f"Past due reminder: {fmt_money(total_dunning)} open balance"
                opening = (
                    f"Hi {e['customer']} team,\n\n"
                    f"Following up on {fmt_money(total_dunning)} in past-due invoices listed below. "
                    "Could you confirm when payment is scheduled to clear?"
                )
            else:
                subj = f"Quick reminder: invoice balance {fmt_money(total_dunning)}"
                opening = (
                    f"Hi {e['customer']} team,\n\n"
                    f"Just a quick reminder that the following invoice balance ({fmt_money(total_dunning)}) "
                    "recently passed its due date. Please let us know if you need another copy of the invoice."
                )

            fh.write(f"## {idx}. {e['customer']} — {worst_tier}\n")
            fh.write(f"- **To:** {to_addr}\n")
            fh.write(f"- **Subject:** {subj}\n")
            fh.write(f"- **Invoices included:** {len(invs)} | **Total due:** {fmt_money(total_dunning)}\n\n")
            fh.write("```text\n")
            fh.write(opening + "\n\n")
            for r in invs:
                note = f" [missed promise {r['promise_date']}]" if r["broken_promise"] else ""
                fh.write(
                    f"  - {r['invoice_id']}: due {r['due_date']} "
                    f"({r['days_past_due']}d overdue) — {fmt_money(r['balance_due'])}{note}\n"
                )
            fh.write("\nThank you,\nAccounts Receivable\n```\n\n")

    quar_path = os.path.join(out_dir, "quarantine.csv")
    with open(quar_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["line_number", "reason", "detail", "raw_row"])
        for q in quarantine_rows:
            w.writerow([q["line_number"], q["reason"], q["detail"], q["raw_row"]])

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    quarantine_by_reason: dict[str, int] = defaultdict(int)
    for q in quarantine_rows:
        quarantine_by_reason[q["reason"]] += 1

    report = {
        "version": VERSION,
        "input_file": os.path.basename(csv_path),
        "as_of": as_of.isoformat(),
        "concentration_threshold_pct": str(concentration_pct),
        "rows_total": rows_total,
        "rows_active_open": len(active_rows),
        "rows_disputed": len(disputed_rows),
        "rows_paid": paid_count,
        "rows_void": void_count,
        "rows_quarantined": len(quarantine_rows),
        "buckets": {
            b: {"count": bucket_counts[b], "amount": f"{q2(bucket_totals[b]):.2f}"}
            for b in BUCKETS
        },
        "total_open_ar": f"{q2(total_open_ar):.2f}",
        "total_overdue_ar": f"{q2(total_overdue_ar):.2f}",
        "overdue_count": overdue_count,
        "disputed_total": f"{q2(disputed_total):.2f}",
        "broken_promises": {
            "count": len(broken_promises),
            "amount": f"{q2(broken_promise_total):.2f}",
        },
        "active_promises_held": len(active_promises),
        "concentration_alerts": concentration_alerts,
        "consolidated_drafts": {
            "customer_emails": draft_count,
            "invoices_covered": dunning_invoice_count,
        },
        "quarantine_reasons": dict(sorted(quarantine_by_reason.items())),
        "top_debtors": [
            {
                "customer": e["customer"],
                "overdue_due": f"{q2(e['overdue_due']):.2f}",
                "total_due": f"{q2(e['total_due']):.2f}",
                "overdue_count": e["overdue_count"],
                "oldest_past_due": e["oldest_past_due"],
                "pct_of_ar": f"{e['pct_of_ar']:.2f}",
                "has_broken_promise": e["has_broken_promise"],
            }
            for e in customer_summaries[:5]
            if e["overdue_due"] > 0
        ],
        "runtime_ms": round(elapsed_ms, 2),
    }

    report_path = os.path.join(out_dir, "ar_report.json")
    with open(report_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")

    return report


def render_terminal(report: dict, out_dir: str, use_color: bool) -> str:
    def c(code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if use_color else text

    b = report["buckets"]
    lines = [
        c("1;36", f"AR AGING & COLLECTIONS TRIAGE  ($0 - Python stdlib only)  v{report['version']}"),
        c("2", f"  input: {report['input_file']}   as-of: {report['as_of']}   conc-alert: >={report['concentration_threshold_pct']}%"),
        "",
        (
            f"  Rows processed     {report['rows_total']:>5}   "
            f"open {report['rows_active_open']}  disputed {report['rows_disputed']}  "
            f"paid/void {report['rows_paid'] + report['rows_void']}  "
            + c("33", f"quarantined {report['rows_quarantined']}")
        ),
        f"  CURRENT  (not due) {b['CURRENT']['count']:>5}  {fmt_money(Decimal(b['CURRENT']['amount'])):>13}",
        f"  1-30d    overdue   {b['1-30d']['count']:>5}  {fmt_money(Decimal(b['1-30d']['amount'])):>13}  gentle reminder",
        c("33", f"  31-60d   overdue   {b['31-60d']['count']:>5}  {fmt_money(Decimal(b['31-60d']['amount'])):>13}  firm follow-up"),
        c("33", f"  61-90d   overdue   {b['61-90d']['count']:>5}  {fmt_money(Decimal(b['61-90d']['amount'])):>13}  firm follow-up"),
        c("1;31", f"  90+d     overdue   {b['90+d']['count']:>5}  {fmt_money(Decimal(b['90+d']['amount'])):>13}  escalate / hold service"),
        c("1;37", f"  TOTAL OPEN AR      {report['rows_active_open']:>5}  {fmt_money(Decimal(report['total_open_ar'])):>13}  "
                  f"overdue: {fmt_money(Decimal(report['total_overdue_ar']))} ({report['overdue_count']})"),
        (
            f"  DISPUTED (held)    {report['rows_disputed']:>5}  {fmt_money(Decimal(report['disputed_total'])):>13}  "
            "excluded from dunning drafts"
        ),
        c(
            "31" if report["broken_promises"]["count"] else "32",
            f"  BROKEN PROMISES    {report['broken_promises']['count']:>5}  "
            f"{fmt_money(Decimal(report['broken_promises']['amount'])):>13}  "
            f"active promises held: {report['active_promises_held']}",
        ),
        "",
        c("1;36", "  TOP OVERDUE ACCOUNTS (consolidated follow-up priority)"),
    ]

    for d in report["top_debtors"][:5]:
        flag = c("1;31", "BROKEN-PTP") if d["has_broken_promise"] else (
            c("31", "90+d") if d["oldest_past_due"] >= 91 else c("33", f"{d['oldest_past_due']}d")
        )
        cust_name = d["customer"][:26].ljust(26)
        lines.append(
            f"  {cust_name} {d['overdue_count']:>2} inv  "
            f"{fmt_money(Decimal(d['overdue_due'])):>12}  "
            f"{d['pct_of_ar']:>5}% AR  {flag}"
        )

    cd = report["consolidated_drafts"]
    lines.extend([
        "",
        c("32", f"  Follow-up drafts   {cd['customer_emails']} emails ({cd['invoices_covered']} invoices) -> {os.path.basename(os.path.normpath(out_dir))}/followup_drafts.md"),
        f"  Outputs            aging_summary.csv  collections_queue.csv  quarantine.csv",
        c("2", f"  Runtime            {report['runtime_ms']:.1f} ms"),
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Accounts Receivable Aging & Late-Invoice Collections Triage ($0 Python stdlib)."
    )
    p.add_argument("csv_file", help="Path to open-invoices CSV export")
    p.add_argument("--as-of", default=None, help="As-of date YYYY-MM-DD (default: today)")
    p.add_argument("--out-dir", default="ar_out", help="Output directory (default: ar_out)")
    p.add_argument(
        "--concentration-pct",
        default="20",
        help="Flag customers holding >= this %% of total open AR (default: 20)",
    )
    color_grp = p.add_mutually_exclusive_group()
    color_grp.add_argument("--color", action="store_true", help="Force ANSI color output")
    color_grp.add_argument("--no-color", action="store_true", help="Disable ANSI color output")
    args = p.parse_args(argv)

    if args.as_of:
        as_of, err = parse_date(args.as_of)
        if err or as_of is None:
            sys.stderr.write(f"Error: invalid --as-of date '{args.as_of}'\n")
            return 2
    else:
        as_of = dt.date.today()

    try:
        conc = Decimal(args.concentration_pct)
        if conc <= 0 or conc > 100:
            raise ValueError()
    except Exception:
        sys.stderr.write("Error: --concentration-pct must be between 0 and 100\n")
        return 2

    if not os.path.isfile(args.csv_file):
        sys.stderr.write(f"Error: file not found: {args.csv_file}\n")
        return 2

    try:
        report = process_ar(args.csv_file, as_of, args.out_dir, concentration_pct=conc)
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 2

    use_color = args.color or (not args.no_color and sys.stdout.isatty())
    sys.stdout.write(render_terminal(report, args.out_dir, use_color))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
