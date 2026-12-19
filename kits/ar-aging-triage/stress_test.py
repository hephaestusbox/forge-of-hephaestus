#!/usr/bin/env python3
"""stress_test.py - Independent verification suite for ar_triage.py.

Checks ar_triage.py against sample_truth.json (44 assertions), verifies deterministic
outputs, tests CLI flags and error handling, checks terminal layout bounds, and
benchmarks both the 220-row sample and 5,000-row bench_5k.csv (median of 5 runs).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys
import time
from decimal import Decimal

import ar_triage

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "sample_ar.csv")
TRUTH = os.path.join(HERE, "sample_truth.json")
BENCH = os.path.join(HERE, "bench_5k.csv")
ANSI_RE = re.compile(r"\033\[[0-9;]*m")

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name} :: {detail}")


def run_cli(args: list[str]) -> tuple[int, str, str, float]:
    t0 = time.perf_counter()
    p = subprocess.run(
        [sys.executable, os.path.join(HERE, "ar_triage.py")] + args,
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    return p.returncode, p.stdout, p.stderr, (time.perf_counter() - t0) * 1000.0


def main() -> int:
    with open(TRUTH, "r", encoding="utf-8") as fh:
        truth = json.load(fh)

    out1 = os.path.join(HERE, "stress_out")
    out2 = os.path.join(HERE, "stress_out_rerun")
    out_c = os.path.join(HERE, "stress_out_color")
    out_conc = os.path.join(HERE, "stress_out_conc10")
    out_b = os.path.join(HERE, "stress_bench")

    print("== 1. CLI run vs planted ground truth ==")
    rc, stdout, stderr, _ = run_cli([SAMPLE, "--as-of", truth["as_of"], "--out-dir", out1, "--no-color"])
    check("CLI exit code 0", rc == 0, stderr)
    check("No ANSI codes with --no-color", "\033[" not in stdout)

    with open(os.path.join(out1, "ar_report.json"), "r", encoding="utf-8") as fh:
        rep = json.load(fh)

    check("rows_total exact", rep["rows_total"] == truth["rows_total"], f"{rep['rows_total']} != {truth['rows_total']}")
    check("rows_active_open exact", rep["rows_active_open"] == truth["rows_active_open"], f"{rep['rows_active_open']} != {truth['rows_active_open']}")
    check("rows_disputed exact", rep["rows_disputed"] == truth["rows_disputed"])
    check("rows_paid exact", rep["rows_paid"] == truth["rows_paid"])
    check("rows_void exact", rep["rows_void"] == truth["rows_void"])
    check("rows_quarantined exact", rep["rows_quarantined"] == truth["rows_quarantined"])
    check(
        "zero rows silently dropped",
        rep["rows_active_open"] + rep["rows_disputed"] + rep["rows_paid"] + rep["rows_void"] + rep["rows_quarantined"]
        == rep["rows_total"],
    )

    for b in ("CURRENT", "1-30d", "31-60d", "61-90d", "90+d"):
        check(
            f"bucket {b} count & exact cents",
            rep["buckets"][b] == truth["buckets"][b],
            f"{rep['buckets'][b]} != {truth['buckets'][b]}",
        )

    check("total_open_ar exact", rep["total_open_ar"] == truth["total_open_ar"])
    check("total_overdue_ar exact", rep["total_overdue_ar"] == truth["total_overdue_ar"])
    check("overdue_count exact", rep["overdue_count"] == truth["overdue_count"])
    check("disputed_total exact", rep["disputed_total"] == truth["disputed_total"])
    check("broken_promises exact", rep["broken_promises"] == truth["broken_promises"])
    check("active_promises_held exact", rep["active_promises_held"] == truth["active_promises_held"])
    check(
        "concentration_alerts match truth",
        sorted(c["customer"] for c in rep["concentration_alerts"]) == truth["concentration_customers"],
    )
    check(
        "consolidated_drafts counts match truth",
        rep["consolidated_drafts"]["customer_emails"] == truth["dunning_customer_emails"]
        and rep["consolidated_drafts"]["invoices_covered"] == truth["dunning_invoices"],
        f"{rep['consolidated_drafts']} vs {truth['dunning_customer_emails']}/{truth['dunning_invoices']}",
    )

    print("\n== 2. Quarantine, Queue, Aging CSV, and Drafts integrity ==")
    with open(os.path.join(out1, "quarantine.csv"), "r", encoding="utf-8") as fh:
        q_rows = list(csv.DictReader(fh))
    got_q = [{"line_number": int(r["line_number"]), "reason": r["reason"]} for r in q_rows]
    check("quarantine exact line numbers & reasons", got_q == truth["quarantine"], f"{got_q} != {truth['quarantine']}")

    with open(os.path.join(out1, "aging_summary.csv"), "r", encoding="utf-8") as fh:
        aging_rows = list(csv.DictReader(fh))
    aging_sum = sum((Decimal(r["total_due"]) for r in aging_rows), Decimal("0.00"))
    check("aging_summary.csv sum == total_open_ar", f"{aging_sum:.2f}" == truth["total_open_ar"])

    # Verify sort order of aging_summary.csv (overdue_due desc)
    overdue_vals = [Decimal(r["overdue_due"]) for r in aging_rows]
    check("aging_summary.csv sorted by overdue_due desc", overdue_vals == sorted(overdue_vals, reverse=True))

    with open(os.path.join(out1, "collections_queue.csv"), "r", encoding="utf-8") as fh:
        q_invs = list(csv.DictReader(fh))
    tier_ranks = [ar_triage.TIER_ORDER[r["action_tier"]] for r in q_invs]
    check("collections_queue.csv sorted by action_tier priority", tier_ranks == sorted(tier_ranks))
    check(
        "collections_queue.csv count == overdue + disputed",
        len(q_invs) == truth["overdue_count"] + truth["rows_disputed"],
        f"{len(q_invs)} != {truth['overdue_count'] + truth['rows_disputed']}",
    )

    with open(os.path.join(out1, "followup_drafts.md"), "r", encoding="utf-8") as fh:
        drafts_md = fh.read()
    disputed_ids = [r["invoice_id"] for r in q_invs if r["action_tier"] == "HOLD_DISPUTED"]
    promised_ids = [r["invoice_id"] for r in q_invs if r["action_tier"] == "WAIT_PROMISED"]
    broken_ids = [r["invoice_id"] for r in q_invs if r["action_tier"] == "ESCALATE_BROKEN_PROMISE"]
    check("zero disputed invoices appear in followup_drafts.md", all(i not in drafts_md for i in disputed_ids))
    check("zero active-promise invoices appear in followup_drafts.md", all(i not in drafts_md for i in promised_ids))
    check("all broken-promise invoices appear in followup_drafts.md", all(i in drafts_md for i in broken_ids))
    check(
        "draft headings count == consolidated customer emails",
        len(re.findall(r"^## \d+\.", drafts_md, re.MULTILINE)) == truth["dunning_customer_emails"],
    )

    print("\n== 3. Unit checks on parsers & CLI flags ==")
    check("parse_money $1,234.56", ar_triage.parse_money("$1,234.56")[0] == Decimal("1234.56"))
    check("parse_money USD 99.5", ar_triage.parse_money("USD 99.5")[0] == Decimal("99.50"))
    check("parse_money ($500.00) negative", ar_triage.parse_money("($500.00)")[0] == Decimal("-500.00"))
    check("parse_money rejects EUR", ar_triage.parse_money("EUR 500")[1] is not None)
    check("parse_terms Net 30 -> 30", ar_triage.parse_terms("Net 30") == 30)
    check("parse_terms Due on receipt -> 0", ar_triage.parse_terms("Due on receipt") == 0)
    check("parse_terms N45 -> 45", ar_triage.parse_terms("N45") == 45)
    check(
        "5 date formats parse to same date",
        len({ar_triage.parse_date(s)[0] for s in ("2026-11-15", "11/15/2026", "2026/11/15", "Nov 15, 2026", "15-Nov-2026")}) == 1,
    )

    # Deterministic rerun byte-identity on CSVs + Markdown
    rc2, _, _, _ = run_cli([SAMPLE, "--as-of", truth["as_of"], "--out-dir", out2, "--no-color"])
    check("rerun exit code 0", rc2 == 0)
    det_ok = True
    for fname in ("aging_summary.csv", "collections_queue.csv", "followup_drafts.md", "quarantine.csv"):
        with open(os.path.join(out1, fname), "rb") as f1, open(os.path.join(out2, fname), "rb") as f2:
            if f1.read() != f2.read():
                det_ok = False
    check("deterministic byte-identical CSVs & drafts on rerun", det_ok)

    # Color flag & --concentration-pct flag & bad args
    rc_c, stdout_c, _, _ = run_cli([SAMPLE, "--as-of", truth["as_of"], "--out-dir", out_c, "--color"])
    check("--color emits ANSI escapes", rc_c == 0 and "\033[" in stdout_c)

    rc_conc, _, _, _ = run_cli([SAMPLE, "--as-of", truth["as_of"], "--out-dir", out_conc, "--concentration-pct", "7", "--no-color"])
    with open(os.path.join(out_conc, "ar_report.json"), "r", encoding="utf-8") as fh:
        rep_conc = json.load(fh)
    check("--concentration-pct 7 flags more accounts than 20%", rc_conc == 0 and len(rep_conc["concentration_alerts"]) >= 2)

    rc_bad, _, _, _ = run_cli([SAMPLE, "--as-of", "not-a-date", "--out-dir", out1])
    check("invalid --as-of exits with code 2", rc_bad == 2)

    rc_bad2, _, _, _ = run_cli([SAMPLE, "--concentration-pct", "150", "--out-dir", out1])
    check("invalid --concentration-pct exits with code 2", rc_bad2 == 2)

    # Terminal dimensions
    plain_lines = stdout.rstrip("\n").split("\n")
    max_cols = max(len(l) for l in plain_lines)
    check(
        f"terminal fits demo window ({len(plain_lines)} lines x {max_cols} cols <= 24 x 86)",
        len(plain_lines) <= 24 and max_cols <= 86,
        f"{len(plain_lines)} lines x {max_cols} cols",
    )

    print("\n== 4. Timings (median of 5) & 5,000-row benchmark ==")
    s_walls, s_ints = [], []
    for _ in range(5):
        _, _, _, w = run_cli([SAMPLE, "--as-of", truth["as_of"], "--out-dir", out1, "--no-color"])
        with open(os.path.join(out1, "ar_report.json"), "r", encoding="utf-8") as fh:
            s_ints.append(json.load(fh)["runtime_ms"])
        s_walls.append(w)

    b_walls, b_ints = [], []
    bench_rep = None
    for _ in range(5):
        rc_b, _, _, w = run_cli([BENCH, "--as-of", truth["as_of"], "--out-dir", out_b, "--no-color"])
        with open(os.path.join(out_b, "ar_report.json"), "r", encoding="utf-8") as fh:
            bench_rep = json.load(fh)
            b_ints.append(bench_rep["runtime_ms"])
        b_walls.append(w)

    check(
        "bench_5k processes all 5,000 rows with zero dropped",
        bench_rep is not None
        and bench_rep["rows_total"] == 5000
        and (
            bench_rep["rows_active_open"]
            + bench_rep["rows_disputed"]
            + bench_rep["rows_paid"]
            + bench_rep["rows_void"]
            + bench_rep["rows_quarantined"]
            == 5000
        ),
    )

    s_wall_med, s_int_med = statistics.median(s_walls), statistics.median(s_ints)
    b_wall_med, b_int_med = statistics.median(b_walls), statistics.median(b_ints)
    rows_per_sec = int(5000 / (b_int_med / 1000.0))

    print(f"TIMING sample_220: wall {s_wall_med:.1f} ms | internal {s_int_med:.1f} ms")
    print(f"TIMING bench_5000: wall {b_wall_med:.1f} ms | internal {b_int_med:.1f} ms ({rows_per_sec:,} rows/s internal)")
    print(f"BENCH_SUMMARY: total={bench_rep['rows_total']} open={bench_rep['rows_active_open']} disputed={bench_rep['rows_disputed']} paid={bench_rep['rows_paid']} quarantined={bench_rep['rows_quarantined']}")
    print("\n== Sample CLI stdout (--no-color) ==")
    print(stdout.rstrip("\n"))
    print(f"\nSUMMARY: {passed}/{passed + failed} checks passed.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
