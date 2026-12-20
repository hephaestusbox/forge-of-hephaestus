#!/usr/bin/env python3
"""gap_test.py - Honest boundary and real-world failure-mode tests for reorder_radar.py.

Nothing is patched to hide these limits; each test runs the real CLI on small
SYNTHETIC CSVs (fictional suppliers) and prints exact behavior so operators know
where manual review is still required.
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
HEADER = [
    "sku", "product_name", "supplier", "supplier_email", "status", "on_hand",
    "allocated", "on_order", "avg_daily_sales", "lead_time_days", "safety_days",
    "moq", "case_pack", "unit_cost", "currency",
]


def run_case(name: str, rows: list[list[str]]) -> dict:
    csv_p = os.path.join(GAP_DIR, f"{name}.csv")
    out_p = os.path.join(GAP_DIR, f"{name}_out")
    with open(csv_p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerows(rows)
    subprocess.run(
        [sys.executable, os.path.join(HERE, "reorder_radar.py"), csv_p, "--as-of", "2026-12-20",
         "--out-dir", out_p, "--no-color"],
        cwd=HERE, capture_output=True, text=True, check=True,
    )
    with open(os.path.join(out_p, "inventory_report.json"), encoding="utf-8") as fh:
        rep = json.load(fh)
    with open(os.path.join(out_p, "quarantine.csv"), encoding="utf-8") as fh:
        rep["_quar"] = list(csv.DictReader(fh))
    with open(os.path.join(out_p, "reorder_plan.csv"), encoding="utf-8") as fh:
        rep["_plan"] = list(csv.DictReader(fh))
    with open(os.path.join(out_p, "overstock_watch.csv"), encoding="utf-8") as fh:
        rep["_over"] = list(csv.DictReader(fh))
    with open(os.path.join(out_p, "supplier_po_drafts.md"), encoding="utf-8") as fh:
        rep["_drafts"] = fh.read()
    return rep


def main() -> None:
    print("=== GAP / BOUNDARY TESTS (real CLI runs, as-of 2026-12-20, SYNTHETIC rows) ===\n")

    # (a) flat trailing velocity vs a seasonal spike
    # avg_daily_sales 2/day is a flat trailing average; a holiday spike of 8/day is not in the export.
    rep = run_case("seasonal", [
        ["S-1", "Gift Box Kraft", "Harbor & Pine Packaging", "po@harborpine.example", "active",
         "120", "0", "0", "2", "14", "7", "1", "1", "3.00", "USD"],
    ])
    b = rep["buckets"]
    dos_flat = 120 / 2
    dos_spike = 120 / 8
    print("(a) Flat trailing sales velocity does not predict seasonal spikes:")
    print(f"    S-1 on_hand 120, avg_daily_sales 2 -> days_of_supply {dos_flat:.1f}, bucket "
          f"{'HEALTHY' if b['HEALTHY'] == 1 else b}; plan rows {len(rep['_plan'])}")
    print(f"    If demand jumps to 8/day for a seasonal peak, real cover is {dos_spike:.1f} days < lead+safety 21,"
          " but the script has no seasonality input and would still say HEALTHY.\n")

    # (b) non-USD
    rep = run_case("multicurrency", [
        ["C-1", "Steel Hinge 3in", "Ironleaf Components", "po@ironleaf.example", "active",
         "5", "0", "0", "2", "10", "5", "1", "1", "4.00", "USD"],
        ["C-2", "Steel Hinge 3in", "Ironleaf Components", "po@ironleaf.example", "active",
         "5", "0", "0", "2", "10", "5", "1", "1", "4.00", "EUR"],
        ["C-3", "Glass Jar 16oz", "Willowbrook Glass", "orders@willowbrook.example", "active",
         "5", "0", "0", "2", "10", "5", "1", "1", "£3.20", "USD"],
    ])
    print("(b) Non-USD unit costs are quarantined rather than FX-converted:")
    print(f"    valid rows {rep['rows_valid']} (USD control only); quarantined {rep['rows_quarantined']} "
          f"{[(q['line_number'], q['reason']) for q in rep['_quar']]}\n")

    # (c) supplier name drift
    rep = run_case("supplier_drift", [
        ["D-1", "Poly Tote 18in", "Cascade Plastics", "orders@cascadeplastics.example", "active",
         "5", "0", "0", "2", "10", "5", "1", "1", "4.00", "USD"],
        ["D-2", "Poly Bag 10x13", "Cascade Plastics LLC", "orders@cascadeplastics.example", "active",
         "5", "0", "0", "2", "10", "5", "1", "1", "4.00", "USD"],
    ])
    heads = [l for l in rep["_drafts"].splitlines() if l.startswith("## ")]
    print("(c) Supplier name drift ('Cascade Plastics' vs 'Cascade Plastics LLC'):")
    print(f"    consolidated PO drafts generated = {rep['po_drafts']['supplier_emails']} {heads}"
          " (NOT fuzzy-merged; the LLC suffix splits one supplier into 2 drafts)\n")

    # (d) zero velocity with stock
    rep = run_case("zero_velocity", [
        ["Z-1", "Corner Brace Steel", "Summit Alloy Works", "orders@summitalloy.example", "active",
         "140", "0", "0", "0", "21", "7", "1", "1", "22.00", "USD"],
        ["Z-2", "Corner Brace Steel", "Summit Alloy Works", "orders@summitalloy.example", "active",
         "0", "0", "0", "0", "21", "7", "1", "1", "22.00", "USD"],
    ])
    print("(d) Zero-velocity SKUs:")
    for o in rep["_over"]:
        print(f"    {o['sku']} on_hand {o['on_hand']} avg_daily_sales {o['avg_daily_sales']} -> {o['reason']} "
              f"trapped ${o['trapped_cash']} (days_of_supply left blank, no divide-by-zero)")
    print(f"    Z-2 zero velocity and zero stock -> counted HEALTHY (nothing to reorder or clear); "
          f"buckets {rep['buckets']}\n")

    # (e) on_order without ETA
    rep = run_case("inbound_eta", [
        # available 10 / 2 per day = 5 days < lead time 14; inbound 200 lifts net position above ROP
        ["E-1", "Mailer Box 12x9x4", "Stonebridge Cartons", "po@stonebridge.example", "active",
         "10", "0", "200", "2", "14", "3", "1", "10", "3.30", "USD"],
        # same SKU without inbound would be ORDER_TODAY
        ["E-2", "Mailer Box 12x9x4", "Stonebridge Cartons", "po@stonebridge.example", "active",
         "10", "0", "0", "2", "14", "3", "1", "10", "3.30", "USD"],
    ])
    print("(e) on_order has no ETA column: prevents double-ordering but cannot prove the PO arrives on time:")
    for p in rep["_plan"]:
        print(f"    {p['sku']} available {p['available']} on_order {p['on_order']} net {p['net_position']} "
              f"ROP {p['reorder_point']} -> {p['bucket']} flags={p['flags'] or '-'} in_po_draft={p['in_po_draft']}")
    print("    E-1 is not re-ordered (inbound counted), but flagged INBOUND_GAP because on-hand covers only "
          "5.0 days vs 14-day lead time; if the inbound PO is late or short, the shelf runs dry.")
    print("    The export carries no PO ETA, so the gap is a warning, not a dated prediction.")


if __name__ == "__main__":
    main()
