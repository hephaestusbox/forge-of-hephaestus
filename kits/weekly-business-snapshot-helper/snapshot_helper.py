#!/usr/bin/env python3
"""Weekly Business Snapshot & Receipt Sorter ($0, read-only / draft-only).

Usage: python3 snapshot_helper.py [sample_week.json] [out_dir]
Reads a local JSON file and writes a summary and drafts. Never sends anything.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

UNCATEGORIZED = "Uncategorized — Owner Review"
CATEGORIES = [
    "Materials & Supplies", "Fuel & Vehicle", "Equipment & Tools",
    "Software & Admin", "Marketing", "Meals",
]
# Owner-approved vendors. Unknown vendors are never guessed from their names or notes.
APPROVED_VENDORS = {
    "home depot": "Materials & Supplies",
    "lowe's": "Materials & Supplies",
    "shell": "Fuel & Vehicle",
    "chevron": "Fuel & Vehicle",
    "harbor freight": "Equipment & Tools",
    "google workspace": "Software & Admin",
    "quickbooks": "Software & Admin",
    "facebook ads": "Marketing",
    "vistaprint": "Marketing",
    "subway": "Meals",
}
# Optional detail for approved general stores only.
STORE_VENDORS = {"home depot", "lowe's"}
STORE_KEYWORDS = {
    "Materials & Supplies": ["mulch", "soil", "shrubs", "plants", "sod", "fertilizer"],
    "Fuel & Vehicle": ["gas", "fuel", "diesel"],
    "Equipment & Tools": ["tool", "tools", "trimmer", "mower", "shovel"],
}
NEGATIVE_REVIEW = [
    "bad", "terrible", "awful", "rude", "late", "damaged", "damage", "mess",
    "disappointed", "disappointing", "refund", "never", "poor", "overcharged",
    "complaint", "broken", "unhappy", "worst", "not",
]
PERSONAL_WORDS = ["personal", "non-business", "nonbusiness", "birthday gift", "family groceries"]


def norm(value) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).replace("’", "'")
    return re.sub(r"\s+", " ", text).strip().casefold()


def has_phrase(text: str, phrase: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", norm(text)) is not None


def any_phrase(text: str, phrases: list[str]) -> list[str]:
    return [p for p in phrases if has_phrase(text, p)]


def cents(value) -> int:
    """Convert a money value to exact integer cents; reject unclear or fractional-cent values."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"Invalid money amount: {value!r}")
    if not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"Invalid money amount: {value!r}")
    s = str(value).strip()
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()
    if s.startswith("-"):
        if negative:
            raise ValueError(f"Invalid money amount: {value!r}")
        negative = True
        s = s[1:].strip()
    if s.startswith("$"):
        s = s[1:].strip()
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", s):
        raise ValueError(f"Invalid money amount: {value!r}")
    n = int(Decimal(s.replace(",", "")) * 100)
    return -n if negative else n


def money(n: int) -> str:
    sign = "-" if n < 0 else ""
    n = abs(n)
    return f"{sign}${n // 100:,}.{n % 100:02d}"


def decimal_money(n: int) -> str:
    sign = "-" if n < 0 else ""
    n = abs(n)
    return f"{sign}{n // 100}.{n % 100:02d}"


def day(value) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"Invalid date (use YYYY-MM-DD): {value!r}")
    return date.fromisoformat(value)


def first_name(name: str) -> str:
    parts = str(name or "").split()
    return parts[0] if parts else "there"


def categorize(vendor: str, description: str) -> str:
    v = norm(vendor)
    if v not in APPROVED_VENDORS:
        return UNCATEGORIZED
    if v in STORE_VENDORS:
        found = {cat for cat, words in STORE_KEYWORDS.items() if any_phrase(description, words)}
        if len(found) > 1:
            return UNCATEGORIZED
        if len(found) == 1:
            return next(iter(found))
    return APPROVED_VENDORS[v]


def personal_marker(e: dict) -> bool:
    value = e.get("personal", False)
    if value is None or isinstance(value, bool):
        return value is True
    if isinstance(value, str):
        v = norm(value)
        if v in {"true", "yes", "y", "1"}:
            return True
        if v in {"false", "no", "n", "0", ""}:
            return False
    raise ValueError(f"Unclear personal marker for {e.get('id')}: {value!r}. Use true or false.")


def is_personal(e: dict) -> bool:
    return personal_marker(e) or bool(any_phrase(e.get("description", ""), PERSONAL_WORDS))


def build_snapshot(data: dict) -> dict:
    biz = data["business"]
    start, end = day(data["week_start"]), day(data["as_of"])
    if start > end:
        raise ValueError("week_start is after as_of")
    expenses = data.get("expenses", [])
    jobs = data.get("jobs", [])
    activity = data.get("activity", [])
    reviews = data.get("reviews", [])
    for name, rows in [("expenses", expenses), ("jobs", jobs), ("activity", activity), ("reviews", reviews)]:
        if not isinstance(rows, list):
            raise ValueError(f"{name} must be a list")
        ids = [r["id"] for r in rows]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Repeated record id in {name}")

    flagged = []
    drafts = []

    def flag(record_id, kind, reason):
        flagged.append({"id": record_id, "kind": kind, "reason": reason})

    def add_draft(record_id, kind, recipient, contact, text):
        drafts.append({"id": record_id, "kind": kind, "recipient": recipient, "contact": contact,
                       "text": text, "status": "READY_FOR_HUMAN_OK", "sent": False})

    def in_week(row):
        return start <= day(row["date"]) <= end

    skipped = []
    originals = {e["id"]: e for e in expenses}
    sorted_receipts = []
    seen = {}
    refunded = {}
    cats = {c: 0 for c in CATEGORIES + [UNCATEGORIZED]}
    gross_expenses = refunds = personal_total = duplicate_total = 0

    # Find duplicates first so a refund is handled the same way regardless of row order.
    first_seen = {}
    duplicate_ids = {}
    for e in expenses:
        if in_week(e):
            v = norm(e.get("vendor", ""))
            k = (v, cents(e["amount"]), e["date"])
            if v:
                if k in first_seen:
                    duplicate_ids[e["id"]] = first_seen[k]
                else:
                    first_seen[k] = e["id"]

    for e in expenses:
        if not in_week(e):
            skipped.append({"id": e["id"], "type": "expense", "reason": "Outside this week"})
            continue
        amount = cents(e["amount"])
        vendor = norm(e.get("vendor", ""))
        row = {
            "id": e["id"], "date": e["date"], "vendor": " ".join(str(e.get("vendor") or "").split()),
            "description": str(e.get("description") or "").strip(),
            "amount": decimal_money(amount), "has_receipt": e.get("has_receipt") is True,
            "type": "refund" if amount < 0 else "expense",
            "category": UNCATEGORIZED, "disposition": "included", "duplicate_of": None,
        }
        category = categorize(vendor, row["description"])
        personal = is_personal(e)
        refund_problem = None

        if amount < 0 and e.get("refund_of"):
            original = originals.get(e["refund_of"])
            if original is None:
                refund_problem = "Refund refers to a purchase that is not in this file"
            elif cents(original["amount"]) <= 0 or norm(original.get("vendor")) != vendor:
                refund_problem = "Refund does not match the original purchase"
            elif day(original["date"]) > day(e["date"]):
                refund_problem = "Refund is dated before the original purchase"
            elif original["id"] in duplicate_ids:
                refund_problem = (f"Refund refers to {original['id']}, a possible duplicate of "
                                  f"{duplicate_ids[original['id']]}")
            else:
                category = categorize(original.get("vendor", ""), original.get("description", ""))
                personal = personal or is_personal(original)

        key = (vendor, amount, e["date"])
        if vendor and key in seen:
            row.update(disposition="possible_duplicate", duplicate_of=seen[key], category=category)
            duplicate_total += amount
            flag(e["id"], "possible_duplicate",
                 f"Possible duplicate of {seen[key]}: same vendor, amount and date. Left out of proposed totals until you check.")
            first = originals[seen[key]]
            if is_personal(first) != personal:
                flag(first["id"], "personal_conflict",
                     f"{first['id']} and matching entry {e['id']} disagree about whether this purchase was personal. "
                     f"Check {first['id']} before treating it as a business expense.")
        elif amount == 0:
            row.update(disposition="owner_review", category=category)
            flag(e["id"], "zero_amount", "Zero-amount entry. Left out of proposed totals.")
        elif refund_problem:
            row.update(disposition="owner_review", category=UNCATEGORIZED)
            flag(e["id"], "refund_review", refund_problem + ". Left out of proposed totals.")
        elif amount < 0 and e.get("refund_of") and refunded.get(e["refund_of"], 0) - amount > cents(originals[e["refund_of"]]["amount"]):
            row.update(disposition="owner_review", category=UNCATEGORIZED)
            flag(e["id"], "refund_review", "Refunds exceed the original purchase. Left out of proposed totals.")
        elif personal:
            row.update(disposition="personal", category="Personal — Excluded")
            personal_total += amount
            flag(e["id"], "personal", "Personal or non-business entry. Excluded from business expenses.")
            if amount < 0 and e.get("refund_of"):
                refunded[e["refund_of"]] = refunded.get(e["refund_of"], 0) - amount
        else:
            row["category"] = category
            cats[category] += amount
            if amount < 0:
                refunds += -amount
                if e.get("refund_of"):
                    refunded[e["refund_of"]] = refunded.get(e["refund_of"], 0) - amount
                else:
                    flag(e["id"], "unlinked_refund", "Credit reduced expenses, but no original purchase was named. Please confirm.")
            else:
                gross_expenses += amount
            if category == UNCATEGORIZED:
                flag(e["id"], "uncategorized", "Category unknown or mixed. Included in spending, but choose a category before using it for taxes.")

        if vendor and key not in seen:
            seen[key] = e["id"]
        if amount >= 7500 and e.get("has_receipt") is not True:
            flag(e["id"], "missing_receipt", f"No receipt attached for {money(amount)}. Find the receipt or confirm the purchase.")
        if not vendor:
            flag(e["id"], "missing_vendor", "No vendor name. Please check this entry.")
        sorted_receipts.append(row)

    gross_revenue = collected = uncollected = overdue_total = 0
    invoices = []
    seen_invoices = {}
    for j in jobs:
        if not in_week(j):
            skipped.append({"id": j["id"], "type": "job", "reason": "Outside this week"})
            continue
        if norm(j.get("status")) not in {"completed", "invoiced"}:
            skipped.append({"id": j["id"], "type": "job", "reason": "Job is not completed or invoiced"})
            continue
        total, paid = cents(j["invoice_amount"]), cents(j["amount_paid"])
        if total < 0 or paid < 0 or paid > total:
            raise ValueError(f"Check invoice amounts for {j['id']}: paid must be between zero and the invoice amount")
        balance = total - paid
        due = day(j["due_date"])
        overdue = balance > 0 and due < end
        gross_revenue += total
        collected += paid
        uncollected += balance
        if overdue:
            overdue_total += balance
        status = "paid" if balance == 0 else ("overdue" if overdue else "unpaid")
        invoice_key = (norm(j.get("customer")), j["date"], norm(j.get("service")), total, paid, j["due_date"])
        duplicate_invoice = seen_invoices.get(invoice_key)
        if duplicate_invoice is None:
            seen_invoices[invoice_key] = j["id"]
        invoices.append({"id": j["id"], "customer": j.get("customer", ""), "service": j.get("service", ""),
                         "invoice_amount": decimal_money(total), "amount_paid": decimal_money(paid),
                         "balance": decimal_money(balance), "due_date": j["due_date"], "status": status})
        if duplicate_invoice is not None:
            flag(j["id"], "possible_duplicate_invoice",
                 f"Possible duplicate invoice of {duplicate_invoice}. Still included in totals; check it. No reminder drafted.")
        elif balance > 0:
            contact = str(j.get("email") or "").strip() or str(j.get("phone") or "").strip()
            if j.get("do_not_contact"):
                flag(j["id"], "invoice_hold", f"{money(balance)} unpaid. Customer asked not to be contacted; no reminder drafted.")
            elif j.get("disputed"):
                flag(j["id"], "invoice_hold", f"{money(balance)} unpaid and disputed; no reminder drafted.")
            elif not contact:
                flag(j["id"], "invoice_hold", f"{money(balance)} unpaid. No phone or email; no reminder drafted.")
            else:
                timing = f"was due on {due.isoformat()}" if overdue else f"is due on {due.isoformat()}"
                text = (f"Hi {first_name(j.get('customer', ''))}, just a friendly reminder that invoice {j['id']} "
                        f"for {j.get('service', 'your service')} has a balance of {money(balance)} and {timing}. "
                        f"If you've already paid, please disregard this note. Thank you! {biz.get('sign_off', biz['name'])}")
                add_draft(j["id"], "payment_reminder", j.get("customer", ""), contact, text)

    calls = missed = bookings = cancelled = 0
    for a in activity:
        if not in_week(a):
            skipped.append({"id": a["id"], "type": "activity", "reason": "Outside this week"})
            continue
        kind, status = norm(a.get("type")), norm(a.get("status"))
        if kind == "call":
            calls += 1
            if status == "missed":
                missed += 1
                flag(a["id"], "missed_call", f"Missed call from {a.get('name') or 'unknown caller'} {a.get('phone') or ''}".strip() + ". Call back if still needed.")
        elif kind == "booking":
            if status == "cancelled":
                cancelled += 1
            elif status == "booked":
                bookings += 1
            else:
                flag(a["id"], "activity_review", "Booking status unclear. Not counted as a booking.")
        else:
            flag(a["id"], "activity_review", "Unknown activity type. Not counted.")

    review_rows = []
    ratings = []
    for rv in reviews:
        if not in_week(rv):
            skipped.append({"id": rv["id"], "type": "review", "reason": "Outside this week"})
            continue
        rating = rv.get("rating")
        text = str(rv.get("text") or "").strip()
        row = {"id": rv["id"], "name": rv.get("name", ""), "rating": rating, "text": text, "status": "HELD_FOR_OWNER"}
        if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
            flag(rv["id"], "review_hold", "Review rating is missing or unclear. No reply drafted.")
        else:
            ratings.append(rating)
            negative = any_phrase(text, NEGATIVE_REVIEW)
            if rating <= 3 or negative:
                flag(rv["id"], "review_hold", f"{rating}-star review needs a personal call or response from you. No reply drafted.")
            elif rating == 5:
                row["status"] = "READY_FOR_HUMAN_OK"
                add_draft(rv["id"], "review_thank_you", rv.get("name", ""), "public review reply",
                          f"Thank you, {first_name(rv.get('name', ''))}, for your kind review! We appreciate you choosing {biz['name']}.")
            else:
                row["status"] = "NO_DRAFT"
        review_rows.append(row)

    net_expenses = gross_expenses - refunds
    totals = {
        "gross_revenue": gross_revenue,
        "collected": collected,
        "uncollected": uncollected,
        "overdue": overdue_total,
        "gross_business_expenses": gross_expenses,
        "refunds": refunds,
        "net_expenses": net_expenses,
        "estimated_net_cashflow": collected - net_expenses,
        "personal_excluded": personal_total,
        "possible_duplicates_excluded": duplicate_total,
    }
    new_count = len(sorted_receipts) + len(invoices) + sum(1 for a in activity if in_week(a)) + len(review_rows)
    return {
        "label": data.get("label", "Owner-provided data"),
        "business": biz["name"],
        "week_start": data["week_start"],
        "as_of": data["as_of"],
        "quiet": new_count == 0 and not flagged,
        "totals": {k: decimal_money(v) for k, v in totals.items()},
        "categories": {k: decimal_money(v) for k, v in cats.items()},
        "activity": {"calls": calls, "missed_calls": missed, "bookings": bookings, "cancelled_bookings": cancelled},
        "counts": {
            "expenses": len(sorted_receipts),
            "included_expenses": sum(r["disposition"] == "included" and r["type"] == "expense" for r in sorted_receipts),
            "refunds": sum(r["disposition"] == "included" and r["type"] == "refund" for r in sorted_receipts),
            "possible_duplicates": sum(r["disposition"] == "possible_duplicate" for r in sorted_receipts),
            "personal": sum(r["disposition"] == "personal" for r in sorted_receipts),
            "jobs": len(invoices),
            "reviews": len(review_rows),
            "drafts": len(drafts),
            "flags": len(flagged),
        },
        "average_rating": (str((Decimal(sum(ratings)) / Decimal(len(ratings))).quantize(Decimal("0.1"))) if ratings else None),
        "sorted_receipts": sorted_receipts,
        "invoices": invoices,
        "reviews": review_rows,
        "flagged_for_owner": flagged,
        "drafts": drafts,
        "skipped": skipped,
        "sent": 0,
        "accounting_changes": 0,
        "charges": 0,
    }


def to_markdown(r: dict) -> str:
    m = lambda v: money(cents(v))
    t, c, a = r["totals"], r["counts"], r["activity"]
    def cell(v):
        return str(v).replace("|", "/").replace("\n", " ")
    out = [
        f"# Friday Business Snapshot — {r['business']}",
        f"**{r['label']}** | {r['week_start']} to {r['as_of']}", "",
        "## 1. Friday Business Snapshot", "",
        "| Item | Amount |", "|---|---:|",
    ]
    labels = [
        ("gross_revenue", "Jobs invoiced"), ("collected", "Collected"),
        ("uncollected", "Still unpaid"), ("overdue", "Of which overdue"),
        ("gross_business_expenses", "Business expenses before refunds"),
        ("refunds", "Refunds and credits"), ("net_expenses", "Business expenses after refunds"),
        ("estimated_net_cashflow", "Estimated net cashflow"),
        ("personal_excluded", "Personal entries excluded"),
        ("possible_duplicates_excluded", "Possible duplicates excluded"),
    ]
    out += [f"| {label} | {m(t[key])} |" for key, label in labels]
    avg = r["average_rating"] if r["average_rating"] is not None else "no reviews"
    out += ["", f"- Jobs: {c['jobs']}",
            f"- Calls: {a['calls']} ({a['missed_calls']} missed)",
            f"- New bookings: {a['bookings']} ({a['cancelled_bookings']} cancelled)",
            f"- Reviews: {c['reviews']} (average: {avg})", "",
            "Estimated net cashflow = money collected on this week's invoices minus this week's business expenses after refunds. "
            "It is not profit and does not include payroll, taxes, or payments on older invoices.", "",
            "## 2. Sorted Receipt Sheet", "",
            "| Category | Net amount |", "|---|---:|"]
    out += [f"| {k} | {m(v)} |" for k, v in r["categories"].items()]
    out += ["", "| ID | Date | Vendor | Amount | Category | Treatment |", "|---|---|---|---:|---|---|"]
    for e in r["sorted_receipts"]:
        out.append("| " + " | ".join(cell(v) for v in [e["id"], e["date"], e["vendor"], m(e["amount"]), e["category"], e["disposition"].replace("_", " ")]) + " |")
    out += ["", "## 3. Flagged for Owner Review", ""]
    out += [f"- **{f['id']}** — {f['reason']}" for f in r["flagged_for_owner"]] or ["- Nothing flagged."]
    out += ["", "## Drafts waiting for your OK", ""]
    for d in r["drafts"]:
        out += [f"- **{d['id']} — {d['recipient']}** ({d['status']})", f"  - {d['text']}"]
    if not r["drafts"]:
        out.append("- No drafts.")
    if r["skipped"]:
        out += ["", "## Skipped", ""]
        out += [f"- **{s['id']}** — {s['reason']}" for s in r["skipped"]]
    out += ["", f"**{len(r['drafts'])} drafts waiting for your OK. Nothing has been sent, charged, or changed in your books.**", ""]
    return "\n".join(out)


def serialize(r: dict) -> str:
    return json.dumps(r, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> None:
    here = Path(__file__).resolve().parent
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "sample_week.json"
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else here / "out"
    target_json = out_dir / "weekly_snapshot.json"
    target_md = out_dir / "weekly_snapshot.md"
    if src.resolve() in {target_json.resolve(), target_md.resolve()}:
        raise ValueError("Output would overwrite the input file")
    r = build_snapshot(json.loads(src.read_text(encoding="utf-8")))
    out_dir.mkdir(parents=True, exist_ok=True)
    target_json.write_text(serialize(r), encoding="utf-8")
    target_md.write_text(to_markdown(r), encoding="utf-8")
    print(json.dumps({"totals": r["totals"], "counts": r["counts"], "sent": r["sent"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
