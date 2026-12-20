#!/usr/bin/env python3
"""generate_sample.py - SYNTHETIC test data for reorder_radar.py (seed 20261220).

All SKUs, product names, suppliers, and emails below are fictional and generated
for testing only (emails use the reserved .example domain). Writes:
  - sample_inventory.csv  (~220 rows: valid SYNTHETIC SKUs + planted malformed rows)
  - sample_truth.json     (independent ground truth; does NOT import reorder_radar)
  - bench_5k.csv          (5,000 SYNTHETIC rows for throughput benchmarking)
"""
from __future__ import annotations

import csv
import json
import math
import os
import random
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 20261220
AS_OF = "2026-12-20"
COVER_DAYS = 30
OVERSTOCK_DAYS = Decimal("180")
CONC_PCT = Decimal("35")

HEADER = [
    "sku", "product_name", "supplier", "supplier_email", "status", "on_hand",
    "allocated", "on_order", "avg_daily_sales", "lead_time_days", "safety_days",
    "moq", "case_pack", "unit_cost", "currency",
]

# Fictional B2B suppliers (SYNTHETIC)
SUPPLIERS = [
    ("Cascade Plastics", "orders@cascadeplastics.example"),
    ("Northline Fasteners", "sales@northlinefasteners.example"),
    ("Harbor & Pine Packaging", "po@harborpine.example"),
    ("Summit Alloy Works", "orders@summitalloy.example"),
    ("Redcedar Label Co", ""),  # missing supplier email on purpose
    ("Bluegate Adhesives", "orders@bluegate.example"),
    ("Ironleaf Components", "po@ironleaf.example"),
    ("Willowbrook Glass", "orders@willowbrook.example"),
    ("Prairie Bolt Supply", "sales@prairiebolt.example"),
    ("Stonebridge Cartons", "po@stonebridge.example"),
    ("Meridian Foam Products", "orders@meridianfoam.example"),
    ("Oakridge Industrial Tape", "po@oakridge.example"),
]
PRODUCTS = [
    "Poly Tote 18in", "Hex Bolt M8 Zinc", "Mailer Box 12x9x4", "Aluminum Bracket L",
    "Thermal Label Roll 4x6", "Clear Adhesive 250ml", "Steel Hinge 3in", "Glass Jar 16oz",
    "Carriage Bolt 1/4in", "Corrugated Sheet 24x36", "Foam Insert Sheet", "Packing Tape 2in",
    "Poly Bag 10x13", "Lock Nut M6", "Gift Box Kraft", "Corner Brace Steel",
    "Label Sheet A4", "Epoxy Resin 500ml", "Drawer Slide 16in", "Glass Bottle 8oz",
]


def D(x) -> Decimal:
    s = str(x).strip()
    return Decimal(s) if s else Decimal(0)


def q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def rup(qty: Decimal, pack: int) -> int:
    if qty <= 0:
        return 0
    return math.ceil(qty / Decimal(pack)) * pack


def fmt_cost(v: Decimal, style: int) -> str:
    m = style % 4
    if m == 0:
        return f"${v:,.2f}"
    if m == 1:
        return f"{v:.2f}"
    if m == 2:
        return f"USD {v:,.2f}"
    return f"${v:.2f}"


class Builder:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.rows: list[list[str]] = []
        self.truth_rows: list[dict] = []  # parsed valid rows for independent truth
        self.seq = 1000

    def sku(self, prefix="SKU") -> str:
        self.seq += 1
        return f"{prefix}-{self.seq}"

    def add(self, supplier_idx, *, status="active", on_hand, allocated=0, on_order=0, ads,
            lt=10, sd=5, moq=1, pack=1, cost="5.00", currency="USD", sku=None, product=None,
            supplier_override=None, email_override=None, style=None, track=True):
        sup, email = SUPPLIERS[supplier_idx]
        if supplier_override is not None:
            sup = supplier_override
        if email_override is not None:
            email = email_override
        sku = sku or self.sku()
        product = product or self.rng.choice(PRODUCTS)
        style = self.rng.randrange(4) if style is None else style
        row = [
            sku, product, sup, email, status, str(on_hand), str(allocated), str(on_order),
            str(ads), str(lt), str(sd), str(moq), str(pack), fmt_cost(D(cost), style), currency,
        ]
        self.rows.append(row)
        if track:
            st = status.strip().lower().replace(" ", "_").replace("-", "_") or "active"
            self.truth_rows.append({
                "sku": sku, "supplier": sup, "email": email, "status": st,
                "on_hand": D(on_hand), "allocated": D(allocated), "on_order": D(on_order),
                "ads": D(ads), "lt": int(lt), "sd": int(sd) if str(sd) != "" else 0,
                "moq": int(moq) if str(moq) != "" else 1, "pack": int(pack) if str(pack) != "" else 1,
                "cost": D(cost),
            })
        return sku


def truth_classify(t: dict) -> dict:
    ads = t["ads"]
    lts = D(t["lt"] + t["sd"])
    avail = t["on_hand"] - t["allocated"]
    net = avail + t["on_order"]
    rop = math.ceil(ads * lts)
    target = math.ceil(ads * (lts + D(COVER_DAYS)))
    dos = net / ads if ads > 0 else None
    adays = avail / ads if ads > 0 else None
    need = max(D(0), D(target) - net)
    oq = max(rup(need, t["pack"]), rup(D(t["moq"]), t["pack"])) if need > 0 else 0
    gap = t["on_order"] > 0 and ads > 0 and net > rop and adays < t["lt"]
    if ads > 0 and avail <= 0:
        b = "STOCKOUT_NOW"
    elif ads > 0 and net <= rop:
        b = "ORDER_TODAY"
    elif ads > 0 and dos <= lts + 14:
        b = "WATCH_14D"
    elif (ads == 0 and t["on_hand"] > 0) or (dos is not None and dos >= OVERSTOCK_DAYS):
        b = "OVERSTOCK_DEAD"
    else:
        b = "HEALTHY"
    return {"bucket": b, "gap": gap, "order_qty": oq, "line_cost": q2(D(oq) * t["cost"]),
            "trapped": q2(t["on_hand"] * t["cost"]), "dos": dos, "adays": adays,
            "dead": ads == 0}


def compute_truth(b: Builder, quarantine: list[dict], rows_total: int) -> dict:
    classified = [(t, truth_classify(t)) for t in b.truth_rows]
    active = [(t, c) for t, c in classified if t["status"] == "active"]
    excl = [(t, c) for t, c in classified if t["status"] in ("discontinued", "on_hold")]
    buckets = Counter(c["bucket"] for _, c in active)
    po = [(t, c) for t, c in active if c["bucket"] in ("STOCKOUT_NOW", "ORDER_TODAY")]
    spend = {}
    for t, c in po:
        spend[t["supplier"]] = spend.get(t["supplier"], D(0)) + c["line_cost"]
    total = q2(sum(spend.values(), D(0)))
    conc = sorted(s for s, v in spend.items() if q2(v / total * 100) >= CONC_PCT) if total > 0 else []
    over = [(t, c) for t, c in active if c["bucket"] == "OVERSTOCK_DEAD"]
    plan = [t["sku"] for t, c in active if c["bucket"] in ("STOCKOUT_NOW", "ORDER_TODAY", "WATCH_14D") or c["gap"]]
    return {
        "label": "SYNTHETIC ground truth computed independently by generate_sample.py",
        "seed": SEED,
        "as_of": AS_OF,
        "rows_total": rows_total,
        "rows_valid": len(classified),
        "rows_active": len(active),
        "rows_discontinued": sum(1 for t, _ in excl if t["status"] == "discontinued"),
        "rows_on_hold": sum(1 for t, _ in excl if t["status"] == "on_hold"),
        "rows_excluded": len(excl),
        "rows_quarantined": len(quarantine),
        "buckets": {k: buckets.get(k, 0) for k in ("STOCKOUT_NOW", "ORDER_TODAY", "WATCH_14D", "OVERSTOCK_DEAD", "HEALTHY")},
        "inbound_gap_skus": sorted(t["sku"] for t, c in active if c["gap"]),
        "reorder_plan_rows": len(plan),
        "plan_skus": sorted(plan),
        "po_lines": {t["sku"]: {"supplier": t["supplier"], "order_qty": c["order_qty"],
                               "line_cost": str(c["line_cost"]), "bucket": c["bucket"]}
                     for t, c in po},
        "po_supplier_emails": len(spend),
        "po_suppliers": sorted(spend),
        "total_po_spend": str(total),
        "po_spend_by_bucket": {
            bk: str(q2(sum((c["line_cost"] for _, c in po if c["bucket"] == bk), D(0))))
            for bk in ("STOCKOUT_NOW", "ORDER_TODAY")
        },
        "supplier_spend": {s: str(q2(v)) for s, v in sorted(spend.items())},
        "supplier_pct": {s: str(q2(v / total * 100)) for s, v in sorted(spend.items())} if total > 0 else {},
        "concentration_suppliers": conc,
        "overstock_skus_by_trapped_desc": [t["sku"] for t, c in sorted(over, key=lambda x: (-x[1]["trapped"], x[0]["sku"]))],
        "overstock_trapped_cash": str(q2(sum((c["trapped"] for _, c in over), D(0)))),
        "dead_stock": sum(1 for _, c in over if c["dead"]),
        "excluded_skus": sorted(t["sku"] for t, _ in excl),
        "excluded_with_stock": sum(1 for t, _ in excl if t["on_hand"] > 0),
        "excluded_trapped_cash": str(q2(sum((c["trapped"] for t, c in excl if t["on_hand"] > 0), D(0)))),
        "missing_email_po_suppliers": sorted({t["supplier"] for t, c in po
                                             if not any(tt["email"] for tt, cc in po if tt["supplier"] == t["supplier"])}),
        "quarantine": quarantine,
        "quarantine_reasons": dict(sorted(Counter(q["reason"] for q in quarantine).items())),
    }


def build_sample() -> tuple[list[list[str]], dict]:
    rng = random.Random(SEED)
    b = Builder(rng)
    special: dict[str, str] = {}

    # ---- planted boundary / special cases (SYNTHETIC) ----
    # lt=10 sd=5 -> lead+safety=15, ROP = ceil(ads*15); watch limit = 29 days
    special["stockout_zero_available"] = b.add(1, on_hand=12, allocated=12, ads=3, lt=10, sd=5, cost="4.25", pack=6)
    special["stockout_fully_allocated"] = b.add(2, on_hand=0, ads=1.5, lt=7, sd=3, cost="18.00", moq=10, pack=10)
    special["stockout_with_inbound"] = b.add(3, on_hand=4, allocated=4, on_order=50, ads=2, lt=14, sd=4, cost="9.50", pack=5)
    # ORDER_TODAY exact boundary: net == ROP
    special["order_today_net_eq_rop"] = b.add(1, on_hand=45, allocated=0, ads=3, lt=10, sd=5, cost="4.25", pack=6)  # ROP 45
    special["order_today_net_below_rop"] = b.add(6, on_hand=30, allocated=5, ads=2, lt=12, sd=4, cost="7.10", pack=12, moq=24)
    # double-order prevention: available alone below ROP, but inbound keeps net above ROP -> not ORDER_TODAY
    special["double_order_prevented"] = b.add(7, on_hand=20, on_order=100, ads=2, lt=10, sd=5, cost="6.00")
    # INBOUND_GAP healthy: net 210 > ROP 34, available days 5 < lt 14
    special["inbound_gap_healthy"] = b.add(8, on_hand=10, on_order=200, ads=2, lt=14, sd=3, cost="3.30", pack=10)
    # INBOUND_GAP watch: lt 20 sd 5 -> watch limit 39; net 70 / 2 = 35 days; available days 10 < 20
    special["inbound_gap_watch"] = b.add(9, on_hand=20, on_order=50, ads=2, lt=20, sd=5, cost="2.75", pack=5)
    # inbound but on-hand survives lead time -> no gap (available days 14 == lt 14)
    special["inbound_no_gap_boundary"] = b.add(10, on_hand=28, on_order=60, ads=2, lt=14, sd=3, cost="3.30")
    # WATCH exact boundary: dos == lead+safety+14 = 29 -> net 58, ads 2
    special["watch_boundary_eq"] = b.add(11, on_hand=58, ads=2, lt=10, sd=5, cost="1.90")
    # just past watch boundary: dos 29.5 -> healthy (or overstock no)
    special["watch_boundary_above"] = b.add(0, on_hand=59, ads=2, lt=10, sd=5, cost="1.90")
    # overstock exact boundary dos == 180: net 360 ads 2
    special["overstock_boundary_eq"] = b.add(2, on_hand=360, ads=2, lt=10, sd=5, cost="12.40")
    special["overstock_boundary_below"] = b.add(3, on_hand=358, ads=2, lt=10, sd=5, cost="12.40")
    # dead stock: zero velocity with stock
    special["dead_stock"] = b.add(5, on_hand=140, ads=0, lt=21, sd=7, cost="22.00")
    # zero velocity zero stock -> healthy (nothing to do)
    special["zero_zero"] = b.add(5, on_hand=0, ads=0, lt=21, sd=7, cost="22.00")
    # MOQ not a multiple of case pack: need small, moq 25, pack 12 -> 36
    special["moq_round_up_pack"] = b.add(4, on_hand=40, ads=1, lt=10, sd=5, cost="0.85", moq=25, pack=12)  # ROP 15? net 40 > 15 -> not order
    special["moq_round_up_pack_order"] = b.add(4, on_hand=5, ads=0.5, lt=10, sd=5, cost="0.85", moq=25, pack=12)
    # case pack rounding: raw need not multiple of pack
    special["case_pack_round"] = b.add(6, on_hand=5, ads=1.3, lt=9, sd=2, cost="3.15", pack=24, moq=24)
    # fractional quantities
    special["fractional_qty"] = b.add(7, on_hand="18.5", allocated="2.25", ads="0.75", lt=14, sd=7, cost="11.00", pack=6)
    # blank optional fields: allocated/on_order blank -> 0 ; safety blank -> 0; moq/pack blank -> 1
    special["blank_optionals"] = b.add(8, on_hand=25, allocated="", on_order="", ads=2, lt=8, sd="", moq="", pack="", cost="5.50")
    # status variants
    special["status_upper_active"] = b.add(9, status="Active", on_hand=80, ads=2, lt=10, sd=5, cost="2.00")
    special["status_blank"] = b.add(10, status="", on_hand=90, ads=2, lt=10, sd=5, cost="2.00")

    # discontinued / on_hold with stock (would otherwise be stockout/order) -> excluded, trapped cash tracked
    special["disc_with_stock_would_stockout"] = b.add(0, status="discontinued", on_hand=0, ads=4, lt=10, sd=5, cost="15.00")
    b.rows[-1][5] = "0"
    special["disc_with_stock"] = b.add(1, status="Discontinued", on_hand=220, ads=3, lt=10, sd=5, cost="15.00")
    special["hold_with_stock"] = b.add(2, status="on hold", on_hand=75, ads=5, lt=10, sd=5, cost="8.40")
    special["hold_no_stock"] = b.add(3, status="on_hold", on_hand=0, ads=2, lt=10, sd=5, cost="8.40")
    special["disc_no_stock"] = b.add(4, status="discontinued", on_hand=0, ads=0, lt=10, sd=5, cost="1.10")
    special["hold_with_stock_2"] = b.add(5, status="ON-HOLD", on_hand=48, ads=1, lt=10, sd=5, cost="31.00")
    special["disc_with_stock_2"] = b.add(6, status="discontinued", on_hand=310, ads=0, lt=10, sd=5, cost="6.75")
    special["hold_would_order"] = b.add(7, status="on_hold", on_hand=3, ads=6, lt=15, sd=5, cost="12.00")

    # concentration driver: Cascade Plastics (idx 0) gets several high-cost ORDER_TODAY / STOCKOUT lines
    for i, (oh, ads, cost, pack) in enumerate([
        (20, 6, "145.00", 5), (0, 4, "210.00", 2), (35, 8, "98.50", 5),
        (10, 5, "175.00", 1), (60, 10, "120.00", 10),
    ]):
        special[f"conc_{i}"] = b.add(0, on_hand=oh, ads=ads, lt=21, sd=7, cost=cost, pack=pack, moq=pack)

    planted_special = len(b.rows)

    # ---- random valid rows to reach 200 valid SKUs ----
    target_valid = 200
    while len(b.truth_rows) < target_valid:
        s_idx = rng.randrange(len(SUPPLIERS))
        ads = D(rng.choice(["0.5", "1", "1.5", "2", "2.5", "3", "4", "5", "6", "0"])) if rng.random() < 0.97 else D(0)
        lt = rng.choice([3, 5, 7, 10, 14, 21, 28, 35])
        sd = rng.choice([0, 2, 3, 5, 7, 10])
        pack = rng.choice([1, 1, 2, 4, 5, 6, 10, 12, 24])
        moq = pack * rng.choice([1, 1, 2, 3]) if rng.random() < 0.8 else rng.choice([1, 10, 25, 50])
        cover_days_supply = rng.choice([
            rng.uniform(0, 8), rng.uniform(8, 20), rng.uniform(15, 35), rng.uniform(30, 60),
            rng.uniform(50, 120), rng.uniform(100, 170), rng.uniform(170, 400),
        ])
        if ads == 0:
            on_hand = rng.choice([0, 5, 20, 60, 150])
        else:
            on_hand = int(D(cover_days_supply).quantize(D("0.01")) * ads) + rng.randrange(0, 3)
        allocated = rng.randrange(0, on_hand + 1) if on_hand > 0 and rng.random() < 0.4 else 0
        on_order = rng.choice([0, 0, 0, 10, 24, 50, 100, 200]) if rng.random() < 0.3 else 0
        cost = D(rng.randrange(50, 4000)) / D(100)
        status = "active"
        if rng.random() < 0.02:
            status = rng.choice(["discontinued", "on_hold"])
        cur = rng.choice(["USD", "USD", "USD", "", "usd"])
        b.add(s_idx, status=status, on_hand=on_hand, allocated=allocated, on_order=on_order,
              ads=ads, lt=lt, sd=sd, moq=moq, pack=pack, cost=cost, currency=cur)

    valid_count = len(b.rows)

    # ---- planted malformed rows (one defect each) ----
    quarantine: list[dict] = []

    def bad(row: list[str], reason: str) -> None:
        b.rows.append(row)
        quarantine.append({"line_number": len(b.rows) + 1, "reason": reason})

    def base(sku=None, sup_idx=1, **over) -> list[str]:
        sup, email = SUPPLIERS[sup_idx]
        vals = {
            "sku": b.sku("BAD") if sku is None else sku, "product_name": rng.choice(PRODUCTS), "supplier": sup,
            "supplier_email": email, "status": "active", "on_hand": "40", "allocated": "5",
            "on_order": "0", "avg_daily_sales": "2", "lead_time_days": "10", "safety_days": "5",
            "moq": "1", "case_pack": "1", "unit_cost": "$4.50", "currency": "USD",
        }
        vals.update(over)
        return [vals[h] for h in HEADER]

    first_valid_sku = b.rows[0][0]
    r = base(); bad(r + ["extra"], "column_count_mismatch")
    bad(base()[:14], "column_count_mismatch")
    bad(base(sku=""), "missing_sku")
    bad(base(sku="   "), "missing_sku")
    bad(base(sku=first_valid_sku), "duplicate_sku")
    bad(base(sku=b.rows[5][0]), "duplicate_sku")
    bad(base(supplier=""), "missing_supplier")
    bad(base(status="pending"), "unknown_status")
    bad(base(status="archived"), "unknown_status")
    bad(base(currency="EUR"), "non_usd_currency")
    bad(base(unit_cost="£3.20"), "non_usd_currency")
    bad(base(currency="CAD", unit_cost="4.50"), "non_usd_currency")
    bad(base(on_hand="-5"), "negative_quantity")
    bad(base(on_order="-10"), "negative_quantity")
    bad(base(on_hand="10", allocated="14"), "allocated_exceeds_on_hand")
    bad(base(lead_time_days="-3"), "invalid_lead_or_safety_days")
    bad(base(safety_days="2.5"), "invalid_lead_or_safety_days")
    bad(base(case_pack="0"), "invalid_pack_or_moq")
    bad(base(moq="-4"), "invalid_pack_or_moq")
    bad(base(unit_cost="n/a"), "non_numeric_or_invalid_cost")
    bad(base(unit_cost="0.00"), "non_numeric_or_invalid_cost")

    truth = compute_truth(b, quarantine, len(b.rows))
    truth["special_skus"] = special
    truth["valid_rows_before_malformed"] = valid_count
    truth["planted_special_rows"] = planted_special
    return b.rows, truth


def build_bench(n: int = 5000) -> list[list[str]]:
    rng = random.Random(SEED + 1)
    rows = []
    for i in range(n):
        sup, email = SUPPLIERS[rng.randrange(len(SUPPLIERS))]
        ads = D(rng.choice(["0", "0.5", "1", "2", "3", "4", "6", "8"]))
        on_hand = rng.randrange(0, 900)
        alloc = rng.randrange(0, on_hand + 1) if on_hand and rng.random() < 0.3 else 0
        pack = rng.choice([1, 2, 5, 6, 12, 24])
        status = rng.choices(["active", "discontinued", "on_hold"], [94, 3, 3])[0]
        row = [
            f"BENCH-{i + 1:05d}", rng.choice(PRODUCTS), sup, email, status, str(on_hand), str(alloc),
            str(rng.choice([0, 0, 0, 20, 60, 120])), str(ads), str(rng.choice([3, 7, 10, 14, 21, 30])),
            str(rng.choice([0, 3, 5, 7])), str(pack * rng.choice([1, 2])), str(pack),
            f"{D(rng.randrange(50, 20000)) / D(100):.2f}", "USD",
        ]
        if rng.random() < 0.02:
            row[5] = "-1"  # planted negative quantity -> quarantined
        rows.append(row)
    return rows


def write_csv(path: str, rows: list[list[str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerows(rows)


def main() -> None:
    rows, truth = build_sample()
    write_csv(os.path.join(HERE, "sample_inventory.csv"), rows)
    with open(os.path.join(HERE, "sample_truth.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh, indent=2)
        fh.write("\n")
    bench = build_bench()
    write_csv(os.path.join(HERE, "bench_5k.csv"), bench)
    print(f"SYNTHETIC data (seed {SEED}): sample_inventory.csv {len(rows)} rows "
          f"({truth['rows_valid']} valid, {truth['rows_quarantined']} planted malformed), "
          f"bench_5k.csv {len(bench)} rows")
    print("buckets:", truth["buckets"], "excluded:", truth["rows_excluded"])
    print("inbound_gap:", truth["inbound_gap_skus"])
    print("po:", truth["po_supplier_emails"], "suppliers,", len(truth["po_lines"]), "lines, $", truth["total_po_spend"])
    print("supplier_pct:", truth["supplier_pct"], "conc:", truth["concentration_suppliers"])
    print("quarantine reasons:", truth["quarantine_reasons"])


if __name__ == "__main__":
    main()
