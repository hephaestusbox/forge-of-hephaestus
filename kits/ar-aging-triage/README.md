# AR Aging & Late-Invoice Collections Triage ($0 Python stdlib)

Turn a messy open-invoices CSV export (QuickBooks, Xero, Stripe, FreshBooks, or any spreadsheet) into a clean AR aging table, prioritized collections queue, and **one consolidated follow-up email draft per overdue customer** — 100% locally, with zero paid tools, zero pip installs, and zero customer data uploaded to a third-party cloud.

## Why this exists
Most small businesses and service operators lose cash flow not because customers refuse to pay, but because overdue invoices sit unworked across messy exports — or worse, someone sends 4 separate "past due" emails to the same client on Monday morning (or accidentally duns a disputed invoice).

## What it does
Given any open-invoices CSV, `ar_triage.py`:
- Uses exact `Decimal` math (`balance_due = amount - amount_paid`) — never floating-point rounding drift.
- Sorts active open invoices into standard AR aging buckets: **CURRENT**, **1-30d**, **31-60d**, **61-90d**, and **90+d**.
- **Protects disputed invoices** (`HOLD_DISPUTED`) and **active promise-to-pay dates** (`WAIT_PROMISED`) by automatically excluding them from dunning drafts.
- **Flags broken promises** (`promise_date < as_of`) and **customer concentration risk** (default >= 20% of total open AR).
- **Consolidates follow-ups**: writes **one** plain-text email draft per overdue customer listing all of their actionable overdue invoices, tone-matched to their oldest tier.
- **Never guesses on bad rows**: duplicate invoice IDs, non-USD currencies, negative credit memos, overpayments, invalid dates, and unquoted-comma rows go to `quarantine.csv` with exact CSV line numbers.

## Requirements
- Python 3.10+ (standard library only; zero external dependencies).

## Quick start
```bash
# 1. Generate synthetic test data (220 rows + 5,000-row benchmark, fictional customers)
python3 generate_sample.py

# 2. Run the AR triage report
python3 ar_triage.py sample_ar.csv --as-of 2026-12-19 --out-dir ar_out

# 3. Run the 47-check verification suite & known-boundary tests
python3 stress_test.py
python3 gap_test.py
```

## Running on your own CSV
```bash
python3 ar_triage.py your_open_invoices.csv --out-dir ar_out --concentration-pct 20
```

Recognized columns (case-insensitive, flexible aliases):
- Required: `invoice_id`, `customer`, `amount`, and `due_date` (or `invoice_date` + `terms`)
- Optional: `customer_email`, `amount_paid`, `status` (`open`, `partial`, `paid`, `void`, `disputed`), `promise_date`

## Outputs (written to `--out-dir`)
- `aging_summary.csv` — per-customer aging breakdown, % of AR, oldest overdue days, and risk flags
- `collections_queue.csv` — prioritized invoice-by-invoice worklist
- `followup_drafts.md` — ready-to-copy consolidated customer email drafts
- `quarantine.csv` — every malformed row with line number and plain-English reason
- `ar_report.json` — machine-readable summary

## Known boundaries (read before trusting blindly)
- **Slash dates** like `03/04/2026` are parsed as US `MM/DD/YYYY`. Export ISO `YYYY-MM-DD` if your accounting software mixes US and EU dates.
- **USD only**: rows with `€`, `£`, `EUR`, `GBP`, `CAD`, etc. are quarantined rather than FX-converted.
- **Credit memos & overpayments**: negative invoice amounts and `amount_paid > amount` are quarantined for manual reconciliation rather than silently netted.
- **No fuzzy customer matching**: `Acme Corp` and `Acme Corp.` are treated as two accounts so the script never merges two different entities by mistake.

## License
MIT
