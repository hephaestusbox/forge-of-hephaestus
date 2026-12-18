#!/usr/bin/env python3
"""generate_sample.py - deterministic SYNTHETIC test data for invoice_audit.py.

Everything produced here is synthetic test data (made-up vendors, made-up amounts).
It is not real business data.

Writes:
  sample_vendor_export.csv  ~1,200 messy rows with planted issues
  bench_10k.csv             10,000-row throughput benchmark (synthetic)
  sample_truth.json         what was planted (ground truth for stress_test.py)
"""
import csv
import json
import random
from datetime import date, timedelta
from decimal import Decimal

SEED = 20261217
HEADER = ["date", "vendor", "invoice_id", "category", "item", "quantity", "unit_price", "amount"]
START = date(2026, 6, 1)
END = date(2026, 11, 30)

VENDORS = {
    "packaging": ["Acme Packaging LLC", "Northwind Box Co.", "Pinnacle Cartons Inc."],
    "freight": ["BlueLine Freight Corp.", "Summit Logistics LLC", "Harbor Drayage Co."],
    "SaaS": ["CloudLedger Software Inc.", "DeskFlow SaaS Corp.", "MetricHub Analytics LLC"],
    "warehouse supplies": ["IronOak Warehouse Supply Co.", "Redwood Industrial LLC"],
    "maintenance": ["Granite State Maintenance Inc.", "Apex Mechanical Corp."],
}
ITEMS = {
    "packaging": ["Corrugated Box 12x12", "Poly Mailer 10x13", "Stretch Wrap Roll", "Label Roll 4x6"],
    "freight": ["LTL Shipment", "Pallet Freight", "Fuel Surcharge"],
    "SaaS": ["Monthly Subscription", "Seat License"],
    "warehouse supplies": ["Nitrile Gloves Box", "Packing Tape Case", "Safety Vest"],
    "maintenance": ["Conveyor Service Call", "Forklift PM", "HVAC Filter Set"],
}
SUFFIX_VARIANTS = ["", " LLC", " Inc.", " Corp.", " Co.", ", LLC", ", Inc."]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def messy_vendor(rng, name):
    base, _, suffix = name.rpartition(" ")
    style = rng.random()
    if style < 0.45:
        out = name
    elif style < 0.6:
        out = name.upper()
    elif style < 0.72:
        out = name.lower()
    elif style < 0.85:
        out = base + rng.choice(["", " LLC", " Inc"])  # suffix dropped or swapped
    else:
        out = base + "," + rng.choice([" LLC", " Inc.", " Co."])
    if rng.random() < 0.15:
        out = "  " + out.replace(" ", "  ", 1) + " "
    return out


def messy_date(rng, d):
    f = rng.randrange(5)
    if f == 0:
        return d.isoformat()
    if f == 1:
        return f"{d.month:02d}/{d.day:02d}/{d.year}"
    if f == 2:
        return f"{d.month}/{d.day}/{d.year % 100:02d}"
    if f == 3:
        return f"{MONTHS[d.month - 1]} {d.day:02d}, {d.year}"
    return f"{d.year}/{d.month:02d}/{d.day:02d}"


def messy_amount(rng, v, credit=False):
    v = Decimal(v)
    if credit or v < 0:
        v = abs(v)
        return rng.choice([f"(${v:,.2f})", f"(${v:.2f})", f"-{v:.2f}", f"- ${v:,.2f}"])
    f = rng.randrange(5)
    if f == 0:
        return f"${v:,.2f}"
    if f == 1:
        return f"{v:.2f}"
    if f == 2:
        return f" {v:,.2f} "
    if f == 3:
        return f"${v:.2f}"
    return f"{v:,.2f}"


def rand_day(rng):
    return START + timedelta(days=rng.randrange((END - START).days + 1))


def build(n_background, seed, plant):
    rng = random.Random(seed)
    used_amounts = set()
    rows = []  # dicts with tags

    def fresh_amount(lo, hi):
        while True:
            cents = rng.randrange(lo * 100, hi * 100)
            a = Decimal(cents) / 100
            if a not in used_amounts and a % 1 != 0:
                used_amounts.add(a)
                return a

    def add(tag, d, vendor, category, item, qty, unit, amount, **messy):
        rows.append(dict(tag=tag, d=d, vendor=vendor, category=category, item=item,
                         qty=qty, unit=unit, amount=amount, **messy))

    # Background rows: each (vendor, item) has ONE stable catalog unit price, like a real
    # price list, so background data contains no accidental price changes.
    catalog = {}
    for cat, vs in VENDORS.items():
        for v in vs:
            for it in ITEMS[cat]:
                catalog[(v, it)] = (Decimal(rng.randrange(150, 9000)) / 100).quantize(Decimal("0.01"))
    reserved = {("Acme Packaging LLC", "Corrugated Box 12x12"), ("Northwind Box Co.", "Stretch Wrap Roll"),
                ("Redwood Industrial LLC", "Nitrile Gloves Box"), ("Pinnacle Cartons Inc.", "Poly Mailer 10x13"),
                ("Granite State Maintenance Inc.", "HVAC Filter Set"), ("Apex Mechanical Corp.", "Forklift PM"),
                ("CloudLedger Software Inc.", "Monthly Subscription"), ("DeskFlow SaaS Corp.", "Seat License"),
                ("IronOak Warehouse Supply Co.", "Safety Vest"), ("BlueLine Freight Corp.", "Fuel Surcharge")}
    cats = list(VENDORS)
    bg_pairs = set()
    for _ in range(n_background):
        while True:
            cat = rng.choice(cats)
            vendor = rng.choice(VENDORS[cat])
            item = rng.choice(ITEMS[cat])
            if (vendor, item) not in reserved:
                break
        qty = rng.randrange(1, 40)
        unit = catalog[(vendor, item)]
        amount = unit * qty
        bg_pairs.add((vendor, item))
        add("background", rand_day(rng), vendor, cat, item, qty, unit, amount)

    truth = {"synthetic": True, "seed": seed}
    if not plant:
        # throughput benchmark only: background repeats are left as generated
        return rng, rows, truth

    # --- legitimate monthly recurring bills: same vendor + same amount, ~28-31 days apart
    recurring = [("CloudLedger Software Inc.", "SaaS", "Monthly Subscription", Decimal("249.00")),
                 ("DeskFlow SaaS Corp.", "SaaS", "Seat License", Decimal("1180.00")),
                 ("IronOak Warehouse Supply Co.", "warehouse supplies", "Safety Vest", Decimal("86.50")),
                 ("BlueLine Freight Corp.", "freight", "Fuel Surcharge", Decimal("415.00"))]
    rec_rows = 0
    for vendor, cat, item, amt in recurring:
        used_amounts.add(amt)
        d = date(2026, 6, rng.randrange(1, 5))
        for m in range(6):
            add("recurring", d, vendor, cat, item, 1, amt, amt)
            rec_rows += 1
            nxt = (d.replace(day=1) + timedelta(days=32)).replace(day=d.day)
            d = nxt
    truth["recurring_rows"] = rec_rows
    truth["recurring_series"] = len(recurring)

    # --- credit memos, including a repeated credit of the same amount (must not be flagged)
    credits = 0
    for vendor, cat, amt, d in [
        ("Acme Packaging LLC", "packaging", Decimal("250.00"), date(2026, 7, 14)),
        ("Acme Packaging LLC", "packaging", Decimal("250.00"), date(2026, 7, 14)),
        ("Summit Logistics LLC", "freight", Decimal("1320.75"), date(2026, 8, 3)),
        ("Summit Logistics LLC", "freight", Decimal("1320.75"), date(2026, 8, 5)),
        ("Apex Mechanical Corp.", "maintenance", Decimal("640.00"), date(2026, 9, 21)),
        ("Northwind Box Co.", "packaging", Decimal("98.20"), date(2026, 10, 9)),
    ]:
        add("credit", d, vendor, cat, "Credit Memo", 1, amt, -amt)
        credits += 1
    truth["credit_rows"] = credits

    # --- price series: hikes, drops, small rises
    # (vendor, item, category, [(date, unit_price, qty)])
    series = [
        ("Acme Packaging LLC", "Corrugated Box 12x12", "packaging", "hike", [
            (date(2026, 6, 3), "0.84", 500), (date(2026, 7, 2), "0.84", 600),
            (date(2026, 8, 5), "0.84", 450), (date(2026, 9, 4), "0.9072", 550),
            (date(2026, 10, 6), "0.9072", 500), (date(2026, 11, 5), "0.9072", 480)]),
        ("Northwind Box Co.", "Stretch Wrap Roll", "packaging", "hike", [
            (date(2026, 6, 10), "18.50", 24), (date(2026, 7, 15), "18.50", 30),
            (date(2026, 8, 19), "21.1455", 36), (date(2026, 9, 23), "21.1455", 24)]),
        ("Redwood Industrial LLC", "Nitrile Gloves Box", "warehouse supplies", "hike", [
            (date(2026, 6, 8), "12.00", 40), (date(2026, 7, 20), "12.00", 35),
            (date(2026, 9, 1), "12.90", 50), (date(2026, 10, 13), "12.90", 45)]),
        ("Pinnacle Cartons Inc.", "Poly Mailer 10x13", "packaging", "drop", [
            (date(2026, 6, 12), "0.22", 2000), (date(2026, 8, 12), "0.19", 2500),
            (date(2026, 10, 12), "0.17", 2000)]),
        ("Granite State Maintenance Inc.", "HVAC Filter Set", "maintenance", "drop", [
            (date(2026, 7, 1), "64.00", 6), (date(2026, 9, 1), "58.00", 6)]),
        ("Apex Mechanical Corp.", "Forklift PM", "maintenance", "small", [
            (date(2026, 6, 15), "310.00", 1), (date(2026, 8, 15), "319.30", 1),
            (date(2026, 10, 15), "325.00", 1)]),
    ]
    planted_hikes = []
    for vendor, item, cat, kind, pts in series:
        for d, unit, qty in pts:
            unit = Decimal(unit)
            amt = (unit * qty).quantize(Decimal("0.01"))
            used_amounts.add(amt)
            add("price_" + kind, d, vendor, cat, item, qty, unit, amt)
        if kind == "hike":
            # compute expected from the planted points (independent of the auditor)
            prev = None
            for i, (d, unit, qty) in enumerate(pts):
                unit = Decimal(unit)
                if prev is not None and unit > prev and (unit - prev) / prev * 100 >= 5:
                    aff = []
                    for later in pts[i:]:
                        if Decimal(later[1]) != unit:
                            break
                        aff.append(later)
                    extra = sum(((unit - prev) * a[2] for a in aff), Decimal(0))
                    planted_hikes.append({"vendor": vendor, "item": item, "prior": str(prev),
                                          "new": str(unit), "extra": str(extra.quantize(Decimal("0.01")))})
                prev = unit
    truth["price_hikes"] = planted_hikes

    # space background repeats BEFORE planting, so planted copies keep their source dates
    respace_background(rows)

    # --- exact duplicates: copy an existing background row, same day, maybe different formatting
    bg = [r for r in rows if r["tag"] == "background"]
    picks = rng.sample(bg, 9)
    exact = []
    for i, src in enumerate(picks):
        copies = 2 if i == 0 else 1  # one charge billed three times
        for _ in range(copies):
            dup = dict(src)
            dup["tag"] = "exact_dup"
            rows.append(dup)
        exact.append({"amount": str(src["amount"]), "copies": copies})
    truth["exact_duplicates"] = {"charges": sum(e["copies"] for e in exact),
                                "total": str(sum((Decimal(e["amount"]) * e["copies"] for e in exact), Decimal(0))),
                                "groups": exact}

    # --- near duplicates: same vendor + same amount, 2 days later
    near = []
    for src in rng.sample([r for r in bg if r not in picks], 7):
        d2 = src["d"] + timedelta(days=2)
        if d2 > END:
            d2 = src["d"] - timedelta(days=2)
        dup = dict(src)
        dup["tag"] = "near_dup"
        dup["d"] = d2
        rows.append(dup)
        near.append(str(src["amount"]))
    truth["near_duplicates"] = {"pairs": len(near), "total": str(sum((Decimal(a) for a in near), Decimal(0))),
                               "amounts": near}

    # --- malformed rows
    bad = []
    base = dict(category="freight", item="LTL Shipment", qty=2, unit=Decimal("150.00"))
    for i in range(4):
        bad.append(dict(tag="bad_vendor", d=rand_day(rng), vendor="", amount=Decimal("310.10") + i, **base))
    for i, bad_date in enumerate(["13/45/2026", "2026-02-30", "not a date", ""]):
        bad.append(dict(tag="bad_date", d=None, date_text=bad_date, vendor="Summit Logistics LLC",
                        amount=Decimal("455.20") + i, **base))
    for i, bad_amt in enumerate(["N/A", "twelve", "--", "$1,2O0.00"]):
        bad.append(dict(tag="bad_amount", d=rand_day(rng), vendor="Harbor Drayage Co.", amount=None,
                        amount_text=bad_amt, **base))
    for i in range(3):
        bad.append(dict(tag="bad_qty", d=rand_day(rng), vendor="Acme Packaging LLC", category="packaging",
                        item="Label Roll 4x6", qty=None, qty_text="three", unit=Decimal("22.00"),
                        amount=Decimal("66.00") + i))
    for i in range(3):
        bad.append(dict(tag="missing_amount", d=rand_day(rng), vendor="Redwood Industrial LLC",
                        category="warehouse supplies", item="Packing Tape Case", qty=None, unit=None, amount=None,
                        amount_text=""))
    rows.extend(bad)
    truth["malformed_rows"] = len(bad)
    return rng, rows, truth


RECUR_GAP = 6  # background rows with the same vendor + amount are kept > 6 days apart (> dup window of 3)


def vnorm(name):
    import re
    toks = re.sub(r"[^a-z0-9 ]+", " ", name.lower()).split()
    while len(toks) > 1 and toks[-1] in {"llc", "inc", "corp", "co"}:
        toks.pop()
    return " ".join(toks)


def respace_background(rows):
    """Stable catalog prices mean the same vendor can bill the same amount (same qty) more
    than once. Keep those background repeats far apart (> RECUR_GAP days) so they are
    legitimate repeat purchases, not planted duplicates. Planted rows keep their dates;
    background rows are moved deterministically (list order) if they collide."""
    span = (END - START).days
    taken = {}
    for r in rows:
        if r["tag"] != "background" and r["d"] is not None and r["vendor"] and r["amount"] is not None:
            taken.setdefault((vnorm(r["vendor"]), abs(r["amount"])), []).append(r["d"])
    for r in rows:
        if r["tag"] != "background":
            continue
        key = (vnorm(r["vendor"]), r["amount"])
        dates = taken.setdefault(key, [])
        def ok(d):
            return all(abs((d - o).days) > RECUR_GAP for o in dates)
        if not ok(r["d"]):
            for off in range(1, span + 1):
                for cand in (r["d"] + timedelta(days=off), r["d"] - timedelta(days=off)):
                    if START <= cand <= END and ok(cand):
                        r["d"] = cand
                        break
                else:
                    continue
                break
            else:
                raise RuntimeError(f"cannot place background row {key}")
        dates.append(r["d"])


def render(rng, rows, path):
    rng.shuffle(rows)
    inv = 10000
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for r in rows:
            inv += rng.randrange(1, 4)
            d = r.get("date_text") if r["d"] is None else messy_date(rng, r["d"])
            vendor = "" if r["vendor"] == "" else messy_vendor(rng, r["vendor"])
            if "amount_text" in r:
                amt = r["amount_text"]
            else:
                amt = messy_amount(rng, r["amount"], credit=r["amount"] < 0)
            qty = r.get("qty_text", "" if r["qty"] is None else str(r["qty"]))
            unit = "" if r["unit"] is None else f"{Decimal(r['unit']):.4f}".rstrip("0").rstrip(".")
            w.writerow([d, vendor, f"INV-{inv}", r["category"], r["item"], qty, unit, amt])
    return len(rows)


def main():
    rng, rows, truth = build(1120, SEED, plant=True)
    n = render(rng, rows, "sample_vendor_export.csv")
    truth["rows"] = n
    truth["note"] = "SYNTHETIC test data generated by generate_sample.py; not real business data."
    with open("sample_truth.json", "w") as fh:
        json.dump(truth, fh, indent=2)
    rng2, rows2, _ = build(10000, SEED + 1, plant=False)
    n2 = render(rng2, rows2, "bench_10k.csv")
    print(f"SYNTHETIC test data: sample_vendor_export.csv rows={n}, bench_10k.csv rows={n2}, seed={SEED}")


if __name__ == "__main__":
    main()
