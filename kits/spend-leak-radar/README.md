# Spend Leak Radar ($0 Local Business Card & Bank Statement Auditor)

Audit any business credit card or bank statement CSV locally in Python — zero pip installs, zero paid APIs, and **zero external uploads** of sensitive financial data.

## What It Catches
1. **`DOUBLE_CHARGE`** — Un-refunded identical charges to the same merchant on the same card within 48 hours (default `--double-window-days 2`). Automatically offsets charges that already received a matching refund within 14 days so reversed charges aren't falsely flagged.
2. **`SHADOW_DUPLICATE_CARD`** — Same recurring SaaS vendor billed across 2+ separate corporate cards within the same 31-day billing window.
3. **`PRICE_CREEP`** — Silent recurring subscription price hikes (requires a sustained flat-tier step-up of >=5% and >=$2 across at least 2 consecutive cycles, so metered cloud usage or 1-month spikes aren't falsely annualized 12x).
4. **`LARGE_OUTLIER`** — Single-charge spikes >=3.0x a merchant's historical median (and >=$50 above median), catching sudden seat/overage explosions.
5. **`FEE_LEAK`** — Avoidable bank, late, wire, FX, overdraft, and interest fees grouped by merchant and card.
6. **Data Hygiene Guardrails** — Exact `Decimal` math, auto-detection of sign conventions (Chase/Mercury negative debits, Amex/Ramp positive debits, or split Debit/Credit columns), exclusion of credit card autopay payments and pending/void/$0 holds, and a `quarantine.csv` with exact CSV line numbers for malformed dates, amounts, blank merchants, or non-USD rows.

## Quick Start
Requires Python 3.10+ (standard library only, `$0`).

```bash
# Run on the included synthetic 6-month statement (203 rows)
python3 spend_leak_radar.py sample_statement.csv --out-dir spend_out

# Run on your own bank or corporate card CSV export
python3 spend_leak_radar.py your_statement.csv --out-dir spend_out

# Run the standalone verification suite (42 checks)
python3 stress_test.py

# Run honest known-boundary tests
python3 gap_test.py
```

## Outputs Written to `--out-dir`
- `findings.csv` — Prioritized leaks sorted by severity and annualized/direct USD impact.
- `recurring_ledger.csv` — Detected weekly/monthly/quarterly subscriptions with annualized run-rate.
- `dispute_and_cancel_drafts.md` — Copy-pasteable dispute emails, price-creep inquiries, and shadow-card consolidation checklist (review-only; never auto-sent).
- `quarantine.csv` — Every malformed or non-USD row with exact CSV line number and reason.
- `spend_report.json` — Machine-readable summary.

## Known Boundaries
- **Legitimate identical flat-rate same-day purchases** (e.g., two $25 courier runs on the same day) will be flagged as `DOUBLE_CHARGE` and require human review before disputing.
- **Merchant legal-name rebrands** (e.g., `ACME DESIGN CO` -> `ACME CLOUD TECHNOLOGIES LLC`) cannot be linked without a custom vendor alias table.
- **Annual-only subscriptions** inside a 6-month CSV export appear once and require a multi-year export (>=3 charges) for cadence detection.

## License
MIT
