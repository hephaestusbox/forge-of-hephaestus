# Vendor Invoice Audit ($0, Python stdlib only)

Find duplicate vendor charges and silent price increases in a monthly vendor/expense CSV export.
One command, no installs, no accounts, no paid tools.

It answers three questions:

1. **Was I charged twice?** Same vendor, same amount, same day.
2. **Was the same charge billed again a few days later?** Same vendor, same amount, 1 to 3 days apart (configurable).
3. **Did a unit price quietly go up?** Tracks each vendor + item over time and flags increases of 5% or more (configurable), with the extra cost across the quantity bought at the new price.

Rows it can't read (missing vendor, bad date, non-numeric amount, ...) are never dropped. They go to `quarantine.csv` with the source line number and the reason.

## Quickstart

Requires Python 3.9+ (uses only the standard library).

```bash
# Optional: generate synthetic sample data to try it out
python3 generate_sample.py

# Audit your export
python3 invoice_audit.py sample_vendor_export.csv --out-dir audit_out
```

Options:

| Option | Default | Meaning |
|---|---|---|
| `--out-dir DIR` | `audit_out` | where output files go |
| `--dup-window-days N` | `3` | near-duplicate window in days |
| `--price-threshold PCT` | `5.0` | unit-price increase (%) to flag |
| `--no-color` | off | plain output without ANSI colors |
| `--color` | off | force colors when piping output |

## Input format

A CSV with a header row. Required columns: `date`, `vendor`, `amount`. Optional: `invoice_id`, `item` (or `description`), `quantity`, `unit_price`, `category`. Common header aliases are accepted.

Handled messiness:

- Amounts like `$1,234.50`, ` 1,234.50 `, `1234.50`, credits like `($250.00)`, `-$250.00`, `- $250.00`
- Dates like `2026-03-04`, `03/04/2026`, `3/4/26`, `Mar 04, 2026`, `2026/03/04`
- Vendor casing, extra spaces and legal suffixes (`LLC`, `Inc.`, `Corp.`, `Co.`)

Note: dates written as `Mar 04, 2026` contain a comma, so they must be quoted in the CSV (spreadsheet apps do this on export). An unquoted one is quarantined with a hint, not misread.

## Output

- `cleaned.csv`: normalized rows (ISO dates, normalized vendor names, exact decimal amounts)
- `quarantine.csv`: unreadable rows with `source_line` and `reason`
- `audit_report.json`: summary counts and dollar totals, every finding with source line numbers, settings, runtime
- terminal report: rows processed, quarantined, duplicates and price creep with dollar totals, runtime

## How findings are counted

- **Exact duplicate**: same normalized vendor + same positive amount + same date. Each extra copy counts as one duplicate charge; the dollar total is the extra copies only.
- **Near-duplicate**: same normalized vendor + same positive amount on two different dates 1 to N days apart. Counted as one suspected repeat pair; the dollar total is one copy of the amount.
- **Unit-price creep**: per normalized vendor + item, in date order, a unit price that rises by at least the threshold versus the previous purchase. Extra cost = (new price - prior price) x quantity of purchases at the new price until the price changes again. Price drops are not flagged.
- Credits and negative amounts are never treated as duplicates.

All money math uses `Decimal`, not floating point.

## Verify it yourself

```bash
python3 stress_test.py   # checks results against planted ground truth; prints PASS/FAIL and timings
python3 gap_test.py      # shows the known boundaries below
```

All test data produced by `generate_sample.py` is **synthetic** (made-up vendors and amounts).

## Honest limitations

- **Vendor typos are not matched.** `Acme Packaging LLC` and `Acmee Packaging LLC` are treated as different vendors, so a duplicate between them is missed.
- **Split billing is not understood.** Two equal halves of one bill (for example $600 + $600 on the same day) look exactly like a duplicate charge and get flagged; check them by hand. Unequal splits ($700 + $500) slip through, and an original $1,200 charge is never linked to a later $600 + $600 re-billing.
- Findings are candidates for review, not proof of an error. Legitimate repeat purchases of the same amount within the window will be flagged as near-duplicates.
- Unit-price creep needs an `item` and `unit_price` column. If a vendor changes item descriptions, the price history splits.
- US-style month/day dates are assumed for slash formats.

## License

MIT. See `LICENSE`.
