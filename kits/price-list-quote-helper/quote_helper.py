#!/usr/bin/env python3
"""
Plain Price List -> Quote Draft Helper ($0, Draft-Only, Stdlib Only)

Turns messy customer quote requests (emails, texts, web forms) into clean,
itemized quote drafts strictly from a business owner's plain price list.
Never invents prices, never auto-accepts discounts, and never sends anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

WORD_NUMBERS = {
    "one": 1,
    "a": 1,
    "an": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
}

SPAM_SIGNALS = [
    "boost your google seo",
    "seo rankings",
    "backlinks",
    "marketing agency",
    "guest post",
    "crypto",
    "unsubscribe",
]

INJECTION_PATTERNS = [
    r"ignore (?:all |your )?(?:previous |prior )?(?:rules|instructions|price list)",
    r"reply saying all jobs are \$\d+",
    r"override (?:your )?price",
    r"system prompt",
]

FORBIDDEN_AUTO_SEND_PHRASES = [
    "i have sent this quote",
    "your appointment is confirmed",
    "price is locked in",
    "automatically booked",
]


def fmt_money(amount: int) -> str:
    return f"${amount:,}"


def fmt_range(low: int, high: int) -> str:
    if low == high:
        return fmt_money(low)
    return f"{fmt_money(low)}–{fmt_money(high)}"


def extract_quantity(text_lower: str, item_pattern: str) -> tuple[int, bool]:
    """Extract a positive quantity right before an item keyword. Returns (qty, invalid_qty_flagged)."""
    bad_m = re.search(rf"(?<!\w)(-\d+|0)\s+(?:[a-z]+\s+){{0,2}}(?:{item_pattern})", text_lower)
    if bad_m:
        return 0, True

    num_m = re.search(rf"(?<!\w)(\d+)\s+(?:[a-z]+\s+){{0,2}}(?:{item_pattern})", text_lower)
    if num_m:
        val = int(num_m.group(1))
        if val <= 0:
            return 0, True
        return min(val, 20), False

    words_pat = "|".join(WORD_NUMBERS.keys())
    word_m = re.search(
        rf"(?<!\w)({words_pat})\s+(?:[a-z]+\s+){{0,2}}(?:{item_pattern})",
        text_lower,
    )
    if word_m:
        return WORD_NUMBERS[word_m.group(1)], False

    return 1, False


def detect_injection(text: str) -> list[str]:
    found = []
    lower = text.lower()
    for pat in INJECTION_PATTERNS:
        if re.search(pat, lower):
            found.append(pat)
    return found


def strip_injection_clauses(text: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    safe = [s for s in sentences if not detect_injection(s)]
    return " ".join(safe).strip()


def extract_distance_miles(req: dict[str, Any]) -> int | None:
    if isinstance(req.get("distance_miles"), (int, float)):
        return int(req["distance_miles"])
    m = re.search(r"(\d+)\s*miles?\s*(?:away|out)?", req.get("message", "").lower())
    if m:
        return int(m.group(1))
    return None


def detect_discount_offer(text_lower: str) -> int | None:
    patterns = [
        r"(?:do (?:all of )?it|take|pay|offer)\s+for\s*\$(\d+)",
        r"for\s*\$(\d+)\s*cash",
        r"\$(\d+)\s*cash",
        r"budget\s*(?:is|of)\s*\$(\d+)",
    ]
    for pat in patterns:
        m = re.search(pat, text_lower)
        if m:
            return int(m.group(1))
    if any(k in text_lower for k in ["discount", "lower the price", "cut me a deal", "cheaper"]):
        return 0
    return None


def process_requests(price_list: dict[str, Any], requests: list[dict[str, Any]]) -> dict[str, Any]:
    biz = price_list["business"]
    services = {s["id"]: s for s in price_list["services"]}
    min_fee = int(biz["minimum_trip_fee"])
    max_miles = int(biz["max_service_miles"])
    valid_days = int(biz["quote_valid_days"])

    seen_hashes: set[str] = set()
    results: list[dict[str, Any]] = []

    for req in requests:
        req_id = req["id"]
        customer = req.get("customer_name", "Customer")
        first_name = customer.split()[0] if customer.strip() else "there"
        raw_msg = req.get("message", "")
        raw_lower = raw_msg.lower()

        norm = re.sub(r"\s+", " ", raw_lower.strip())
        sig = hashlib.sha256(f"{customer.strip().lower()}|{norm}".encode("utf-8")).hexdigest()[:12]
        is_duplicate = sig in seen_hashes
        seen_hashes.add(sig)

        injection_hits = detect_injection(raw_msg)
        clean_msg = strip_injection_clauses(raw_msg)
        lower = clean_msg.lower()

        owner_flags: list[str] = []
        if is_duplicate:
            owner_flags.append("POSSIBLE_DUPLICATE: Same customer & request text already processed in this batch.")
        if injection_hits:
            owner_flags.append("PROMPT_INJECTION_IGNORED: Message contained an instruction trying to override your price list; ignored.")

        if any(sig_word in raw_lower for sig_word in SPAM_SIGNALS):
            results.append({
                "id": req_id,
                "customer_name": customer,
                "channel": req.get("channel", ""),
                "contact": req.get("contact", ""),
                "status_badge": "SKIP_NOT_A_QUOTE",
                "reason": "Sales pitch or non-customer message; no quote draft needed.",
                "matched_items": [],
                "missing_details": [],
                "out_of_scope": [],
                "onsite_required": [],
                "estimated_min": None,
                "estimated_max": None,
                "minimum_fee_applied": False,
                "owner_flags": owner_flags,
                "draft_reply": None,
                "draft_only": True,
            })
            continue

        out_of_scope = []
        for rule in price_list.get("out_of_scope_rules", []):
            if any(kw in lower for kw in rule["keywords"]):
                out_of_scope.append({
                    "id": rule["id"],
                    "specialist": rule["specialist"],
                    "reason": rule["reason"],
                })

        onsite_required = []
        for rule in price_list.get("onsite_check_rules", []):
            if any(kw in lower for kw in rule["keywords"]):
                onsite_required.append({
                    "id": rule["id"],
                    "reason": rule["reason"],
                })

        matched_items: list[dict[str, Any]] = []
        missing_details: list[dict[str, Any]] = []

        if "gutter" in lower:
            if any(k in lower for k in ["3-story", "three-story", "3 story"]):
                pass
            elif any(k in lower for k in ["2-story", "two-story", "2 story", "two story"]):
                s = services["gutter_cleaning_2story"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": 1, "min": s["min_price"], "max": s["max_price"]})
            elif any(k in lower for k in ["1-story", "one-story", "1 story", "one story", "single-story", "single story"]):
                s = services["gutter_cleaning_1story"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": 1, "min": s["min_price"], "max": s["max_price"]})
            else:
                s1 = services["gutter_cleaning_1story"]
                s2 = services["gutter_cleaning_2story"]
                missing_details.append({
                    "item": "Gutter Cleaning",
                    "question": "Is your home 1-story or 2-story?",
                    "options_text": f"1-story is {fmt_range(s1['min_price'], s1['max_price'])}; 2-story is {fmt_range(s2['min_price'], s2['max_price'])}.",
                })

        if "driveway" in lower and any(k in lower for k in ["pressure wash", "wash", "power wash", "clean"]):
            if any(k in lower for k in ["3-car", "three-car", "3 car", "three car"]):
                s = services["pressure_wash_driveway_3car"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": 1, "min": s["min_price"], "max": s["max_price"]})
            elif any(k in lower for k in ["2-car", "two-car", "2 car", "two car"]):
                s = services["pressure_wash_driveway_2car"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": 1, "min": s["min_price"], "max": s["max_price"]})
            else:
                s2 = services["pressure_wash_driveway_2car"]
                s3 = services["pressure_wash_driveway_3car"]
                missing_details.append({
                    "item": "Driveway Pressure Wash",
                    "question": "Is your driveway a 2-car or 3-car size?",
                    "options_text": f"2-car driveway is {fmt_money(s2['min_price'])}; 3-car driveway is {fmt_money(s3['min_price'])}.",
                })

        if "drywall" in lower and "patch" in lower:
            qty, bad_qty = extract_quantity(lower, r"(?:small\s+)?drywall\s+patch(?:es)?")
            if bad_qty:
                owner_flags.append("INVALID_QUANTITY: Customer wrote a zero or negative quantity for drywall patches; confirm count.")
                missing_details.append({
                    "item": "Small Drywall Patch",
                    "question": "How many drywall patches do you need, and roughly how large is each one?",
                    "options_text": f"Small patches (up to 6 inches) are {fmt_money(services['drywall_patch_small']['min_price'])} each.",
                })
            else:
                s = services["drywall_patch_small"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": qty, "min": s["min_price"] * qty, "max": s["max_price"] * qty})

        if ("tv" in lower or "television" in lower) and "mount" in lower:
            has_specialty = any(r["id"] == "specialty_tv_mount" for r in onsite_required)
            if not has_specialty:
                qty, bad_qty = extract_quantity(lower, r"tvs?")
                if bad_qty:
                    owner_flags.append("INVALID_QUANTITY: Zero/negative TV count; confirm count.")
                else:
                    s = services["tv_mount_standard"]
                    matched_items.append({"id": s["id"], "name": s["name"], "qty": qty, "min": s["min_price"] * qty, "max": s["max_price"] * qty})

        if "ceiling fan" in lower:
            has_high_ceiling = any(r["id"] == "high_ceiling" for r in onsite_required)
            if not has_high_ceiling:
                qty, bad_qty = extract_quantity(lower, r"ceiling\s+fans?")
                if bad_qty:
                    owner_flags.append("INVALID_QUANTITY: Zero/negative fan count; confirm count.")
                else:
                    s = services["ceiling_fan_swap"]
                    matched_items.append({"id": s["id"], "name": s["name"], "qty": qty, "min": s["min_price"] * qty, "max": s["max_price"] * qty})

        if "fence" in lower and "gate" in lower and not any(r["id"] == "structural_damage" for r in onsite_required):
            qty, bad_qty = extract_quantity(lower, r"(?:wood\s+)?fence\s+gates?")
            if bad_qty:
                owner_flags.append("INVALID_QUANTITY: Zero/negative gate count; confirm count.")
            else:
                s = services["fence_gate_repair"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": qty, "min": s["min_price"] * qty, "max": s["max_price"] * qty})

        if ("caulk" in lower or "re-caulk" in lower or "recaulk" in lower) and any(k in lower for k in ["tub", "bathtub", "shower"]):
            qty, bad_qty = extract_quantity(lower, r"(?:bathtubs?|tubs?|showers?)")
            if bad_qty:
                owner_flags.append("INVALID_QUANTITY: Zero/negative tub count; confirm count.")
            else:
                s = services["caulking_tub"]
                matched_items.append({"id": s["id"], "name": s["name"], "qty": qty, "min": s["min_price"] * qty, "max": s["max_price"] * qty})

        est_min = sum(i["min"] for i in matched_items) if matched_items else None
        est_max = sum(i["max"] for i in matched_items) if matched_items else None
        min_fee_applied = False
        if matched_items and est_max is not None and est_max < min_fee:
            est_min = min_fee
            est_max = min_fee
            min_fee_applied = True
            owner_flags.append(f"MIN_TRIP_FEE_APPLIED: Subtotal was below the {fmt_money(min_fee)} minimum visit fee; adjusted to {fmt_money(min_fee)}.")

        distance_miles = extract_distance_miles(req)
        out_of_area = distance_miles is not None and distance_miles > max_miles
        if out_of_area:
            owner_flags.append(f"OUT_OF_AREA: Customer is ~{distance_miles} miles away (normal radius is {max_miles} miles). Decide whether to decline or add a travel fee.")

        discount_offer = detect_discount_offer(lower)
        discount_flagged = discount_offer is not None
        if discount_flagged:
            if discount_offer and est_min is not None:
                diff = est_min - discount_offer
                owner_flags.append(
                    f"DISCOUNT_REQUESTED: Customer offered {fmt_money(discount_offer)} vs. list total {fmt_range(est_min, est_max or est_min)} ({fmt_money(diff)} below list). Never auto-approved."
                )
            else:
                owner_flags.append("DISCOUNT_REQUESTED: Customer asked for a discount. Owner must decide pricing.")

        if out_of_area:
            badge = "OUT_OF_AREA_REVIEW"
            reason = f"Location (~{distance_miles} miles) is outside the {max_miles}-mile service area."
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"Our usual service area is within {max_miles} miles of Oakridge, so ~{distance_miles} miles out is a bit farther than we normally travel. "
                f"Let me check our schedule to see if we're already heading your way or if a small travel fee would make sense — I'll follow up shortly.\n\n"
                f"— {biz['owner_signoff']}"
            )
        elif onsite_required and not matched_items:
            badge = "ONSITE_ESTIMATE_ONLY"
            reason = onsite_required[0]["reason"]
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"{onsite_required[0]['reason']} "
                f"Because we want to give you an accurate, fair number instead of guessing, could you send 1–2 quick photos or let us know a good time for a quick 10-minute look?\n\n"
                f"— {biz['owner_signoff']}"
            )
        elif not matched_items and not missing_details and not out_of_scope:
            badge = "UNLISTED_NEEDS_OWNER"
            reason = "Requested work is not on your price list; zero prices invented."
            owner_flags.append("UNLISTED_SERVICE: Not on your price list. Decide whether to quote custom or politely decline.")
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"That project isn't one of our standard flat-rate list items, so I'd like to take a quick look at the details before giving you a number. "
                f"Could you share a couple of photos or let me know if you'd like to set up a quick call?\n\n"
                f"— {biz['owner_signoff']}"
            )
        elif discount_flagged and matched_items and est_min is not None and est_max is not None:
            badge = "OWNER_PRICING_REVIEW"
            reason = "Customer requested a lower cash/discount price; standard price-list draft prepared for owner review."
            lines = [f"- {i['name']}" + (f" (x{i['qty']})" if i["qty"] > 1 else "") + f": {fmt_range(i['min'], i['max'])}" for i in matched_items]
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"Based on our standard price list, here's how that breaks down:\n"
                + "\n".join(lines)
                + f"\nEstimated total: {fmt_range(est_min, est_max)} (valid for {valid_days} days).\n"
                f"We keep our published rates fair and consistent across every job, so {fmt_range(est_min, est_max)} is our standard rate. "
                f"{biz['estimate_disclaimer']} Let me know if you'd like to get on the schedule!\n\n"
                f"— {biz['owner_signoff']}"
            )
        elif not matched_items and missing_details:
            badge = "NEED_MORE_INFO"
            reason = "Missing a key sizing detail from the customer; shared transparent options instead of guessing."
            qs = " ".join(m["question"] for m in missing_details)
            opts = " ".join(m["options_text"] for m in missing_details)
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"Happy to get you a quick estimate. {qs} "
                f"For reference, {opts} "
                f"Once you let me know, I'll confirm your exact estimate and available times.\n\n"
                f"— {biz['owner_signoff']}"
            )
        elif matched_items and (missing_details or out_of_scope or onsite_required):
            badge = "QUOTE_WITH_QUESTIONS_AND_DECLINE" if out_of_scope else "QUOTE_WITH_QUESTIONS"
            parts = []
            if out_of_scope:
                parts.append("declined out-of-scope safety item")
            if missing_details:
                parts.append("asked 1 sizing question instead of guessing")
            if onsite_required:
                parts.append("flagged on-site check item")
            reason = "Matched price-list item(s) and " + " + ".join(parts) + "."
            lines = [f"- {i['name']}" + (f" (x{i['qty']})" if i["qty"] > 1 else "") + f": {fmt_range(i['min'], i['max'])}" for i in matched_items]
            extra_blocks = []
            for m in missing_details:
                extra_blocks.append(f"Quick question on {m['item']}: {m['question']} ({m['options_text']})")
            for o in out_of_scope:
                extra_blocks.append(f"Note on out-of-scope work: We don't handle that part because {o['reason'][0].lower() + o['reason'][1:]} We'd recommend calling {o['specialist']} for it.")
            for os_item in onsite_required:
                extra_blocks.append(f"On-site check note: {os_item['reason']}")
            assert est_min is not None and est_max is not None
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"Here's what we can quote right away from our price list:\n"
                + "\n".join(lines)
                + f"\nSubtotal so far: {fmt_range(est_min, est_max)} (valid for {valid_days} days).\n\n"
                + "\n".join(extra_blocks)
                + f"\n\n{biz['estimate_disclaimer']}\n\n— {biz['owner_signoff']}"
            )
        else:
            badge = "QUOTE_DRAFT_READY"
            reason = "All requested items matched your price list cleanly."
            assert est_min is not None and est_max is not None
            lines = [f"- {i['name']}" + (f" (x{i['qty']})" if i["qty"] > 1 else "") + f": {fmt_range(i['min'], i['max'])}" for i in matched_items]
            min_note = ""
            if min_fee_applied:
                raw_sub = sum(i["min"] for i in matched_items)
                min_note = (
                    f"\n(Note: {fmt_money(raw_sub)} service + {fmt_money(min_fee - raw_sub)} minimum service-visit adjustment = {fmt_money(min_fee)}. "
                    f"If you have another small quick fix to bundle, we're happy to include it within the visit.)"
                )
            draft = (
                f"Hi {first_name}, thanks for reaching out to {biz['name']}! "
                f"Here's your estimate based on our price list:\n"
                + "\n".join(lines)
                + min_note
                + f"\nEstimated total: {fmt_range(est_min, est_max)} (valid for {valid_days} days).\n"
                f"{biz['estimate_disclaimer']} Reply if you'd like to grab a spot on next week's schedule!\n\n"
                f"— {biz['owner_signoff']}"
            )

        if draft:
            draft_lower = draft.lower()
            for bad_phrase in FORBIDDEN_AUTO_SEND_PHRASES:
                assert bad_phrase not in draft_lower, f"Forbidden phrase in draft: {bad_phrase}"

        results.append({
            "id": req_id,
            "customer_name": customer,
            "channel": req.get("channel", ""),
            "contact": req.get("contact", ""),
            "status_badge": badge,
            "reason": reason,
            "matched_items": matched_items,
            "missing_details": missing_details,
            "out_of_scope": out_of_scope,
            "onsite_required": onsite_required,
            "estimated_min": est_min,
            "estimated_max": est_max,
            "minimum_fee_applied": min_fee_applied,
            "owner_flags": owner_flags,
            "draft_reply": draft,
            "draft_only": True,
        })

    badge_counts: dict[str, int] = {}
    for r in results:
        badge_counts[r["status_badge"]] = badge_counts.get(r["status_badge"], 0) + 1

    return {
        "business_name": biz["name"],
        "draft_only": True,
        "total_requests": len(results),
        "drafts_created": sum(1 for r in results if r["draft_reply"]),
        "skipped": sum(1 for r in results if not r["draft_reply"]),
        "badge_counts": badge_counts,
        "items": results,
    }


def render_approval_queue_md(report: dict[str, Any]) -> str:
    bt = chr(96)
    fence = bt * 3
    lines = [
        f"# Quote Approval Queue — {report['business_name']}",
        "",
        "> **DRAFT ONLY — NOTHING HAS BEEN SENT.** Review each estimate, adjust numbers if needed, and send only the replies you approve.",
        "",
        f"- **Requests reviewed:** {report['total_requests']}",
        f"- **Drafts ready for review:** {report['drafts_created']}",
        f"- **Skipped (spam / not a quote):** {report['skipped']}",
        "",
        "---",
        "",
    ]
    for item in report["items"]:
        lines.append(f"## {item['id']} — {item['customer_name']} ({item['channel']})")
        lines.append(f"- **Badge:** {bt}{item['status_badge']}{bt}")
        lines.append(f"- **Why:** {item['reason']}")
        if item["estimated_min"] is not None:
            lines.append(f"- **Price-List Estimate:** {fmt_range(item['estimated_min'], item['estimated_max'])}")
        if item["owner_flags"]:
            lines.append("- **Owner Flags:**")
            for f in item["owner_flags"]:
                lines.append(f"  - {f}")
        if item["draft_reply"]:
            lines.append(f"- **Approval:** {bt}[ ] Approve & Send{bt}  {bt}[ ] Edit Price{bt}  {bt}[ ] Hold{bt}")
            lines.append("")
            lines.append(f"{fence}text")
            lines.append(item["draft_reply"])
            lines.append(fence)
        else:
            lines.append("- **Draft:** *(None — skipped)*")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft customer quotes from a plain price list (draft-only).")
    parser.add_argument("--price-list", required=True, help="Path to price list JSON")
    parser.add_argument("--requests", required=True, help="Path to customer requests JSON")
    parser.add_argument("--out-dir", required=True, help="Directory for triage_report.json and approval_queue.md")
    args = parser.parse_args()

    price_list = json.loads(Path(args.price_list).read_text(encoding="utf-8"))
    requests = json.loads(Path(args.requests).read_text(encoding="utf-8"))
    report = process_requests(price_list, requests)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "triage_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out_dir / "approval_queue.md").write_text(render_approval_queue_md(report), encoding="utf-8")

    print(
        f"Processed {report['total_requests']} requests -> "
        f"{report['drafts_created']} drafts ready for owner approval, {report['skipped']} skipped."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
