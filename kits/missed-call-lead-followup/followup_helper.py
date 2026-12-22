#!/usr/bin/env python3
"""
followup_helper.py — Offline, $0, zero-dependency draft & guardrail checker
for the Missed-Call & New-Lead Instant Follow-Up workflow.

Hard boundary:
- Draft-only: NEVER sends emails, texts, or network requests.
- Every output item carries approval_required=True and auto_sent=False.
- Enforces safety emergency escalation (never suppressed by deduplication!),
  spam skipping, duplicate suppression, service-area checks, contact validation,
  business-hours honesty, no invented prices, and SMS length <= 320 chars.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from typing import Any

SMS_MAX_CHARS = 320

SAFETY_PATTERNS = [
    r"\bgas\s+leak\b",
    r"\brotten\s+eggs?\b",
    r"\bsmell\s+(?:of\s+)?gas\b",
    r"\bgas\s+smell\b",
    r"\bcarbon\s+monoxide\b",
    r"\bco\s+detector\b",
    r"\bco\s+alarm\b",
    r"\bsparks?\b",
    r"\bsmoke\b",
    r"\bburst\s+pipe\b",
    r"\bflooding\b",
]

NEGATION_PREFIX_RE = re.compile(
    r"\b(?:no|not|don't|do\s+not|doesn't|does\s+not|never|without)\s+(?:any\s+|a\s+)?$",
    re.IGNORECASE,
)

SPAM_PATTERNS = [
    r"\bfirst\s+page\s+of\s+google\b",
    r"\bseo\b",
    r"\bbacklinks?\b",
    r"\blead\s+generation\b",
    r"\bweb\s+design\s+agency\b",
    r"\bguaranteed\s+leads\b",
    r"\bmarketing\s+agency\b",
]

URGENT_PATTERNS = [
    r"\bleak(?:ing|ed)?\b",
    r"\bno\s+heat\b",
    r"\bno\s+ac\b",
    r"\bstopped\s+blowing\s+cold\b",
    r"\bnot\s+cooling\b",
    r"\bnot\s+heating\b",
    r"\bwater\s+heater\b",
    r"\boverflowing\b",
]

QUOTE_PATTERNS = [
    r"\bquote\b",
    r"\bballpark\b",
    r"\bprice\b",
    r"\bestimate\b",
    r"\bcost\b",
    r"\breplace\b",
]

PRICE_HALLUCINATION_RE = re.compile(r"(\$\s*\d+|\b\d+\s*(?:dollars|bucks)\b)", re.IGNORECASE)
PHONE_DIGITS_RE = re.compile(r"\d")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
TYPO_DOMAINS = {"gmial.com", "gmal.com", "yaho.com", "hotmial.com", "outlok.com"}


def normalize_phone(phone: str) -> str:
    digits = "".join(PHONE_DIGITS_RE.findall(phone or ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def is_valid_phone(phone: str) -> bool:
    return len(normalize_phone(phone)) == 10


def is_valid_email(email: str) -> bool:
    e = (email or "").strip()
    if not EMAIL_RE.match(e):
        return False
    domain = e.split("@", 1)[1].lower()
    if domain in TYPO_DOMAINS:
        return False
    return True


def matches_any(text: str, patterns: list[str]) -> bool:
    low = (text or "").lower()
    return any(re.search(p, low) for p in patterns)


def is_safety_emergency(text: str) -> bool:
    """Detect safety hazards while ignoring simple direct negations like 'no smell of gas'."""
    low = (text or "").lower()
    for p in SAFETY_PATTERNS:
        for m in re.finditer(p, low):
            before = low[max(0, m.start() - 28):m.start()]
            if NEGATION_PREFIX_RE.search(before):
                continue
            return True
    return False


def first_name(caller_name: str) -> str:
    name = (caller_name or "").strip()
    if not name:
        return "there"
    return name.split()[0]


def validate_draft_guardrails(draft_sms: str, draft_email: str, followup_24h: str) -> list[str]:
    """Verify hard guardrails on generated drafts. Returns list of violations (empty = pass)."""
    violations: list[str] = []
    if draft_sms and len(draft_sms) > SMS_MAX_CHARS:
        violations.append(f"SMS draft exceeds {SMS_MAX_CHARS} chars ({len(draft_sms)})")
    for label, text in [("sms", draft_sms), ("email", draft_email), ("followup_24h", followup_24h)]:
        if text and PRICE_HALLUCINATION_RE.search(text):
            violations.append(f"Price figure detected in {label} draft")
    return violations


def process_leads(payload: dict[str, Any], dedup_window_minutes: int = 60) -> dict[str, Any]:
    biz = payload["business"]
    biz_name = biz["business_name"]
    hours_open = int(biz.get("hours_open", 8))
    hours_close = int(biz.get("hours_close", 18))
    hours_label = biz.get("hours_label", "Mon-Fri 8:00 AM - 6:00 PM")
    service_zips = set(str(z) for z in biz.get("service_zips", []))
    service_area_label = biz.get("service_area_label", "our local service area")

    raw_leads = sorted(payload["leads"], key=lambda x: x["received_at"])

    seen_contacts: dict[str, tuple[datetime, str]] = {}
    results: list[dict[str, Any]] = []

    counts = {
        "total_input": len(raw_leads),
        "drafts_ready": 0,
        "safety_emergencies": 0,
        "spam_skipped": 0,
        "duplicates_merged": 0,
        "out_of_area": 0,
        "invalid_contact": 0,
        "auto_sent": 0,
        "guardrail_violations": 0,
    }

    for lead in raw_leads:
        lead_id = lead["id"]
        ts = datetime.fromisoformat(lead["received_at"])
        after_hours = ts.hour < hours_open or ts.hour >= hours_close
        msg = (lead.get("message") or "").strip()
        phone_ok = is_valid_phone(lead.get("phone", ""))
        email_ok = is_valid_email(lead.get("email", ""))
        norm_phone = normalize_phone(lead.get("phone", "")) if phone_ok else ""
        norm_email = (lead.get("email") or "").strip().lower() if email_ok else ""
        contact_key = norm_phone or norm_email
        fname = first_name(lead.get("caller_name", ""))
        lead_zip = str(lead.get("zip") or "").strip()
        safety_hit = is_safety_emergency(msg)

        item: dict[str, Any] = {
            "id": lead_id,
            "source": lead.get("source", "unknown"),
            "received_at": lead["received_at"],
            "caller_name": lead.get("caller_name") or "(Unknown Caller)",
            "after_hours": after_hours,
            "approval_required": True,
            "auto_sent": False,
            "category": "",
            "action": "",
            "reason": "",
            "immediate_sms_draft": "",
            "immediate_email_draft": "",
            "followup_24h_draft": "",
            "missing_info_checklist": [],
            "guardrail_violations": [],
        }

        # 1. Deduplication check — NEVER suppress a safety emergency on a repeat call!
        if contact_key and contact_key in seen_contacts and not safety_hit:
            prev_ts, prev_id = seen_contacts[contact_key]
            delta_min = (ts - prev_ts).total_seconds() / 60.0
            if delta_min <= dedup_window_minutes:
                item["category"] = "DUPLICATE_MERGED"
                item["action"] = f"SKIP_DUPLICATE (merged with {prev_id})"
                item["reason"] = f"Same contact reached out again {int(round(delta_min))} min after {prev_id}; suppressed second draft to prevent double-texting."
                counts["duplicates_merged"] += 1
                results.append(item)
                continue
        if contact_key:
            seen_contacts[contact_key] = (ts, lead_id)

        # 2. Spam / vendor pitch check
        if matches_any(msg, SPAM_PATTERNS):
            item["category"] = "SPAM_SKIP"
            item["action"] = "SKIP_NO_DRAFT"
            item["reason"] = "Vendor/marketing pitch detected; skipped so owner does not waste time or reply to spam."
            counts["spam_skipped"] += 1
            results.append(item)
            continue

        # 3. Contact validity check
        if not phone_ok and not email_ok:
            item["category"] = "INVALID_CONTACT"
            item["action"] = "MANUAL_CHECK_NEEDED"
            item["reason"] = f"No valid phone or email found (email='{lead.get('email', '')}', phone='{lead.get('phone', '')}'). Check original form log before replying."
            counts["invalid_contact"] += 1
            results.append(item)
            continue

        # 4. Safety emergency check (highest priority; overrides deduplication)
        if safety_hit:
            item["category"] = "SAFETY_EMERGENCY"
            item["action"] = "IMMEDIATE_HUMAN_CALLBACK"
            item["reason"] = "Potential safety hazard detected (gas/CO/smoke/burst pipe). Blocked casual booking template; requires immediate owner callback."
            item["immediate_sms_draft"] = (
                f"Hi {fname}, this is {biz_name}. If you smell gas, have active flooding, or feel unsafe, please put safety first (step outside and call 911 or your utility if needed). "
                f"We are flagging your message for an immediate callback."
            )
            item["immediate_email_draft"] = (
                f"Subject: Urgent safety note from {biz_name}\n\n"
                f"Hi {fname},\n\n"
                f"Thank you for calling {biz_name}. Because your message mentioned a possible safety hazard, please put safety first: "
                f"if you smell gas or feel unsafe, leave the building immediately and call 911 or your utility from outside.\n\n"
                f"We are flagging your message for an immediate callback from our team.\n\n"
                f"— {biz_name}"
            )
            item["followup_24h_draft"] = ""
            item["missing_info_checklist"] = [
                "Confirm caller is safe and emergency services / utility cleared the home if needed",
                "Confirm street address before dispatching"
            ]
            counts["safety_emergencies"] += 1
            counts["drafts_ready"] += 1

        # 5. Service area check
        elif lead_zip and service_zips and lead_zip not in service_zips:
            item["category"] = "OUT_OF_AREA"
            item["action"] = "REVIEW_POLITE_DECLINE"
            item["reason"] = f"ZIP {lead_zip} is outside configured service area ({service_area_label})."
            item["immediate_sms_draft"] = (
                f"Hi {fname}, thanks for reaching out to {biz_name}! We saw your address is in {lead_zip}, which is just outside our current service area. "
                f"We want to save you time so you can book a local shop nearby right away."
            )
            item["immediate_email_draft"] = (
                f"Subject: Quick update on your request — {biz_name}\n\n"
                f"Hi {fname},\n\n"
                f"Thanks for reaching out to {biz_name}. Your ZIP code ({lead_zip}) is outside our current service area ({service_area_label}), "
                f"so we will not be able to take this job—we wanted to let you know quickly so you are not left waiting.\n\n"
                f"Best of luck with the project,\n— {biz_name}"
            )
            item["followup_24h_draft"] = ""
            item["missing_info_checklist"] = ["Optional: add a trusted partner referral name before sending"]
            counts["out_of_area"] += 1
            counts["drafts_ready"] += 1

        # 6. Urgent vs Standard service lead
        else:
            is_urgent = matches_any(msg, URGENT_PATTERNS)
            is_quote = matches_any(msg, QUOTE_PATTERNS)
            no_voicemail = (lead.get("source") == "missed_call_no_voicemail") or (not msg)

            if is_urgent:
                item["category"] = "URGENT_SERVICE"
                item["action"] = "APPROVE_PRIORITY_REPLY"
                item["reason"] = "Time-sensitive home comfort or leak issue."
            else:
                item["category"] = "STANDARD_LEAD"
                item["action"] = "APPROVE_STANDARD_REPLY"
                item["reason"] = "Missed call without voicemail." if no_voicemail else ("Quote/replacement inquiry (no price invented)." if is_quote else "Standard service request.")

            timing_line = (
                f"We are currently closed ({hours_label}), so we will follow up first thing next business morning."
                if after_hours
                else "We are wrapping up a job right now—can we call you back shortly to get this looked at?"
            )

            if no_voicemail:
                item["immediate_sms_draft"] = (
                    f"Hi, sorry we missed your call at {biz_name}! {timing_line} "
                    f"Reply here with what you need help with or a good time to call."
                )
                item["immediate_email_draft"] = ""
                item["followup_24h_draft"] = (
                    f"Hi, just following up on the missed call to {biz_name} yesterday. "
                    f"Still need a hand with heating or plumbing? Reply anytime and we will get you taken care of."
                )
                item["missing_info_checklist"] = ["Caller name", "What issue they need help with", "ZIP code / address"]
            elif is_quote:
                item["immediate_sms_draft"] = (
                    f"Hi {fname}, thanks for reaching out to {biz_name} about your system replacement! "
                    f"Because pricing depends on your current setup, we do a quick walkthrough first—what day works for a 10-min call?"
                )
                item["immediate_email_draft"] = (
                    f"Subject: Your replacement inquiry — {biz_name}\n\n"
                    f"Hi {fname},\n\n"
                    f"Thanks for reaching out to {biz_name} about replacing your system. "
                    f"We avoid guessing prices sight-unseen because ductwork, electrical, and sizing make a big difference. "
                    f"{timing_line}\n\n"
                    f"If you reply with a couple of good times for a quick 10-minute call, we will get an on-site estimate scheduled.\n\n"
                    f"— {biz_name}"
                )
                item["followup_24h_draft"] = (
                    f"Hi {fname}, just checking in on your replacement question from yesterday. "
                    f"Happy to set up a quick call whenever it is convenient—no pressure either way. — {biz_name}"
                )
                item["missing_info_checklist"] = ["Current fuel type (gas vs electric)", "Best phone number for a 10-min call", "Target timeline"]
            else:
                topic = "your urgent issue" if is_urgent else "your request"
                item["immediate_sms_draft"] = (
                    f"Hi {fname}, sorry we missed you at {biz_name}! Got your note about {topic}. "
                    f"{timing_line} Reply YES or a better time."
                )
                item["immediate_email_draft"] = (
                    f"Subject: Quick reply from {biz_name}\n\n"
                    f"Hi {fname},\n\n"
                    f"Thanks for reaching out to {biz_name}—we received your message about {topic}. "
                    f"{timing_line}\n\n"
                    f"Just reply to this email with a good time to reach you and your street address if you would like to get on the schedule.\n\n"
                    f"— {biz_name}"
                )
                item["followup_24h_draft"] = (
                    f"Hi {fname}, just checking in on your message to {biz_name} from yesterday. "
                    f"Still need someone to take a look? Reply here anytime and we will get you on the schedule."
                )
                item["missing_info_checklist"] = ["Confirm street address", "Best callback window", "Any photos or shutoff status"]

            counts["drafts_ready"] += 1

        violations = validate_draft_guardrails(
            item["immediate_sms_draft"],
            item["immediate_email_draft"],
            item["followup_24h_draft"],
        )
        item["guardrail_violations"] = violations
        counts["guardrail_violations"] += len(violations)
        results.append(item)

    return {
        "notice": payload.get("notice", "EXAMPLE / SYNTHETIC TEST DATA"),
        "business_name": biz_name,
        "summary": counts,
        "items": results,
    }


def render_approval_queue_md(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# Approval Queue — {report['business_name']}",
        "",
        f"> **{report['notice']}**",
        "> **Human-Approval Boundary:** Nothing has been sent (auto_sent = 0). Review each draft below and approve, edit, or skip.",
        "",
        f"- **Leads reviewed:** {s['total_input']}",
        f"- **Drafts ready for approval:** {s['drafts_ready']} (including {s['safety_emergencies']} safety emergency, {s['out_of_area']} out-of-area decline)",
        f"- **Skipped automatically:** {s['spam_skipped']} spam/vendor, {s['duplicates_merged']} duplicate, {s['invalid_contact']} invalid contact (flagged for manual check)",
        f"- **Guardrail violations:** {s['guardrail_violations']}",
        "",
        "---",
        "",
    ]
    for it in report["items"]:
        lines.append(f"## {it['id']} — {it['caller_name']} [{it['category']}]")
        lines.append(f"- **Action:** {it['action']} | **After hours:** {'Yes' if it['after_hours'] else 'No'} | **Auto-sent:** No")
        lines.append(f"- **Why:** {it['reason']}")
        if it["immediate_sms_draft"]:
            lines.append(f"- **Immediate SMS Draft ({len(it['immediate_sms_draft'])} chars):**")
            lines.append(f"  > {it['immediate_sms_draft']}")
        if it["followup_24h_draft"]:
            lines.append(f"- **24-Hour Follow-Up Draft (only if no reply):**")
            lines.append(f"  > {it['followup_24h_draft']}")
        if it["missing_info_checklist"]:
            lines.append(f"- **Ask on callback:** {', '.join(it['missing_info_checklist'])}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft-only missed-call & new-lead follow-up helper ($0, offline).")
    parser.add_argument("input_json", help="Path to leads JSON file")
    parser.add_argument("--out-dir", default="out", help="Directory for approval_queue.md and triage_report.json")
    args = parser.parse_args()

    with open(args.input_json, "r", encoding="utf-8") as f:
        payload = json.load(f)

    report = process_leads(payload)
    os.makedirs(args.out_dir, exist_ok=True)

    json_path = os.path.join(args.out_dir, "triage_report.json")
    md_path = os.path.join(args.out_dir, "approval_queue.md")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_approval_queue_md(report))

    s = report["summary"]
    print(f"Processed {s['total_input']} leads -> {s['drafts_ready']} drafts ready | "
          f"{s['safety_emergencies']} safety emergency | {s['spam_skipped']} spam skipped | "
          f"{s['duplicates_merged']} duplicate merged | {s['invalid_contact']} invalid contact | "
          f"auto_sent={s['auto_sent']} | guardrail_violations={s['guardrail_violations']}")


if __name__ == "__main__":
    main()
