#!/usr/bin/env python3
"""gap_test.py - honest boundary tests for invoice_audit.py.

Cases that deterministic vendor + amount + date rules do not fully handle.
For each case the script prints what the tool actually reported and whether the
expected boundary showed up. Nothing here is "fixed" in the tool.
SYNTHETIC test data only.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = "date,vendor,invoice_id,category,item,quantity,unit_price,amount\n"

CASES = {
    "gap_a_vendor_typo": (
        "(a) vendor typo: 'Acme Packaging LLC' vs 'Acmee Packaging LLC', same day, same amount",
        HEADER +
        "2026-10-05,Acme Packaging LLC,INV-9001,packaging,Corrugated Box 12x12,500,0.84,$420.00\n"
        "10/05/2026,Acmee Packaging LLC,INV-9002,packaging,Corrugated Box 12x12,500,0.84,$420.00\n"
        # control: same duplicate shape, vendor spelled consistently (different case/suffix)
        "2026-10-09,Northwind Box Co.,INV-9003,packaging,Stretch Wrap Roll,10,18.50,$185.00\n"
        "\"Oct 09, 2026\",NORTHWIND BOX CO,INV-9004,packaging,Stretch Wrap Roll,10,18.50,$185.00\n",
    ),
    "gap_b_split_invoice": (
        "(b) split invoice: one $1,200.00 bill entered as two $600.00 charges on the same day",
        HEADER +
        "2026-10-12,Summit Logistics LLC,INV-9101,freight,Pallet Freight,1,600.00,$600.00\n"
        "2026-10-12,summit logistics,INV-9102,freight,Pallet Freight,1,600.00,$600.00\n",
    ),
    "gap_b2_split_invoice_unequal": (
        "(b2) extra probe: one $1,200.00 bill split unequally into $700.00 + $500.00, same day",
        HEADER +
        "2026-10-12,Summit Logistics LLC,INV-9201,freight,Pallet Freight,1,700.00,$700.00\n"
        "2026-10-12,summit logistics,INV-9202,freight,Pallet Freight,1,500.00,$500.00\n",
    ),
    "gap_b3_original_plus_split": (
        "(b3) extra probe: original $1,200.00 charge plus the same bill re-entered as two $600.00 charges next day",
        HEADER +
        "2026-10-12,Summit Logistics LLC,INV-9301,freight,Pallet Freight,1,1200.00,\"$1,200.00\"\n"
        "2026-10-13,Summit Logistics LLC,INV-9302,freight,Pallet Freight,1,600.00,$600.00\n"
        "2026-10-13,Summit Logistics LLC,INV-9303,freight,Pallet Freight,1,600.00,$600.00\n",
    ),
}


def audit(name, body):
    path = os.path.join(HERE, name + ".csv")
    with open(path, "w") as fh:
        fh.write(body)
    out_dir = name + "_out"
    p = subprocess.run([sys.executable, "invoice_audit.py", path, "--out-dir", out_dir, "--no-color"],
                       cwd=HERE, capture_output=True, text=True)
    with open(os.path.join(HERE, out_dir, "audit_report.json")) as fh:
        return p.stdout, json.load(fh)


def main():
    print("invoice_audit.py gap test - SYNTHETIC test data")
    verdicts = {}
    for name, (desc, body) in CASES.items():
        out, rep = audit(name, body)
        s = rep["summary"]
        print(f"\n=== {desc}")
        print(out.rstrip())
        print("  exact_duplicates:", json.dumps(rep["exact_duplicates"]))
        print("  near_duplicates:", json.dumps(rep["near_duplicates"]))
        if name == "gap_a_vendor_typo":
            typo = any(g["vendor"].startswith("acme") for g in rep["exact_duplicates"])
            control = any(g["vendor"] == "northwind box" for g in rep["exact_duplicates"])
            print(f"  control pair (vendor spelled consistently) caught: {control}")
            print(f"  typo pair caught as duplicate: {typo}")
            verdicts[name] = (not typo) and control and s["quarantined_rows"] == 0
            print("  RESULT:", "GAP CONFIRMED - typo pair slipped through undetected" if verdicts[name]
                  else "unexpected outcome")
        elif name == "gap_b_split_invoice":
            flagged = s["exact_duplicate_charges"] > 0 or s["near_duplicate_pairs"] > 0
            verdicts[name] = not flagged
            print("  RESULT:", "slipped through undetected" if not flagged else
                  f"DID NOT SLIP THROUGH - the two $600.00 halves were flagged as exact duplicates "
                  f"({s['exact_duplicate_charges']} charge, ${s['exact_duplicate_total']}). "
                  "The tool cannot tell a legitimate equal split from a double charge; a reviewer must check.")
        elif name == "gap_b2_split_invoice_unequal":
            flagged = s["exact_duplicate_charges"] > 0 or s["near_duplicate_pairs"] > 0
            verdicts[name] = not flagged
            print("  RESULT:", "GAP CONFIRMED - unequal split slipped through undetected" if not flagged
                  else "flagged")
        else:
            links_original = any(g["amount"].startswith("1200") for g in rep["exact_duplicates"])
            halves = any(g["amount"].startswith("600") for g in rep["exact_duplicates"])
            verdicts[name] = (not links_original) and halves
            print(f"  original $1,200.00 linked to the split halves: {links_original}; "
                  f"two $600.00 halves flagged as duplicates of each other: {halves}")
            print("  RESULT:", "GAP CONFIRMED - the $1,200.00 original is never linked to its $600 + $600 re-billing; "
                  "only the two equal halves are flagged" if verdicts[name] else "unexpected outcome")
    print("\nGAP SUMMARY:")
    for k, v in verdicts.items():
        print(f"  {k}: {'gap confirmed' if v else 'gap NOT confirmed as described'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
