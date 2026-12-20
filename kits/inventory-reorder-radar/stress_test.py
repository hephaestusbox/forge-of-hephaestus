#!/usr/bin/env python3
"""stress_test.py - Independent verification suite for reorder_radar.py.

Checks reorder_radar.py against sample_truth.json (planted SYNTHETIC ground truth),
verifies PO quantity / cost math, MOQ & case-pack rounding, double-order prevention,
discontinued/on_hold exclusion, supplier draft consolidation, quarantine exact line
numbers & reasons, determinism, CLI flags, terminal layout bounds, and benchmarks
both sample_inventory.csv and the 5,000-row bench_5k.csv (median of 5 runs).
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
from decimal import Decimal

import reorder_radar

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "sample_inventory.csv")
TRUTH = os.path.join(HERE, "sample_truth.json")
BENCH = os.path.join(HERE, "bench_5k.csv")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
OUT_FILES = ("reorder_plan.csv", "overstock_watch.csv", "supplier_po_drafts.md", "quarantine.csv")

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
        [sys.executable, os.path.join(HERE, "reorder_radar.py")] + args,
        cwd=HERE, capture_output=True, text=True,
    )
    return p.returncode, p.stdout, p.stderr, (time.perf_counter() - t0) * 1000.0


def read_csv(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def D(x) -> Decimal:
    return Decimal(str(x))


def main() -> int:
    truth = read_json(TRUTH)
    sp = truth["special_skus"]
    out1 = os.path.join(HERE, "stress_out")
    out2 = os.path.join(HERE, "stress_out_rerun")
    out_c = os.path.join(HERE, "stress_out_color")
    out_abs = os.path.join(HERE, "stress_out_abs")
    out_conc = os.path.join(HERE, "stress_out_conc80")
    out_over = os.path.join(HERE, "stress_out_over120")
    out_b = os.path.join(HERE, "stress_bench")
    base_args = [SAMPLE, "--as-of", truth["as_of"]]

    print("== 1. CLI run vs planted ground truth (SYNTHETIC sample) ==")
    rc, stdout, stderr, _ = run_cli(base_args + ["--out-dir", out1, "--no-color"])
    check("CLI exit code 0", rc == 0, stderr)
    check("No ANSI codes with --no-color", "\x1b[" not in stdout)
    rep = read_json(os.path.join(out1, "inventory_report.json"))

    for k in ("rows_total", "rows_valid", "rows_active", "rows_discontinued", "rows_on_hold",
              "rows_excluded", "rows_quarantined"):
        check(f"{k} exact ({truth[k]})", rep[k] == truth[k], f"{rep[k]} != {truth[k]}")
    check(
        "zero rows silently dropped (valid + quarantined == total)",
        rep["rows_valid"] + rep["rows_quarantined"] == rep["rows_total"]
        and rep["rows_active"] + rep["rows_excluded"] == rep["rows_valid"],
    )
    for b in ("STOCKOUT_NOW", "ORDER_TODAY", "WATCH_14D", "OVERSTOCK_DEAD", "HEALTHY"):
        check(f"bucket {b} count exact ({truth['buckets'][b]})", rep["buckets"][b] == truth["buckets"][b],
              f"{rep['buckets'][b]} != {truth['buckets'][b]}")
    check("bucket counts sum to active rows", sum(rep["buckets"].values()) == rep["rows_active"])
    check("inbound_gap SKU set exact", rep["inbound_gap"]["skus"] == truth["inbound_gap_skus"],
          f"{rep['inbound_gap']['skus']} != {truth['inbound_gap_skus']}")
    check(f"reorder_plan_rows exact ({truth['reorder_plan_rows']})", rep["reorder_plan_rows"] == truth["reorder_plan_rows"])
    check("total recommended PO spend exact cents", rep["po_drafts"]["total_po_spend"] == truth["total_po_spend"],
          f"{rep['po_drafts']['total_po_spend']} != {truth['total_po_spend']}")
    check("PO spend by bucket exact cents", rep["po_spend_by_bucket"] == truth["po_spend_by_bucket"])
    check("consolidated supplier PO drafts count exact", rep["po_drafts"]["supplier_emails"] == truth["po_supplier_emails"])
    check("PO line count exact", rep["po_drafts"]["po_lines"] == len(truth["po_lines"]))
    check("supplier PO spend per supplier exact", {s["supplier"]: s["po_spend"] for s in rep["suppliers"]} == truth["supplier_spend"])
    check("supplier % of PO spend exact", {s["supplier"]: s["pct_of_po_spend"] for s in rep["suppliers"]} == truth["supplier_pct"])
    check(
        "supplier concentration >=35% alert exact",
        sorted(a["supplier"] for a in rep["supplier_concentration_alerts"]) == truth["concentration_suppliers"],
    )
    check("overstock trapped cash exact", rep["overstock_dead"]["trapped_cash"] == truth["overstock_trapped_cash"])
    check("dead-stock count exact", rep["overstock_dead"]["dead_stock"] == truth["dead_stock"])
    check("discontinued/on_hold trapped cash exact", rep["excluded_trapped_cash"]["trapped_cash"] == truth["excluded_trapped_cash"])
    check("discontinued/on_hold SKUs with stock exact", rep["excluded_trapped_cash"]["skus_with_stock"] == truth["excluded_with_stock"])

    print("\n== 2. Output files: plan, overstock, drafts, quarantine ==")
    plan = read_csv(os.path.join(out1, "reorder_plan.csv"))
    plan_by = {r["sku"]: r for r in plan}
    check("reorder_plan.csv SKU set == truth", sorted(plan_by) == truth["plan_skus"])
    check("reorder_plan.csv contains every STOCKOUT/ORDER/WATCH + INBOUND_GAP only",
          all(r["bucket"] in ("STOCKOUT_NOW", "ORDER_TODAY", "WATCH_14D") or "INBOUND_GAP" in r["flags"] for r in plan))
    ranks = [{"STOCKOUT_NOW": 0, "ORDER_TODAY": 1, "WATCH_14D": 2}.get(r["bucket"], 3) for r in plan]
    check("reorder_plan.csv sorted by urgency tier", ranks == sorted(ranks))
    check("reorder_plan.csv priority column sequential", [int(r["priority"]) for r in plan] == list(range(1, len(plan) + 1)))

    # exact Decimal recomputation of every plan row
    math_ok, pack_ok = True, True
    for r in plan:
        avail = D(r["on_hand"]) - D(r["allocated"])
        net = avail + D(r["on_order"])
        ads = D(r["avg_daily_sales"])
        lts = int(r["lead_time_days"]) + int(r["safety_days"])
        if avail != D(r["available"]) or net != D(r["net_position"]):
            math_ok = False
        if math.ceil(ads * lts) != int(r["reorder_point"]) or math.ceil(ads * (lts + 30)) != int(r["target_stock"]):
            math_ok = False
        if ads > 0 and abs(net / ads - D(r["days_of_supply"])) > D("0.005"):
            math_ok = False
        qty, pack, moq = int(r["suggested_order_qty"]), int(r["case_pack"]), int(r["moq"])
        if qty % pack != 0:
            pack_ok = False
        if r["in_po_draft"] == "yes" and qty < moq:
            pack_ok = False
        if D(qty) * D(r["unit_cost"]) != D(r["line_cost"]):
            math_ok = False
    check("every plan row: available/net/ROP/target/days-of-supply/line cost recomputed exactly", math_ok)
    check("every plan row: suggested qty is a case_pack multiple and >= MOQ when ordered", pack_ok)

    po_qty_ok = True
    for sku, t in truth["po_lines"].items():
        r = plan_by.get(sku)
        if r is None or int(r["suggested_order_qty"]) != t["order_qty"] or r["line_cost"] != t["line_cost"]:
            po_qty_ok = False
    check(f"all {len(truth['po_lines'])} PO lines: order qty & line cost match independent truth", po_qty_ok)

    over = read_csv(os.path.join(out1, "overstock_watch.csv"))
    check("overstock_watch.csv SKUs & order == trapped cash desc truth",
          [r["sku"] for r in over] == truth["overstock_skus_by_trapped_desc"])
    tv = [D(r["trapped_cash"]) for r in over]
    check("overstock_watch.csv trapped cash descending", tv == sorted(tv, reverse=True))
    check("overstock_watch.csv sum == report trapped cash", f"{sum(tv, D(0)):.2f}" == truth["overstock_trapped_cash"])

    with open(os.path.join(out1, "supplier_po_drafts.md"), "r", encoding="utf-8") as fh:
        drafts = fh.read()
    sections = re.split(r"^## \d+\. ", drafts, flags=re.MULTILINE)[1:]
    check("draft sections == one per PO supplier", len(sections) == truth["po_supplier_emails"], f"{len(sections)}")
    sec_by = {s.split("\n", 1)[0].strip(): s for s in sections}
    check("draft suppliers == truth PO suppliers", sorted(sec_by) == truth["po_suppliers"])
    line_ok = True
    for sku, t in truth["po_lines"].items():
        sec = sec_by.get(t["supplier"], "")
        m = re.search(rf"^\s+{re.escape(sku)}\s+.*?\s(\d+)\s+\$", sec, re.MULTILINE)
        if not m or int(m.group(1)) != t["order_qty"]:
            line_ok = False
    check("every PO SKU appears in its own supplier draft with the truth order qty", line_ok)
    excl = truth["excluded_skus"]
    check("zero discontinued/on_hold SKUs leak into supplier_po_drafts.md", all(s not in drafts for s in excl))
    check("zero discontinued/on_hold SKUs leak into reorder_plan.csv", all(s not in plan_by for s in excl))
    non_po = [r["sku"] for r in plan if r["in_po_draft"] == "no"]
    check("WATCH / inbound-gap-only SKUs are not drafted as PO lines",
          all(not re.search(rf"^\s+{re.escape(s)}\s", drafts, re.MULTILINE) for s in non_po))
    check("missing supplier email shows [MISSING EMAIL - look up before sending]",
          all("[MISSING EMAIL - look up before sending]" in sec_by.get(s, "") for s in truth["missing_email_po_suppliers"])
          and len(truth["missing_email_po_suppliers"]) >= 1)
    totals_ok = True
    for s, v in truth["supplier_spend"].items():
        if f"${D(v):,.2f}" not in sec_by.get(s, ""):
            totals_ok = False
    check("each supplier draft shows its exact estimated PO total", totals_ok)

    quar = read_csv(os.path.join(out1, "quarantine.csv"))
    got_q = [{"line_number": int(r["line_number"]), "reason": r["reason"]} for r in quar]
    check(f"quarantine exact line numbers & reasons ({len(truth['quarantine'])} rows)", got_q == truth["quarantine"],
          f"{got_q} != {truth['quarantine']}")
    required = {"column_count_mismatch", "missing_sku", "duplicate_sku", "missing_supplier", "unknown_status",
                "non_usd_currency", "negative_quantity", "allocated_exceeds_on_hand", "invalid_lead_or_safety_days",
                "invalid_pack_or_moq", "non_numeric_or_invalid_cost"}
    check("all 11 quarantine reason codes exercised", required <= {q["reason"] for q in got_q})

    print("\n== 3. Planted boundary & special cases ==")
    def bucket_of(key):
        return plan_by.get(sp[key], {}).get("bucket")
    check("available == 0 (fully allocated) -> STOCKOUT_NOW", bucket_of("stockout_zero_available") == "STOCKOUT_NOW")
    check("stockout with inbound still STOCKOUT_NOW and flagged INBOUND_GAP",
          bucket_of("stockout_with_inbound") == "STOCKOUT_NOW" and "INBOUND_GAP" in plan_by[sp["stockout_with_inbound"]]["flags"])
    check("net_position == reorder_point -> ORDER_TODAY (boundary)", bucket_of("order_today_net_eq_rop") == "ORDER_TODAY")
    check("on_order prevents double-ordering (available low, net above ROP) -> not in plan",
          sp["double_order_prevented"] not in plan_by)
    check("INBOUND_GAP on otherwise HEALTHY SKU listed in plan, not drafted",
          bucket_of("inbound_gap_healthy") == "HEALTHY" and plan_by[sp["inbound_gap_healthy"]]["in_po_draft"] == "no")
    check("INBOUND_GAP on WATCH_14D SKU flagged", "INBOUND_GAP" in plan_by.get(sp["inbound_gap_watch"], {}).get("flags", ""))
    check("available days == lead time -> no INBOUND_GAP", sp["inbound_no_gap_boundary"] not in plan_by)
    check("days_of_supply == lead+safety+14 -> WATCH_14D (boundary)", bucket_of("watch_boundary_eq") == "WATCH_14D")
    check("days_of_supply just above watch limit -> not in plan", sp["watch_boundary_above"] not in plan_by)
    over_by = {r["sku"]: r for r in over}
    check("days_of_supply == 180 -> OVERSTOCK (boundary)", over_by.get(sp["overstock_boundary_eq"], {}).get("reason") == "OVERSTOCK")
    check("days_of_supply just below 180 -> not overstock", sp["overstock_boundary_below"] not in over_by)
    check("zero velocity with stock -> DEAD_STOCK (no divide-by-zero)", over_by.get(sp["dead_stock"], {}).get("reason") == "DEAD_STOCK")
    m = plan_by.get(sp["moq_round_up_pack_order"])
    check("MOQ 25 not multiple of case_pack 12 -> order qty 36", m is not None and m["suggested_order_qty"] == "36",
          str(m))
    c = plan_by.get(sp["case_pack_round"])
    check("raw need 49 with case_pack 24 -> order qty 72", c is not None and c["suggested_order_qty"] == "72", str(c))
    f = plan_by.get(sp["fractional_qty"])
    check("fractional quantities kept exact (available 16.25)", f is not None and f["available"] == "16.25", str(f))
    bl = plan_by.get(sp["blank_optionals"])
    check("blank allocated/on_order/safety/moq/case_pack default to 0/0/0/1/1",
          bl is not None and bl["allocated"] == "0" and bl["on_order"] == "0" and bl["safety_days"] == "0"
          and bl["moq"] == "1" and bl["case_pack"] == "1", str(bl))

    print("\n== 4. Unit checks, determinism, CLI flags, layout ==")
    check("round_up_to_pack 49/24 -> 72", reorder_radar.round_up_to_pack(D(49), 24) == 72)
    check("round_up_to_pack 48/24 -> 48", reorder_radar.round_up_to_pack(D(48), 24) == 48)
    check("round_up_to_pack 25/12 -> 36", reorder_radar.round_up_to_pack(D(25), 12) == 36)
    check("parse_cost $1,234.56", reorder_radar.parse_cost("$1,234.56")[0] == D("1234.56"))
    check("parse_cost rejects 0 and negatives", reorder_radar.parse_cost("0")[0] is None and reorder_radar.parse_cost("-3")[0] is None)
    check("currency EUR / £ detected as non-USD", reorder_radar.currency_is_non_usd("EUR", "4") and reorder_radar.currency_is_non_usd("USD", "£4"))
    check("status 'On Hold' normalizes to on_hold", reorder_radar.norm_status("On Hold") == "on_hold")

    rc2, _, _, _ = run_cli(base_args + ["--out-dir", out2, "--no-color"])
    det_ok = rc2 == 0
    for fname in OUT_FILES:
        with open(os.path.join(out1, fname), "rb") as f1, open(os.path.join(out2, fname), "rb") as f2:
            if f1.read() != f2.read():
                det_ok = False
    check("deterministic byte-identical CSV/Markdown outputs on rerun", det_ok)

    rc_c, stdout_c, _, _ = run_cli(base_args + ["--out-dir", out_c, "--color"])
    check("--color emits ANSI escapes", rc_c == 0 and "\x1b[" in stdout_c)
    rc_a, stdout_a, _, _ = run_cli(base_args + ["--out-dir", out_abs, "--no-color"])
    check("absolute --out-dir shown as basename only", rc_a == 0 and HERE not in stdout_a and "stress_out_abs/supplier_po_drafts.md" in stdout_a)

    rc_k, _, _, _ = run_cli(base_args + ["--out-dir", out_conc, "--supplier-conc-pct", "80", "--no-color"])
    rep_k = read_json(os.path.join(out_conc, "inventory_report.json"))
    check("--supplier-conc-pct 80 clears the 72% concentration alert", rc_k == 0 and rep_k["supplier_concentration_alerts"] == [])
    rc_o, _, _, _ = run_cli(base_args + ["--out-dir", out_over, "--overstock-days", "120", "--no-color"])
    rep_o = read_json(os.path.join(out_over, "inventory_report.json"))
    check("--overstock-days 120 flags more overstock than 180", rc_o == 0 and rep_o["buckets"]["OVERSTOCK_DEAD"] > rep["buckets"]["OVERSTOCK_DEAD"])

    check("invalid --as-of exits 2", run_cli([SAMPLE, "--as-of", "not-a-date", "--out-dir", out1])[0] == 2)
    check("invalid --supplier-conc-pct exits 2", run_cli(base_args + ["--supplier-conc-pct", "150", "--out-dir", out1])[0] == 2)
    check("missing input file exits 2", run_cli(["does_not_exist.csv", "--out-dir", out1])[0] == 2)

    plain = stdout.rstrip("\n").split("\n")
    max_cols = max(len(l) for l in plain)
    check(f"terminal fits demo window ({len(plain)} lines x {max_cols} cols <= 26 x 86)",
          len(plain) <= 26 and max_cols <= 86, f"{len(plain)} lines x {max_cols} cols")
    color_plain = [ANSI_RE.sub("", l) for l in stdout_c.rstrip("\n").split("\n")]
    check("colored terminal output same visible width bounds", max(len(l) for l in color_plain) <= 86)

    print("\n== 5. Timings (median of 5) & 5,000-row benchmark ==")
    s_walls, s_ints = [], []
    for _ in range(5):
        _, _, _, w = run_cli(base_args + ["--out-dir", out1, "--no-color"])
        s_ints.append(read_json(os.path.join(out1, "inventory_report.json"))["runtime_ms"])
        s_walls.append(w)
    b_walls, b_ints = [], []
    bench_rep = None
    for _ in range(5):
        rc_b, _, _, w = run_cli([BENCH, "--as-of", truth["as_of"], "--out-dir", out_b, "--no-color"])
        bench_rep = read_json(os.path.join(out_b, "inventory_report.json"))
        b_ints.append(bench_rep["runtime_ms"])
        b_walls.append(w)
    check(
        "bench_5k processes all 5,000 rows with zero dropped",
        rc_b == 0 and bench_rep["rows_total"] == 5000
        and bench_rep["rows_valid"] + bench_rep["rows_quarantined"] == 5000,
    )
    s_wall_med, s_int_med = statistics.median(s_walls), statistics.median(s_ints)
    b_wall_med, b_int_med = statistics.median(b_walls), statistics.median(b_ints)
    print(f"TIMING sample_{truth['rows_total']}: wall {s_wall_med:.1f} ms | internal {s_int_med:.1f} ms")
    print(f"TIMING bench_5000: wall {b_wall_med:.1f} ms | internal {b_int_med:.1f} ms ({int(5000 / (b_int_med / 1000.0)):,} rows/s internal)")
    print(f"BENCH_SUMMARY: total={bench_rep['rows_total']} valid={bench_rep['rows_valid']} active={bench_rep['rows_active']} "
          f"excluded={bench_rep['rows_excluded']} quarantined={bench_rep['rows_quarantined']} buckets={bench_rep['buckets']}")
    print("\n== Sample CLI stdout (--no-color) ==")
    print(stdout.rstrip("\n"))
    print(f"\nSUMMARY: {passed}/{passed + failed} checks passed.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
