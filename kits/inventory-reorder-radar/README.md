# Inventory Reorder Radar & Supplier PO Drafts ($0 Python stdlib)

Turn a messy inventory & sales-velocity CSV export into a prioritized reorder plan, an overstock / dead-stock cash list, and **one consolidated purchase-order request draft per supplier** - locally, for $0.

## Why this exists
Small product businesses stock out because reorders are eyeballed in a spreadsheet, double-order stock that is already inbound on a PO, or round orders by hand and miss the supplier's MOQ or case pack. `reorder_radar.py` does the arithmetic exactly (Python `Decimal`, no floats) and shows every row it could not safely read.

## What it does
- Reads any standard inventory export (Shopify, WooCommerce, Square, NetSuite, or a spreadsheet) with columns:
  `sku,product_name,supplier,supplier_email,status,on_hand,allocated,on_order,avg_daily_sales,lead_time_days,safety_days,moq,case_pack,unit_cost,currency`
- Computes `available = on_hand - allocated`, `net_position = available + on_order` (inbound stock prevents double-ordering), `days_of_supply`, `reorder_point = ceil(avg_daily_sales x (lead_time + safety))`, and a target stock level of lead time + safety + `--cover-days` (default 30).
- Order quantity = need up to target, rounded **up** to the next `case_pack` multiple and floored at `moq` (MOQ itself rounded up to a case pack).
- Classifies active SKUs: `STOCKOUT_NOW`, `ORDER_TODAY`, `WATCH_14D`, `OVERSTOCK_DEAD` (zero velocity with stock, or days of supply >= `--overstock-days`, default 180), `HEALTHY`.
- Flags `INBOUND_GAP`: inbound stock keeps the net position above the reorder point, but on-hand cover is shorter than the lead time, so the shelf can run dry if the PO is late.
- Keeps `discontinued` / `on_hold` SKUs out of PO drafts while still tracking their trapped cash.
- Flags supplier concentration when one supplier is >= `--supplier-conc-pct` (default 35%) of recommended PO spend.
- Quarantines malformed rows with exact CSV line numbers and reason codes - nothing is silently dropped.

## Requirements
- Python 3.10+ (standard library only; zero external dependencies, zero paid APIs, zero uploads).

## Quick start
```bash
# 1. Generate SYNTHETIC test data (221 rows + 5,000-row benchmark, fictional SKUs and suppliers)
python3 generate_sample.py

# 2. Run the reorder radar
python3 reorder_radar.py sample_inventory.csv --as-of 2026-12-20 --out-dir reorder_out

# 3. Run the 83-check verification suite & known-boundary tests
python3 stress_test.py
python3 gap_test.py
```

## Running on your own CSV
```bash
python3 reorder_radar.py your_inventory.csv --out-dir reorder_out --cover-days 30 --overstock-days 180 --supplier-conc-pct 35 --no-color
```

Column notes:
- Blank `allocated` / `on_order` count as 0; blank `safety_days` counts as 0; blank `moq` / `case_pack` count as 1.
- Blank `status` counts as `active`. `on hold` / `on-hold` are recognized as `on_hold`.
- Headers are matched case-insensitively (spaces/hyphens become underscores).

## Outputs (written to `--out-dir`)
- `reorder_plan.csv` - STOCKOUT_NOW, ORDER_TODAY, WATCH_14D and INBOUND_GAP SKUs, sorted by urgency and stockout risk
- `overstock_watch.csv` - overstock / dead stock sorted by trapped cash (on_hand x unit_cost) descending
- `supplier_po_drafts.md` - one consolidated plain-text PO request draft per supplier (review before sending; nothing is sent automatically)
- `quarantine.csv` - every malformed row with line number, reason code, detail, and raw row
- `inventory_report.json` - machine-readable summary

## Known boundaries (read before trusting blindly)
- **Flat velocity**: `avg_daily_sales` is used as-is; seasonal spikes or promotions are not forecast.
- **USD only**: non-USD currencies or symbols are quarantined rather than FX-converted.
- **No fuzzy supplier matching**: `Cascade Plastics` and `Cascade Plastics LLC` produce two separate PO drafts.
- **No PO ETA**: `on_order` prevents double-ordering, but without an ETA the `INBOUND_GAP` flag is a warning, not a dated prediction.
- **Drafts only**: quantities use the unit cost in your export; supplier price breaks and freight are not modeled.

## License
MIT
