#!/usr/bin/env python3
"""stress_test.py - verifies invoice_audit.py against the planted ground truth in
sample_truth.json (SYNTHETIC test data) and measures real wall-clock throughput.

Exit code 0 = every check passed, 1 = at least one failed.
"""
import csv
import json
import os
import subprocess
import sys
import time
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))


def run_audit(csv_path, out_dir, *extra):
    t0 = time.perf_counter()
    p = subprocess.run([PY, os.path.join(HERE, "invoice_audit.py"), csv_path, "--out-dir", out_dir,
                        "--no-color", *extra], cwd=HERE, capture_output=True, text=True)
    wall_ms = (time.perf_counter() - t0) * 1000
    if p.returncode != 0:
        print(p.stdout, p.stderr)
        raise SystemExit(f"invoice_audit.py failed on {csv_path}")
    with open(os.path.join(HERE, out_dir, "audit_report.json")) as fh:
        rep = json.load(fh)
    return rep, wall_ms, p.stdout


def main():
    print("invoice_audit.py stress test - SYNTHETIC test data (generate_sample.py, seed 20261217)")
    t = time.perf_counter()
    g = subprocess.run([PY, "generate_sample.py"], cwd=HERE, capture_output=True, text=True)
    check("generate_sample.py runs", g.returncode == 0, g.stdout.strip())
    with open(os.path.join(HERE, "sample_truth.json")) as fh:
        truth = json.load(fh)

    rep, wall, out = run_audit("sample_vendor_export.csv", "stress_out")
    s = rep["summary"]
    print(f"\n--- sample_vendor_export.csv (SYNTHETIC, {s['rows_processed']} rows) ---")
    check("rows processed == generated rows", s["rows_processed"] == truth["rows"],
          f"{s['rows_processed']} vs {truth['rows']}")
    check("no row silently dropped: cleaned + quarantined == rows processed",
          s["cleaned_rows"] + s["quarantined_rows"] == s["rows_processed"],
          f"{s['cleaned_rows']} + {s['quarantined_rows']} = {s['rows_processed']}")
    check("quarantined rows == planted malformed rows", s["quarantined_rows"] == truth["malformed_rows"],
          f"{s['quarantined_rows']} vs {truth['malformed_rows']}")

    with open(os.path.join(HERE, "stress_out", "quarantine.csv"), newline="") as fh:
        q = list(csv.DictReader(fh))
    with open(os.path.join(HERE, "sample_vendor_export.csv"), newline="") as fh:
        src = list(csv.reader(fh))
    line_ok = all(int(r["source_line"]) >= 2 and r["reason"].strip() for r in q)
    check("every quarantined row has a source line number and a reason", line_ok and len(q) == s["quarantined_rows"],
          f"{len(q)} rows; reasons: " + "; ".join(sorted({r['reason'].split(' ')[0] + ' ' + r['reason'].split(' ')[1] for r in q})))
    reasons = {}
    for r in q:
        k = r["reason"].split("'")[0].strip()
        reasons[k] = reasons.get(k, 0) + 1
    print("       quarantine reasons:", json.dumps(reasons, sort_keys=True))

    ex = truth["exact_duplicates"]
    check("exact duplicate charges == planted", s["exact_duplicate_charges"] == ex["charges"],
          f"{s['exact_duplicate_charges']} vs {ex['charges']}")
    check("exact duplicate $ total == planted", Decimal(s["exact_duplicate_total"]) == Decimal(ex["total"]),
          f"${Decimal(s['exact_duplicate_total']):,.2f} vs ${Decimal(ex['total']):,.2f}")
    planted_exact = sorted(Decimal(gp["amount"]) for gp in ex["groups"] for _ in range(gp["copies"]))
    found_exact = sorted(Decimal(gp["amount"]) for gp in rep["exact_duplicates"] for _ in range(gp["duplicate_count"]))
    check("exact duplicate amounts match planted amounts one-for-one", planted_exact == found_exact)

    nd = truth["near_duplicates"]
    check("near-duplicate pairs == planted", s["near_duplicate_pairs"] == nd["pairs"],
          f"{s['near_duplicate_pairs']} vs {nd['pairs']}")
    check("near-duplicate $ total == planted", Decimal(s["near_duplicate_total"]) == Decimal(nd["total"]),
          f"${Decimal(s['near_duplicate_total']):,.2f} vs ${Decimal(nd['total']):,.2f}")
    check("near-duplicate amounts match planted", sorted(Decimal(a) for a in nd["amounts"]) ==
          sorted(Decimal(n["amount"]) for n in rep["near_duplicates"]))
    check("all planted near-duplicates are 2 days apart", all(n["days_apart"] == 2 for n in rep["near_duplicates"]))

    ph = truth["price_hikes"]
    check("price creep items == planted hikes", s["price_creep_items"] == len(ph),
          f"{s['price_creep_items']} vs {len(ph)}")
    exp_extra = sum((Decimal(h["extra"]) for h in ph), Decimal(0))
    check("price creep extra cost == planted", Decimal(s["price_creep_extra_cost"]) == exp_extra,
          f"${Decimal(s['price_creep_extra_cost']):,.2f} vs ${exp_extra:,.2f}")
    for h in ph:
        m = [e for e in rep["price_creep"] if Decimal(e["prior_price"]) == Decimal(h["prior"])
             and Decimal(e["new_price"]) == Decimal(h["new"])]
        check(f"hike {h['vendor']} / {h['item']}: {h['prior']} -> {h['new']}",
              len(m) == 1 and Decimal(m[0]["extra_cost"]) == Decimal(h["extra"]),
              (f"+{m[0]['pct_increase']}%, extra ${Decimal(m[0]['extra_cost']):,.2f}" if m else "not found"))

    print("\n--- false-positive checks ---")
    recurring = {("cloudledger software", Decimal("249.00")), ("deskflow saas", Decimal("1180.00")),
                 ("ironoak warehouse supply", Decimal("86.50")), ("blueline freight", Decimal("415.00"))}
    flagged = {(e["vendor"], Decimal(e["amount"])) for e in rep["exact_duplicates"]} | \
              {(n["vendor"], Decimal(n["amount"])) for n in rep["near_duplicates"]}
    hits = recurring & flagged
    check(f"0 false positives on {truth['recurring_series']} legitimate monthly recurring bills "
          f"({truth['recurring_rows']} rows, ~30 days apart)", not hits, f"hits: {sorted(hits)}" if hits else "0 hits")
    credits = {Decimal("250.00"), Decimal("1320.75"), Decimal("640.00"), Decimal("98.20")}
    chits = [f for f in flagged if f[1] in credits]
    neg = [e for e in rep["exact_duplicates"] if Decimal(e["amount"]) <= 0]
    check(f"0 false positives on {truth['credit_rows']} credit memos (incl. repeated identical credits)",
          not chits and not neg, f"hits: {chits}" if chits else "0 hits")
    drops = [e for e in rep["price_creep"] if Decimal(e["new_price"]) < Decimal(e["prior_price"])]
    drop_items = [e for e in rep["price_creep"] if e["item"] in ("poly mailer 10x13", "hvac filter set")]
    check("0 false positives on price drops (2 planted drop series)", not drops and not drop_items)
    small = [e for e in rep["price_creep"] if e["item"] == "forklift pm"]
    check("0 flags on sub-threshold increases (+3.0%, +1.8% planted, threshold 5%)", not small)

    print("\n--- robustness checks ---")
    rep2, _, out2 = run_audit("sample_vendor_export.csv", "stress_out_color", "--color")
    check("--color output contains ANSI codes", "\033[" in subprocess.run(
        [PY, "invoice_audit.py", "sample_vendor_export.csv", "--out-dir", "stress_out_color", "--color"],
        cwd=HERE, capture_output=True, text=True).stdout)
    check("--no-color output contains no ANSI codes", "\033[" not in out)
    wide, _, _ = run_audit("sample_vendor_export.csv", "stress_out_w10", "--dup-window-days", "40")
    wide_flagged = {(n["vendor"], Decimal(n["amount"])) for n in wide["near_duplicates"]}
    check("--dup-window-days 40 flags all 4 monthly recurring bills (window is configurable)",
          recurring <= wide_flagged,
          f"{wide['summary']['near_duplicate_pairs']} pairs vs {s['near_duplicate_pairs']} at 3 days")
    hi, _, _ = run_audit("sample_vendor_export.csv", "stress_out_t20", "--price-threshold", "20")
    check("--price-threshold 20 flags 0 hikes (largest planted hike is 14.30%)",
          hi["summary"]["price_creep_items"] == 0, f"{hi['summary']['price_creep_items']} items")

    print("\n--- timing (real wall clock, includes Python interpreter startup) ---")
    walls = []
    for i in range(5):
        r_, w_, _ = run_audit("sample_vendor_export.csv", "stress_out")
        walls.append(w_)
    internal = r_["summary"]["runtime_ms"]
    print(f"TIMING sample 1,207 rows: subprocess wall median {sorted(walls)[2]:.1f} ms "
          f"(min {min(walls):.1f}, max {max(walls):.1f}, n=5); tool-internal runtime {internal:.1f} ms")
    bwalls = []
    for i in range(5):
        rb, wb, _ = run_audit("bench_10k.csv", "stress_bench")
        bwalls.append(wb)
    bmed = sorted(bwalls)[2]
    bs = rb["summary"]
    print(f"TIMING bench_10k 10,000 rows: subprocess wall median {bmed:.1f} ms "
          f"(min {min(bwalls):.1f}, max {max(bwalls):.1f}, n=5); tool-internal runtime {bs['runtime_ms']:.1f} ms; "
          f"throughput {10000 / (bs['runtime_ms'] / 1000):,.0f} rows/s (internal)")
    check("10,000-row benchmark processed all rows", bs["rows_processed"] == 10000, f"{bs['rows_processed']}")

    n_ok = sum(results)
    print(f"\nRESULT: {n_ok}/{len(results)} checks passed")
    print("\n--- invoice_audit.py stdout (sample, --no-color) ---")
    print(out.rstrip())
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
