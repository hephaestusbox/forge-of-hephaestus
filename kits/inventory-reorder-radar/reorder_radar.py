#!/usr/bin/env python3
"""reorder_radar.py - Inventory Reorder Radar & Supplier PO Draft Builder.

$0 local workflow (Python standard library only, zero external APIs or pip installs).
Reads a standard inventory & sales-velocity CSV export (Shopify, WooCommerce, Square,
NetSuite, or a spreadsheet), computes exact Decimal stock positions, days of supply,
reorder points and case-pack/MOQ-adjusted order quantities, sorts SKUs into
STOCKOUT_NOW / ORDER_TODAY / WATCH_14D / OVERSTOCK_DEAD / HEALTHY, flags INBOUND_GAP
risk and supplier concentration risk, keeps discontinued / on_hold SKUs out of PO
drafts, quarantines malformed rows without guessing, and writes:
  - reorder_plan.csv       (urgent + watch + inbound-gap SKUs, sorted by urgency)
  - overstock_watch.csv    (overstock / dead stock, sorted by trapped cash)
  - supplier_po_drafts.md  (one consolidated plain-text PO request email per supplier)
  - quarantine.csv         (every unreadable row with line number and reason)
  - inventory_report.json  (machine-readable summary)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

VERSION = "1.0.0"
ESC = "\x1b"

COLUMNS = (
    "sku", "product_name", "supplier", "supplier_email", "status", "on_hand",
    "allocated", "on_order", "avg_daily_sales", "lead_time_days", "safety_days",
    "moq", "case_pack", "unit_cost", "currency",
)

ACTIVE_STATUSES = {"", "active"}
EXCLUDED_STATUSES = {"discontinued", "on_hold"}

BUCKETS = ("STOCKOUT_NOW", "ORDER_TODAY", "WATCH_14D", "OVERSTOCK_DEAD", "HEALTHY")
URGENCY = {"STOCKOUT_NOW": 0, "ORDER_TODAY": 1, "WATCH_14D": 2}
PO_BUCKETS = ("STOCKOUT_NOW", "ORDER_TODAY")

NON_USD_TOKENS = {
    "EUR", "GBP", "CAD", "AUD", "JPY", "CHF", "MXN", "INR", "NZD", "SEK", "NOK",
    "CNY", "BRL", "ZAR", "KRW", "SGD", "HKD", "DKK", "PLN",
}
NON_USD_SYMBOLS = ("€", "£", "¥", "₹")
USD_OK = {"", "USD", "$", "US$", "USD$"}

INT_RE = re.compile(r"^[+-]?\d+(?:\.0+)?$")
QTY_RE = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$|^[+-]?\.\d+$")
COST_RE = re.compile(
    r"^\s*([+-]?)\s*(?:USD\s*)?\$?\s*([+-]?)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:USD)?\s*$",
    re.IGNORECASE,
)

TWO_DP = Decimal("0.01")
ONE_DP = Decimal("0.1")
BIG = Decimal("999999")


def q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def fmt_money(val: Decimal) -> str:
    v = q2(val)
    if v < 0:
        return f"-${abs(v):,.2f}"
    return f"${v:,.2f}"


def fmt_qty(val: Decimal) -> str:
    if val == val.to_integral_value():
        return str(int(val))
    return format(val.normalize(), "f")


def fmt_dos(val: Decimal | None) -> str:
    if val is None:
        return "n/a"
    return f"{val.quantize(ONE_DP, rounding=ROUND_HALF_UP):,.1f}"


def parse_qty(raw: str, *, blank_zero: bool) -> Decimal | None:
    s = (raw or "").strip()
    if not s:
        return Decimal("0") if blank_zero else None
    if not QTY_RE.match(s):
        return None
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None


def parse_int(raw: str, *, blank_default: int | None) -> int | None:
    s = (raw or "").strip()
    if not s:
        return blank_default
    if not INT_RE.match(s):
        return None
    return int(Decimal(s))


def parse_cost(raw: str) -> tuple[Decimal | None, str | None]:
    s = (raw or "").strip()
    if not s:
        return None, "unit_cost is blank"
    m = COST_RE.match(s)
    if not m:
        return None, f"non-numeric unit_cost '{s}'"
    sign1, sign2, num = m.group(1), m.group(2), m.group(3)
    if (sign1 and sign2) or sign1 == "-" or sign2 == "-":
        return None, f"negative or malformed unit_cost '{s}'"
    try:
        v = Decimal(num.replace(",", ""))
    except InvalidOperation:
        return None, f"non-numeric unit_cost '{s}'"
    if v <= 0:
        return None, f"unit_cost '{s}' must be > 0"
    return v, None


def currency_is_non_usd(currency: str, unit_cost: str) -> bool:
    c = (currency or "").strip().upper()
    if c not in USD_OK:
        return True
    u = unit_cost or ""
    if any(sym in u for sym in NON_USD_SYMBOLS):
        return True
    tokens = re.findall(r"[A-Za-z]+", u.upper())
    return any(t in NON_USD_TOKENS for t in tokens)


def round_up_to_pack(qty: Decimal, pack: int) -> int:
    if qty <= 0:
        return 0
    return math.ceil(qty / Decimal(pack)) * pack


def norm_status(raw: str) -> str:
    return re.sub(r"[\s\-]+", "_", (raw or "").strip().lower())


def resolve_headers(raw_header: list[str]) -> dict[str, int]:
    norm = [h.strip().lstrip("\ufeff").lower().replace(" ", "_").replace("-", "_") for h in raw_header]
    mapping: dict[str, int] = {}
    for col in COLUMNS:
        if col in norm:
            mapping[col] = norm.index(col)
    return mapping


def get_field(row: list[str], col_map: dict[str, int], key: str) -> str:
    idx = col_map.get(key)
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def classify(rec: dict, cover_days: int, overstock_days: Decimal) -> None:
    ads = rec["avg_daily_sales"]
    lt_safe = Decimal(rec["lead_time_days"] + rec["safety_days"])
    rec["available"] = rec["on_hand"] - rec["allocated"]
    rec["net_position"] = rec["available"] + rec["on_order"]
    rec["reorder_point"] = math.ceil(ads * lt_safe)
    rec["target_stock"] = math.ceil(ads * (lt_safe + Decimal(cover_days)))
    rec["days_of_supply"] = (rec["net_position"] / ads) if ads > 0 else None
    rec["available_days"] = (rec["available"] / ads) if ads > 0 else None

    raw_need = Decimal(rec["target_stock"]) - rec["net_position"]
    if raw_need < 0:
        raw_need = Decimal(0)
    rec["raw_need"] = raw_need
    if raw_need > 0:
        moq_adj = round_up_to_pack(Decimal(rec["moq"]), rec["case_pack"])
        rec["order_qty"] = max(round_up_to_pack(raw_need, rec["case_pack"]), moq_adj)
    else:
        rec["order_qty"] = 0
    rec["line_cost"] = q2(Decimal(rec["order_qty"]) * rec["unit_cost"])
    rec["trapped_cash"] = q2(rec["on_hand"] * rec["unit_cost"])

    rec["inbound_gap"] = (
        rec["on_order"] > 0
        and ads > 0
        and rec["net_position"] > rec["reorder_point"]
        and rec["available_days"] < rec["lead_time_days"]
    )

    dos = rec["days_of_supply"]
    if ads > 0 and rec["available"] <= 0:
        bucket = "STOCKOUT_NOW"
    elif ads > 0 and rec["net_position"] <= rec["reorder_point"]:
        bucket = "ORDER_TODAY"
    elif ads > 0 and dos is not None and dos <= lt_safe + 14:
        bucket = "WATCH_14D"
    elif (ads == 0 and rec["on_hand"] > 0) or (dos is not None and dos >= overstock_days):
        bucket = "OVERSTOCK_DEAD"
    else:
        bucket = "HEALTHY"
    rec["bucket"] = bucket
    if bucket == "OVERSTOCK_DEAD":
        rec["overstock_reason"] = "DEAD_STOCK" if ads == 0 else "OVERSTOCK"
    else:
        rec["overstock_reason"] = ""


def process_inventory(
    csv_path: str,
    as_of: dt.date,
    out_dir: str,
    cover_days: int = 30,
    overstock_days: Decimal = Decimal("180"),
    supplier_conc_pct: Decimal = Decimal("35"),
) -> dict:
    t0 = time.perf_counter()

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError("Input CSV is empty.")

        col_map = resolve_headers(header)
        missing_req = [k for k in COLUMNS if k not in col_map]
        if missing_req:
            raise ValueError(f"Missing required CSV columns: {', '.join(missing_req)}")

        expected_cols = len(header)
        seen_skus: set[str] = set()
        rows_total = 0
        records: list[dict] = []
        quarantine_rows: list[dict] = []

        def quarantine(line_no: int, reason: str, detail: str, raw_row: list[str]) -> None:
            quarantine_rows.append({
                "line_number": line_no,
                "reason": reason,
                "detail": detail,
                "raw_row": " | ".join(raw_row),
            })

        for row in reader:
            line_no = reader.line_num
            if not any(cell.strip() for cell in row):
                continue
            rows_total += 1

            if len(row) != expected_cols:
                quarantine(
                    line_no, "column_count_mismatch",
                    f"expected {expected_cols} columns, got {len(row)} "
                    "(check for unquoted comma in product or supplier name)",
                    row,
                )
                continue

            sku = get_field(row, col_map, "sku")
            product = get_field(row, col_map, "product_name")
            supplier = get_field(row, col_map, "supplier")
            email = get_field(row, col_map, "supplier_email")
            status = norm_status(get_field(row, col_map, "status"))
            raw = {k: get_field(row, col_map, k) for k in COLUMNS}

            if not sku:
                quarantine(line_no, "missing_sku", "sku is blank", row)
                continue
            if sku in seen_skus:
                quarantine(line_no, "duplicate_sku", f"duplicate sku '{sku}'", row)
                continue
            seen_skus.add(sku)

            if not supplier:
                quarantine(line_no, "missing_supplier", "supplier is blank", row)
                continue
            if status not in ACTIVE_STATUSES and status not in EXCLUDED_STATUSES:
                quarantine(line_no, "unknown_status", f"unrecognized status '{raw['status']}'", row)
                continue
            if currency_is_non_usd(raw["currency"], raw["unit_cost"]):
                quarantine(
                    line_no, "non_usd_currency",
                    f"non-USD currency (currency='{raw['currency']}', unit_cost='{raw['unit_cost']}'); "
                    "not FX-converted",
                    row,
                )
                continue

            qtys: dict[str, Decimal] = {}
            bad_qty = None
            for k, blank_zero in (("on_hand", False), ("allocated", True), ("on_order", True), ("avg_daily_sales", False)):
                v = parse_qty(raw[k], blank_zero=blank_zero)
                if v is None:
                    bad_qty = f"{k} '{raw[k]}' is blank or non-numeric"
                    break
                qtys[k] = v
            if bad_qty:
                # not in the published reason list; reported under negative_quantity? No: keep explicit.
                quarantine(line_no, "non_numeric_quantity", bad_qty, row)
                continue
            neg = [k for k in ("on_hand", "allocated", "on_order", "avg_daily_sales") if qtys[k] < 0]
            if neg:
                quarantine(line_no, "negative_quantity", "negative " + ", ".join(f"{k}={fmt_qty(qtys[k])}" for k in neg), row)
                continue
            if qtys["allocated"] > qtys["on_hand"]:
                quarantine(
                    line_no, "allocated_exceeds_on_hand",
                    f"allocated {fmt_qty(qtys['allocated'])} exceeds on_hand {fmt_qty(qtys['on_hand'])}",
                    row,
                )
                continue

            lt = parse_int(raw["lead_time_days"], blank_default=None)
            sd = parse_int(raw["safety_days"], blank_default=0)
            if lt is None or sd is None or lt < 0 or sd < 0:
                quarantine(
                    line_no, "invalid_lead_or_safety_days",
                    f"lead_time_days='{raw['lead_time_days']}', safety_days='{raw['safety_days']}' "
                    "(must be non-negative whole days)",
                    row,
                )
                continue

            moq = parse_int(raw["moq"], blank_default=1)
            pack = parse_int(raw["case_pack"], blank_default=1)
            if moq is None or pack is None or moq <= 0 or pack <= 0:
                quarantine(
                    line_no, "invalid_pack_or_moq",
                    f"moq='{raw['moq']}', case_pack='{raw['case_pack']}' (must be positive whole numbers)",
                    row,
                )
                continue

            cost, cost_err = parse_cost(raw["unit_cost"])
            if cost_err or cost is None:
                quarantine(line_no, "non_numeric_or_invalid_cost", cost_err or "invalid unit_cost", row)
                continue

            rec = {
                "line_number": line_no,
                "sku": sku,
                "product_name": product,
                "supplier": supplier,
                "supplier_email": email,
                "status": status or "active",
                "on_hand": qtys["on_hand"],
                "allocated": qtys["allocated"],
                "on_order": qtys["on_order"],
                "avg_daily_sales": qtys["avg_daily_sales"],
                "lead_time_days": lt,
                "safety_days": sd,
                "moq": moq,
                "case_pack": pack,
                "unit_cost": cost,
            }
            classify(rec, cover_days, overstock_days)
            records.append(rec)

    active = [r for r in records if r["status"] == "active"]
    excluded = [r for r in records if r["status"] in EXCLUDED_STATUSES]

    bucket_counts = {b: 0 for b in BUCKETS}
    for r in active:
        bucket_counts[r["bucket"]] += 1

    po_candidates = [r for r in active if r["bucket"] in PO_BUCKETS]
    po_by_supplier: dict[str, list[dict]] = defaultdict(list)
    for r in po_candidates:
        po_by_supplier[r["supplier"]].append(r)

    supplier_spend = {
        s: q2(sum((r["line_cost"] for r in rs), Decimal("0")))
        for s, rs in po_by_supplier.items()
    }
    total_po_spend = q2(sum(supplier_spend.values(), Decimal("0")))

    supplier_summary = []
    concentration_alerts = []
    for s in sorted(po_by_supplier, key=lambda x: (-supplier_spend[x], x)):
        rs = po_by_supplier[s]
        pct = q2(supplier_spend[s] / total_po_spend * 100) if total_po_spend > 0 else Decimal("0.00")
        email = next((r["supplier_email"] for r in rs if r["supplier_email"]), "")
        entry = {
            "supplier": s,
            "supplier_email": email,
            "po_lines": len(rs),
            "po_units": sum(r["order_qty"] for r in rs),
            "po_spend": str(supplier_spend[s]),
            "pct_of_po_spend": str(pct),
            "concentration_risk": pct >= supplier_conc_pct,
            "stockout_now": sum(1 for r in rs if r["bucket"] == "STOCKOUT_NOW"),
        }
        supplier_summary.append(entry)
        if entry["concentration_risk"]:
            concentration_alerts.append({
                "supplier": s, "po_spend": str(supplier_spend[s]), "pct_of_po_spend": str(pct),
            })

    def dos_key(r: dict) -> Decimal:
        return r["days_of_supply"] if r["days_of_supply"] is not None else BIG

    plan = [r for r in active if r["bucket"] in URGENCY or r["inbound_gap"]]

    def plan_key(r: dict):
        if r["bucket"] in URGENCY:
            return (URGENCY[r["bucket"]], dos_key(r), r["sku"])
        # inbound-gap-only SKUs: ranked by how soon on-hand cover runs out
        return (3, r["available_days"] if r["available_days"] is not None else BIG, r["sku"])

    plan.sort(key=plan_key)

    overstock = [r for r in active if r["bucket"] == "OVERSTOCK_DEAD"]
    overstock.sort(key=lambda r: (-r["trapped_cash"], r["sku"]))

    excluded_with_stock = [r for r in excluded if r["on_hand"] > 0]
    excluded_trapped = q2(sum((r["trapped_cash"] for r in excluded_with_stock), Decimal("0")))
    overstock_trapped = q2(sum((r["trapped_cash"] for r in overstock), Decimal("0")))
    inbound_gap = [r for r in active if r["inbound_gap"]]
    inventory_value = q2(sum((r["trapped_cash"] for r in records), Decimal("0")))

    os.makedirs(out_dir, exist_ok=True)

    def out_path(name: str) -> str:
        return os.path.join(out_dir, name)

    def cost_str(v: Decimal) -> str:
        return f"{v:.2f}" if v == q2(v) else str(v)

    with open(out_path("reorder_plan.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "priority", "bucket", "flags", "sku", "product_name", "supplier", "supplier_email",
            "on_hand", "allocated", "available", "on_order", "net_position", "avg_daily_sales",
            "days_of_supply", "available_days", "lead_time_days", "safety_days", "reorder_point",
            "target_stock", "raw_need", "moq", "case_pack", "suggested_order_qty", "unit_cost",
            "line_cost", "in_po_draft",
        ])
        for i, r in enumerate(plan, start=1):
            flags = []
            if r["inbound_gap"]:
                flags.append("INBOUND_GAP")
            if r["bucket"] not in PO_BUCKETS:
                flags.append("NO_PO_YET")
            w.writerow([
                i, r["bucket"], ";".join(flags), r["sku"], r["product_name"], r["supplier"],
                r["supplier_email"], fmt_qty(r["on_hand"]), fmt_qty(r["allocated"]),
                fmt_qty(r["available"]), fmt_qty(r["on_order"]), fmt_qty(r["net_position"]),
                fmt_qty(r["avg_daily_sales"]),
                "" if r["days_of_supply"] is None else f"{r['days_of_supply']:.2f}",
                "" if r["available_days"] is None else f"{r['available_days']:.2f}",
                r["lead_time_days"], r["safety_days"], r["reorder_point"], r["target_stock"],
                f"{r['raw_need']:.2f}", r["moq"], r["case_pack"], r["order_qty"],
                cost_str(r["unit_cost"]), f"{r['line_cost']:.2f}",
                "yes" if r["bucket"] in PO_BUCKETS else "no",
            ])

    with open(out_path("overstock_watch.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "sku", "product_name", "supplier", "reason", "on_hand", "available", "on_order",
            "avg_daily_sales", "days_of_supply", "unit_cost", "trapped_cash",
        ])
        for r in overstock:
            w.writerow([
                r["sku"], r["product_name"], r["supplier"], r["overstock_reason"],
                fmt_qty(r["on_hand"]), fmt_qty(r["available"]), fmt_qty(r["on_order"]),
                fmt_qty(r["avg_daily_sales"]),
                "" if r["days_of_supply"] is None else f"{r['days_of_supply']:.2f}",
                cost_str(r["unit_cost"]), f"{r['trapped_cash']:.2f}",
            ])

    # ---- supplier PO drafts: one consolidated plain-text email per supplier ----
    draft_lines = [
        "# Supplier PO Request Drafts",
        "",
        f"As of {as_of.isoformat()} | inventory export processed locally | "
        f"target stock = lead time + safety + {cover_days} cover days",
        "",
        "DRAFTS ONLY - review quantities, prices, and supplier contacts before sending. "
        "Nothing is sent automatically.",
        "",
    ]
    po_lines_total = 0
    for n, entry in enumerate(supplier_summary, start=1):
        s = entry["supplier"]
        rs = sorted(po_by_supplier[s], key=lambda r: (URGENCY[r["bucket"]], dos_key(r), r["sku"]))
        po_lines_total += len(rs)
        to_addr = entry["supplier_email"] or "[MISSING EMAIL - look up before sending]"
        draft_lines.append(f"## {n}. {s}")
        draft_lines.append("")
        draft_lines.append("    " + f"To: {to_addr}")
        draft_lines.append("    " + f"Subject: Purchase order request - {len(rs)} SKU{'s' if len(rs) != 1 else ''} - {as_of.isoformat()}")
        draft_lines.append("")
        draft_lines.append("    " + f"Hello {s} team,")
        draft_lines.append("")
        draft_lines.append("    " + "Please confirm availability, pricing, and ship date for the following items:")
        draft_lines.append("")
        draft_lines.append("    " + f"{'SKU':<14} {'Product':<30} {'Qty':>7} {'Unit cost':>11} {'Line total':>13}")
        draft_lines.append("    " + "-" * 79)
        for r in rs:
            draft_lines.append(
                "    " + f"{r['sku'][:14]:<14} {r['product_name'][:30]:<30} {r['order_qty']:>7} "
                f"{fmt_money(r['unit_cost']):>11} {fmt_money(r['line_cost']):>13}"
            )
        draft_lines.append("    " + "-" * 79)
        draft_lines.append("    " + f"{'Estimated PO total (USD)':<62} {fmt_money(supplier_spend[s]):>16}")
        draft_lines.append("")
        urgent = [r["sku"] for r in rs if r["bucket"] == "STOCKOUT_NOW"]
        if urgent:
            draft_lines.append("    " + f"Urgent (currently out of available stock): {', '.join(urgent)}")
            draft_lines.append("")
        draft_lines.append("    " + "Quantities are rounded up to your case pack and minimum order quantity.")
        draft_lines.append("    " + "Please reply with confirmation or any changes.")
        draft_lines.append("")
        draft_lines.append("    " + "Thank you,")
        draft_lines.append("    " + "Purchasing")
        draft_lines.append("")
    if not supplier_summary:
        draft_lines.append("No SKUs currently need a purchase order.")
        draft_lines.append("")
    with open(out_path("supplier_po_drafts.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(draft_lines))

    with open(out_path("quarantine.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["line_number", "reason", "detail", "raw_row"])
        for q in quarantine_rows:
            w.writerow([q["line_number"], q["reason"], q["detail"], q["raw_row"]])

    runtime_ms = (time.perf_counter() - t0) * 1000.0

    status_counts = Counter(r["status"] for r in excluded)
    report = {
        "tool": "reorder_radar",
        "version": VERSION,
        "input_file": os.path.basename(csv_path),
        "as_of": as_of.isoformat(),
        "settings": {
            "cover_days": cover_days,
            "overstock_days": str(overstock_days),
            "supplier_conc_pct": str(supplier_conc_pct),
        },
        "rows_total": rows_total,
        "rows_valid": len(records),
        "rows_active": len(active),
        "rows_discontinued": status_counts.get("discontinued", 0),
        "rows_on_hold": status_counts.get("on_hold", 0),
        "rows_excluded": len(excluded),
        "rows_quarantined": len(quarantine_rows),
        "buckets": dict(bucket_counts),
        "inbound_gap": {
            "count": len(inbound_gap),
            "skus": [r["sku"] for r in sorted(inbound_gap, key=lambda r: r["sku"])],
            "by_bucket": dict(sorted(Counter(r["bucket"] for r in inbound_gap).items())),
        },
        "reorder_plan_rows": len(plan),
        "po_drafts": {
            "supplier_emails": len(supplier_summary),
            "po_lines": po_lines_total,
            "po_units": sum(r["order_qty"] for r in po_candidates),
            "total_po_spend": str(total_po_spend),
        },
        "po_spend_by_bucket": {
            b: str(q2(sum((r["line_cost"] for r in po_candidates if r["bucket"] == b), Decimal("0"))))
            for b in PO_BUCKETS
        },
        "suppliers": supplier_summary,
        "supplier_concentration_alerts": concentration_alerts,
        "overstock_dead": {
            "count": len(overstock),
            "dead_stock": sum(1 for r in overstock if r["overstock_reason"] == "DEAD_STOCK"),
            "overstock": sum(1 for r in overstock if r["overstock_reason"] == "OVERSTOCK"),
            "trapped_cash": str(overstock_trapped),
        },
        "excluded_trapped_cash": {
            "skus_with_stock": len(excluded_with_stock),
            "trapped_cash": str(excluded_trapped),
        },
        "inventory_value_valid_rows": str(inventory_value),
        "quarantine_reasons": dict(sorted(Counter(q["reason"] for q in quarantine_rows).items())),
        "quarantine": [{"line_number": q["line_number"], "reason": q["reason"]} for q in quarantine_rows],
        "outputs": [
            "reorder_plan.csv", "overstock_watch.csv", "supplier_po_drafts.md",
            "quarantine.csv", "inventory_report.json",
        ],
        "runtime_ms": round(runtime_ms, 2),
    }
    with open(out_path("inventory_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")
    report["_plan"] = plan
    return report


def render_terminal(report: dict, out_dir: str, use_color: bool) -> str:
    def c(code: str, text: str) -> str:
        return f"{ESC}[{code}m{text}{ESC}[0m" if use_color else text

    b = report["buckets"]
    po = report["po_drafts"]
    st = report["settings"]
    od = report["overstock_dead"]
    ex = report["excluded_trapped_cash"]
    ig = report["inbound_gap"]
    out_name = os.path.basename(os.path.normpath(out_dir))

    lines = [
        c("1;36", f"INVENTORY REORDER RADAR  ($0 - Python stdlib only)  v{VERSION}"),
        f"  input: {report['input_file']}   as-of: {report['as_of']}   "
        f"cover: {st['cover_days']}d   supplier-conc: >={st['supplier_conc_pct']}%",
        "",
        f"  SKUs processed      {report['rows_total']:>4}   active {report['rows_active']}  "
        f"discontinued/on_hold {report['rows_excluded']}  quarantined {report['rows_quarantined']}",
        c("1;31", f"  STOCKOUT NOW        {b['STOCKOUT_NOW']:>4}   PO est {fmt_money(Decimal(report['po_spend_by_bucket']['STOCKOUT_NOW'])):>12}")
        + "   available <= 0",
        c("1;33", f"  ORDER TODAY         {b['ORDER_TODAY']:>4}   PO est {fmt_money(Decimal(report['po_spend_by_bucket']['ORDER_TODAY'])):>12}")
        + "   net position <= reorder point",
        c("33", f"  WATCH 14D           {b['WATCH_14D']:>4}") + "   within 14d of reorder point",
        c("35", f"  INBOUND GAP         {ig['count']:>4}") + "   on-hand may run dry before inbound arrives",
        c("34", f"  OVERSTOCK / DEAD    {od['count']:>4}   trapped {fmt_money(Decimal(od['trapped_cash'])):>11}")
        + f"   dead {od['dead_stock']} / overstock {od['overstock']}",
        c("32", f"  HEALTHY             {b['HEALTHY']:>4}"),
        f"  DISCONT./ON HOLD    {report['rows_excluded']:>4}   trapped {fmt_money(Decimal(ex['trapped_cash'])):>11}"
        + "   excluded from PO drafts",
        "",
        c("1;37", f"  RECOMMENDED PO      {po['po_lines']:>4} lines  {fmt_money(Decimal(po['total_po_spend'])):>12}"
                  f"   {po['supplier_emails']} supplier drafts"),
    ]
    alerts = report["supplier_concentration_alerts"]
    if alerts:
        for a in alerts:
            lines.append(c("1;35", f"  SUPPLIER CONC. RISK      {a['supplier'][:30]}  "
                                   f"{a['pct_of_po_spend']}% of PO spend"))
    else:
        lines.append(f"  SUPPLIER CONC. RISK      none >= {st['supplier_conc_pct']}%")

    lines.extend(["", c("1;36", "  TOP REORDER URGENCY")])
    for r in report["_plan"][:5]:
        label = r["bucket"] if r["bucket"] in URGENCY else "INBOUND_GAP"
        col = {"STOCKOUT_NOW": "1;31", "ORDER_TODAY": "1;33", "WATCH_14D": "33"}.get(label, "35")
        gap = " +GAP" if r["inbound_gap"] and label != "INBOUND_GAP" else ""
        lines.append(
            f"  {r['sku'][:12]:<12} {r['product_name'][:24]:<24} {fmt_dos(r['days_of_supply']):>7}d  "
            f"qty {r['order_qty']:>5}  {c(col, (label + gap))}"
        )

    lines.extend([
        "",
        c("32", f"  PO drafts    {po['supplier_emails']} emails ({po['po_lines']} SKUs) -> {out_name}/supplier_po_drafts.md"),
        "  Files      reorder_plan.csv overstock_watch.csv quarantine.csv inventory_report.json",
        c("2", f"  Runtime      {report['runtime_ms']:.1f} ms"),
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Inventory Reorder Radar & Supplier PO Draft Builder ($0 Python stdlib)."
    )
    p.add_argument("csv_file", help="Path to inventory & sales-velocity CSV export")
    p.add_argument("--as-of", default=None, help="As-of date YYYY-MM-DD (default: today)")
    p.add_argument("--out-dir", default="reorder_out", help="Output directory (default: reorder_out)")
    p.add_argument("--cover-days", default="30", help="Target cover days beyond lead time + safety (default: 30)")
    p.add_argument("--overstock-days", default="180", help="Days of supply at/above which a SKU is overstock (default: 180)")
    p.add_argument("--supplier-conc-pct", default="35", help="Flag suppliers with >= this %% of PO spend (default: 35)")
    color_grp = p.add_mutually_exclusive_group()
    color_grp.add_argument("--color", action="store_true", help="Force ANSI color output")
    color_grp.add_argument("--no-color", action="store_true", help="Disable ANSI color output")
    args = p.parse_args(argv)

    if args.as_of:
        try:
            as_of = dt.date.fromisoformat(args.as_of)
        except ValueError:
            sys.stderr.write(f"Error: invalid --as-of date '{args.as_of}' (expected YYYY-MM-DD)\n")
            return 2
    else:
        as_of = dt.date.today()

    try:
        cover = int(args.cover_days)
        if cover < 0:
            raise ValueError()
    except ValueError:
        sys.stderr.write("Error: --cover-days must be a non-negative integer\n")
        return 2
    try:
        over = Decimal(args.overstock_days)
        if not over.is_finite() or over <= 0:
            raise ValueError()
    except Exception:
        sys.stderr.write("Error: --overstock-days must be a positive number\n")
        return 2
    try:
        conc = Decimal(args.supplier_conc_pct)
        if not conc.is_finite() or conc <= 0 or conc > 100:
            raise ValueError()
    except Exception:
        sys.stderr.write("Error: --supplier-conc-pct must be between 0 and 100\n")
        return 2

    if not os.path.isfile(args.csv_file):
        sys.stderr.write(f"Error: file not found: {args.csv_file}\n")
        return 2

    try:
        report = process_inventory(
            args.csv_file, as_of, args.out_dir,
            cover_days=cover, overstock_days=over, supplier_conc_pct=conc,
        )
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 2

    use_color = args.color or (not args.no_color and sys.stdout.isatty())
    sys.stdout.write(render_terminal(report, args.out_dir, use_color))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
