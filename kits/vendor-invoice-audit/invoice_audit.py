#!/usr/bin/env python3
"""invoice_audit.py - $0 vendor invoice / expense CSV audit (Python 3 stdlib only).

Cleans a messy vendor/expense export, quarantines unparseable rows (with line
numbers and reasons), and flags:
  1. exact duplicate charges   (same vendor + amount + date)
  2. near-duplicate charges    (same vendor + amount, 1..N days apart)
  3. silent unit-price creep   (unit price up >= threshold vs previous purchase)

Usage:
  python3 invoice_audit.py export.csv --out-dir audit_out
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

VERSION = "1.0.0"

# ---------------------------------------------------------------- parsing

DATE_FORMATS = [
    "%Y-%m-%d",   # 2026-03-04
    "%Y/%m/%d",   # 2026/03/04
    "%m/%d/%Y",   # 03/04/2026 or 3/4/2026
    "%m/%d/%y",   # 3/4/26
    "%b %d, %Y",  # Mar 04, 2026
    "%b %d %Y",   # Mar 04 2026
    "%B %d, %Y",  # March 04, 2026
    "%m-%d-%Y",   # 03-04-2026
]

LEGAL_SUFFIXES = {
    "llc", "inc", "incorporated", "corp", "corporation", "co", "company",
    "ltd", "limited", "lp", "llp", "pllc", "plc",
}

COLUMN_ALIASES = {
    "date": ["date", "invoice_date", "invoice date", "transaction_date", "txn_date",
             "trans_date", "posted_date", "bill_date"],
    "vendor": ["vendor", "vendor_name", "vendor name", "supplier", "payee", "merchant", "name"],
    "invoice_id": ["invoice_id", "invoice", "invoice_no", "invoice_number", "invoice #", "inv", "ref"],
    "item": ["item", "description", "item_description", "product", "sku", "memo", "details"],
    "quantity": ["quantity", "qty", "units", "count"],
    "unit_price": ["unit_price", "unit price", "unitprice", "price", "rate", "unit_cost"],
    "amount": ["amount", "total", "line_total", "invoice_amount", "charge", "amount_usd"],
    "category": ["category", "account", "expense_category", "type"],
}


class RowError(Exception):
    pass


def parse_date(raw):
    s = " ".join(raw.strip().split())
    if not s:
        raise RowError("missing date")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise RowError(f"invalid date {raw.strip()!r}")


_NUM_RE = re.compile(r"^\d+(\.\d+)?$")


def parse_money(raw, field="amount"):
    """Parse '$1,234.50', '($250.00)', '-$12', '12.00-' into Decimal. Returns None if blank."""
    s = raw.strip()
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = s.replace("$", "").replace(",", "").replace(" ", "")
    s = re.sub(r"(?i)usd", "", s)
    if s.endswith("-"):
        neg = not neg
        s = s[:-1]
    if s.startswith("-"):
        neg = not neg
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if not _NUM_RE.match(s):
        raise RowError(f"non-numeric {field} {raw.strip()!r}")
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise RowError(f"non-numeric {field} {raw.strip()!r}")
    return -v if neg else v


def normalize_vendor(raw):
    s = raw.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    tokens = s.split()
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def normalize_item(raw):
    s = raw.lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def money(v):
    return f"${v:,.2f}" if v >= 0 else f"(${-v:,.2f})"


def q2(v):
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- loading

def map_columns(header):
    norm = [h.strip().lower().lstrip("\ufeff") for h in header]
    mapping = {}
    for field, aliases in COLUMN_ALIASES.items():
        for a in aliases:
            if a in norm:
                mapping[field] = norm.index(a)
                break
    missing = [f for f in ("date", "vendor", "amount") if f not in mapping]
    if missing:
        raise SystemExit(f"error: input is missing required column(s): {', '.join(missing)}. "
                         f"Found columns: {', '.join(header)}")
    return mapping


def load(path):
    cleaned, quarantined = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            raise SystemExit("error: input file is empty")
        cols = map_columns(header)
        width = len(header)

        def get(row, field):
            i = cols.get(field)
            if i is None or i >= len(row):
                return ""
            return row[i]

        for row in reader:
            line = reader.line_num
            if not row or all(not c.strip() for c in row):
                continue  # blank line: nothing to audit
            raw = {h.strip(): (row[i] if i < len(row) else "") for i, h in enumerate(header)}
            raw_line = line
            try:
                if len(row) > width and any(c.strip() for c in row[width:]):
                    hint = ""
                    if re.match(r"^[A-Za-z]{3,9}\s+\d{1,2}$", row[0].strip()) and re.match(r"^\s*\d{4}\s*$", row[1]):
                        hint = " - looks like an unquoted 'Mon DD, YYYY' date; quote it in the CSV"
                    raise RowError(f"too many columns ({len(row)} vs {width} in header){hint}")
                vendor_raw = get(row, "vendor").strip()
                if not vendor_raw:
                    raise RowError("missing vendor")
                vendor = normalize_vendor(vendor_raw)
                if not vendor:
                    raise RowError(f"vendor {vendor_raw!r} has no usable name")
                d = parse_date(get(row, "date"))
                amount = parse_money(get(row, "amount"), "amount")
                qty = parse_money(get(row, "quantity"), "quantity")
                unit = parse_money(get(row, "unit_price"), "unit_price")
                if amount is None:
                    if qty is not None and unit is not None:
                        amount = q2(qty * unit)
                    else:
                        raise RowError("missing amount (and no quantity x unit_price to compute it)")
                item_raw = get(row, "item").strip()
                cleaned.append({
                    "line": raw_line,
                    "date": d,
                    "vendor_raw": vendor_raw,
                    "vendor": vendor,
                    "invoice_id": get(row, "invoice_id").strip(),
                    "item_raw": item_raw,
                    "item": normalize_item(item_raw),
                    "category": get(row, "category").strip(),
                    "quantity": qty,
                    "unit_price": unit,
                    "amount": amount,
                })
            except RowError as e:
                quarantined.append({"line": raw_line, "reason": str(e), "raw": raw})
    return header, cleaned, quarantined


# ---------------------------------------------------------------- detection

def find_exact_duplicates(rows):
    groups = {}
    for r in rows:
        if r["amount"] <= 0:
            continue  # credits / zero are not charges
        groups.setdefault((r["vendor"], r["amount"], r["date"]), []).append(r)
    out = []
    for (vendor, amount, d), members in groups.items():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda r: r["line"])
        extra = members[1:]
        out.append({
            "vendor": vendor,
            "amount": str(amount),
            "date": d.isoformat(),
            "lines": [m["line"] for m in members],
            "invoice_ids": [m["invoice_id"] for m in members],
            "duplicate_count": len(extra),
            "duplicate_total": str(amount * len(extra)),
        })
    out.sort(key=lambda g: (g["date"], g["vendor"]))
    return out


def find_near_duplicates(rows, window_days):
    groups = {}
    for r in rows:
        if r["amount"] <= 0:
            continue
        groups.setdefault((r["vendor"], r["amount"]), []).append(r)
    out = []
    for (vendor, amount), members in groups.items():
        by_date = {}
        for m in members:
            by_date.setdefault(m["date"], []).append(m)
        dates = sorted(by_date)
        for i in range(1, len(dates)):
            gap = (dates[i] - dates[i - 1]).days
            if 1 <= gap <= window_days:
                prev = sorted(by_date[dates[i - 1]], key=lambda r: r["line"])
                cur = sorted(by_date[dates[i]], key=lambda r: r["line"])
                out.append({
                    "vendor": vendor,
                    "amount": str(amount),
                    "first_date": dates[i - 1].isoformat(),
                    "second_date": dates[i].isoformat(),
                    "days_apart": gap,
                    "first_lines": [m["line"] for m in prev],
                    "second_lines": [m["line"] for m in cur],
                    "suspected_total": str(amount),
                })
    out.sort(key=lambda g: (g["second_date"], g["vendor"]))
    return out


def find_price_creep(rows, threshold_pct):
    series = {}
    for r in rows:
        if not r["item"] or r["unit_price"] is None or r["unit_price"] <= 0:
            continue
        if r["amount"] <= 0:
            continue  # credit memos don't set prices
        series.setdefault((r["vendor"], r["item"]), []).append(r)
    events = []
    for (vendor, item), members in series.items():
        members = sorted(members, key=lambda r: (r["date"], r["line"]))
        prev = None
        for idx, r in enumerate(members):
            price = r["unit_price"]
            if prev is not None and price > prev:
                pct = (price - prev) / prev * Decimal(100)
                if pct >= threshold_pct:
                    # affected = this purchase and later ones until the price changes again
                    affected = []
                    for later in members[idx:]:
                        if later["unit_price"] != price:
                            break
                        affected.append(later)
                    qty_known = [a for a in affected if a["quantity"] is not None]
                    extra = sum(((price - prev) * a["quantity"] for a in qty_known), Decimal(0))
                    events.append({
                        "vendor": vendor,
                        "item": item,
                        "date": r["date"].isoformat(),
                        "line": r["line"],
                        "prior_price": str(prev),
                        "new_price": str(price),
                        "pct_increase": str(pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                        "affected_purchases": len(affected),
                        "affected_quantity": str(sum((a["quantity"] for a in qty_known), Decimal(0))),
                        "purchases_missing_quantity": len(affected) - len(qty_known),
                        "extra_cost": str(q2(extra)),
                        "affected_lines": [a["line"] for a in affected],
                    })
            prev = price
    events.sort(key=lambda e: (e["date"], e["vendor"], e["item"]))
    return events


# ---------------------------------------------------------------- output

def write_outputs(out_dir, header, cleaned, quarantined):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "cleaned.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["source_line", "date", "vendor_normalized", "vendor_raw", "invoice_id", "item",
                    "category", "quantity", "unit_price", "amount"])
        for r in cleaned:
            w.writerow([r["line"], r["date"].isoformat(), r["vendor"], r["vendor_raw"], r["invoice_id"],
                        r["item"], r["category"], "" if r["quantity"] is None else str(r["quantity"]),
                        "" if r["unit_price"] is None else str(r["unit_price"]), str(r["amount"])])
    with open(os.path.join(out_dir, "quarantine.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        cols = [h.strip() for h in header]
        w.writerow(["source_line", "reason"] + cols)
        for q in quarantined:
            w.writerow([q["line"], q["reason"]] + [q["raw"].get(c, "") for c in cols])


class C:
    def __init__(self, on):
        self.on = on

    def __call__(self, code, text):
        return f"\033[{code}m{text}\033[0m" if self.on else text


def unit_money(v):
    """Unit prices can carry more than 2 decimals (e.g. $0.9072); show up to 4."""
    v = Decimal(v)
    s = f"{abs(v):,.4f}".rstrip("0")
    if len(s.split(".")[1]) < 2:
        s = f"{abs(v):,.2f}"
    return ("$" + s) if v >= 0 else "($" + s + ")"


def print_report(args, rows_read, cleaned, quarantined, exact, near, creep, runtime_ms, color):
    c = C(color)
    bold, cyan, green, amber, red, dim = "1", "36", "32", "33", "31", "2"
    ex_n = sum(g["duplicate_count"] for g in exact)
    ex_d = sum((Decimal(g["duplicate_total"]) for g in exact), Decimal(0))
    nr_d = sum((Decimal(g["suspected_total"]) for g in near), Decimal(0))
    cr_d = sum((Decimal(e["extra_cost"]) for e in creep), Decimal(0))

    def row(label, value, code=None):
        lab = f"  {label:<26}"
        return lab + (c(code, value) if code else value)

    print(c(bold + ";" + cyan, "VENDOR INVOICE AUDIT") + c(dim, f"  ($0 - Python stdlib only)  v{VERSION}"))
    print(c(dim, f"  input: {os.path.basename(args.input)}"))
    print()
    print(row("Rows processed", str(rows_read)))
    print(row("Cleaned rows", str(len(cleaned)), green))
    print(row("Quarantined rows", str(len(quarantined)), amber if quarantined else green))
    print()
    print(row("Exact duplicates", f"{ex_n} charges   {money(ex_d)}", red if ex_n else green))
    print(row(f"Near-duplicates (<={args.dup_window_days}d)", f"{len(near)} pairs     {money(nr_d)}",
              amber if near else green))
    print(row(f"Unit-price creep (>={args.price_threshold}%)", f"{len(creep)} items     {money(cr_d)} extra",
              amber if creep else green))
    flagged = ex_d + nr_d + cr_d
    print(row("Total flagged", money(flagged), bold))
    if exact:
        print()
        print(c(bold, "  Top exact duplicates"))
        for g in sorted(exact, key=lambda g: -Decimal(g["duplicate_total"]))[:3]:
            print(f"    {g['vendor'][:28]:<28} {money(Decimal(g['amount'])):>12}  {g['date']}  lines {','.join(map(str, g['lines']))}")
    if creep:
        print()
        print(c(bold, "  Unit-price creep"))
        for e in sorted(creep, key=lambda e: -Decimal(e["extra_cost"]))[:3]:
            print(f"    {e['vendor'][:20]:<20} {e['item'][:20]:<20} {unit_money(e['prior_price'])} -> "
                  f"{unit_money(e['new_price'])}  +{e['pct_increase']}%  extra {money(Decimal(e['extra_cost']))}")
    print()
    print(c(dim, f"  wrote cleaned.csv, quarantine.csv, audit_report.json -> {args.out_dir}/"))
    print(row("Runtime", f"{runtime_ms:.1f} ms", cyan))


def main(argv=None):
    t0 = time.perf_counter()
    p = argparse.ArgumentParser(description="Audit a vendor/expense CSV export for duplicates and price creep ($0, stdlib only).")
    p.add_argument("input", help="vendor/expense CSV export")
    p.add_argument("--out-dir", default="audit_out", help="output directory (default: audit_out)")
    p.add_argument("--dup-window-days", type=int, default=3, help="near-duplicate window in days (default: 3)")
    p.add_argument("--price-threshold", type=Decimal, default=Decimal("5.0"),
                   help="unit-price increase %% to flag (default: 5.0)")
    p.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    p.add_argument("--color", action="store_true", help="force ANSI colors even when output is not a terminal")
    args = p.parse_args(argv)
    if args.dup_window_days < 1:
        p.error("--dup-window-days must be >= 1")

    header, cleaned, quarantined = load(args.input)
    exact = find_exact_duplicates(cleaned)
    near = find_near_duplicates(cleaned, args.dup_window_days)
    creep = find_price_creep(cleaned, args.price_threshold)
    write_outputs(args.out_dir, header, cleaned, quarantined)

    rows_read = len(cleaned) + len(quarantined)
    runtime_ms = (time.perf_counter() - t0) * 1000
    report = {
        "tool": "invoice_audit.py",
        "version": VERSION,
        "input": os.path.basename(args.input),
        "settings": {"dup_window_days": args.dup_window_days, "price_threshold_pct": str(args.price_threshold)},
        "summary": {
            "rows_processed": rows_read,
            "cleaned_rows": len(cleaned),
            "quarantined_rows": len(quarantined),
            "exact_duplicate_charges": sum(g["duplicate_count"] for g in exact),
            "exact_duplicate_total": str(sum((Decimal(g["duplicate_total"]) for g in exact), Decimal(0))),
            "near_duplicate_pairs": len(near),
            "near_duplicate_total": str(sum((Decimal(g["suspected_total"]) for g in near), Decimal(0))),
            "price_creep_items": len(creep),
            "price_creep_extra_cost": str(sum((Decimal(e["extra_cost"]) for e in creep), Decimal(0))),
            "runtime_ms": round(runtime_ms, 3),
        },
        "exact_duplicates": exact,
        "near_duplicates": near,
        "price_creep": creep,
        "quarantine": [{"line": q["line"], "reason": q["reason"]} for q in quarantined],
        "known_limits": [
            "Vendor names are matched after normalization only; typos (Acme vs Acmee) are not matched.",
            "Split billing is not understood: two equal halves (e.g. $600 + $600) are flagged as duplicates of each other, while unequal splits ($700 + $500) slip through, and an original charge is never linked to a split re-billing.",
        ],
    }
    with open(os.path.join(args.out_dir, "audit_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    color = args.color or (sys.stdout.isatty() and not args.no_color and not os.environ.get("NO_COLOR"))
    if args.no_color:
        color = False
    print_report(args, rows_read, cleaned, quarantined, exact, near, creep, runtime_ms, color)
    return 0


if __name__ == "__main__":
    sys.exit(main())
