#!/usr/bin/env python3
"""
Appointment Reminder & No-Show Rebooking Helper ($0, Offline, Draft-Only)

Reads a local schedule JSON file and produces:
  1) A plain-English Front Desk Action Sheet (Markdown)
  2) A structured JSON summary for audit/verification

Strictly offline and draft-only: contains zero network, email, SMS, or
calendar-editing code. Nothing is ever sent without a person approving it.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

SENSITIVE_KEYWORDS = (
    "pain",
    "swelling",
    "bleeding",
    "emergency",
    "urgent",
    "post-op complication",
    "upset",
    "angry",
    "complaint",
    "dispute",
    "refund",
    "lawyer",
    "attorney",
    "do not text",
    "do not contact",
    "stop texting",
    "opted out",
)

SAFE_PREP_PATTERN = re.compile(
    r"\b(arrive|insurance|photo id|forms|paperwork|fasting|bring)\b",
    re.IGNORECASE,
)


def norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def first_name(full_name: str) -> str:
    cleaned = norm(full_name)
    return cleaned.split(" ")[0] if cleaned else "there"


def find_sensitive_reason(notes: str) -> str | None:
    low = norm(notes).lower()
    if not low:
        return None
    hits = [kw for kw in SENSITIVE_KEYWORDS if kw in low]
    if not hits:
        return None
    return f"Sensitive note flagged ({', '.join(hits[:3])}) — handle with a personal call"


def safe_prep_line(notes: str) -> str:
    cleaned = norm(notes)
    if not cleaned:
        return ""
    if SAFE_PREP_PATTERN.search(cleaned):
        return f" Quick note: {cleaned}"
    return ""


def process_schedule(data: dict[str, Any]) -> dict[str, Any]:
    biz = data.get("business", {})
    biz_name = norm(biz.get("name")) or "Our Office"
    biz_phone = norm(biz.get("phone")) or "our front desk"
    sign_off = norm(biz.get("sign_off")) or biz_name
    threshold = int(biz.get("repeat_noshow_hold_threshold", 2))
    run_date = norm(data.get("run_date"))
    tomorrow_date = norm(data.get("tomorrow_date"))
    global_slots = [norm(s) for s in data.get("available_rebook_slots", []) if norm(s)]

    buckets: dict[str, list[dict[str, Any]]] = {
        "REMINDER_DRAFT": [],
        "NOSHOW_REBOOK_DRAFT": [],
        "HOLD_FOR_FRONT_DESK": [],
        "SKIP_ALREADY_SET": [],
    }

    seen_keys: set[tuple[str, str, str]] = set()

    for raw in data.get("appointments", []):
        apt_id = norm(raw.get("id")) or "unknown"
        name = norm(raw.get("patient_name"))
        date = norm(raw.get("date"))
        time = norm(raw.get("time"))
        service = norm(raw.get("service")) or "appointment"
        provider = norm(raw.get("provider"))
        status = norm(raw.get("status")).lower()
        channel = norm(raw.get("preferred_channel")).lower() or "sms"
        phone = norm(raw.get("phone"))
        email = norm(raw.get("email"))
        opted_out_sms = bool(raw.get("opted_out_sms", False))
        prior_no_shows = int(raw.get("prior_no_shows", 0) or 0)
        already_rebooked = bool(raw.get("already_rebooked", False))
        use_open_slots = bool(raw.get("use_open_slots", True))
        notes = norm(raw.get("notes"))

        dedupe_key = (name.lower(), date, time.lower())
        if dedupe_key in seen_keys:
            buckets["SKIP_ALREADY_SET"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": "Duplicate entry for the same person and time — skipped so they are not messaged twice.",
                    "draft": None,
                }
            )
            continue
        seen_keys.add(dedupe_key)

        if status == "confirmed":
            buckets["SKIP_ALREADY_SET"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": "Already confirmed — no reminder needed.",
                    "draft": None,
                }
            )
            continue

        if status == "cancelled_by_patient":
            buckets["SKIP_ALREADY_SET"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": "Cancelled in advance by patient — skipped from tomorrow's reminders.",
                    "draft": None,
                }
            )
            continue

        if already_rebooked and status in ("no_show", "late_cancel"):
            buckets["SKIP_ALREADY_SET"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": "Already rebooked — skipped so they do not get a missed-visit message.",
                    "draft": None,
                }
            )
            continue

        sensitive_reason = find_sensitive_reason(notes)
        if sensitive_reason:
            buckets["HOLD_FOR_FRONT_DESK"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": sensitive_reason,
                    "draft": None,
                }
            )
            continue

        if status in ("no_show", "late_cancel") and prior_no_shows >= threshold:
            buckets["HOLD_FOR_FRONT_DESK"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": f"Repeat no-show ({prior_no_shows} prior missed visits, threshold {threshold}) — hold for a personal call / policy check.",
                    "draft": None,
                }
            )
            continue

        if channel == "sms" and opted_out_sms:
            buckets["HOLD_FOR_FRONT_DESK"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "reason": "Opted out of SMS (STOP) — never draft a text. Call only if needed.",
                    "draft": None,
                }
            )
            continue

        target_contact = email if channel == "email" else phone
        if not target_contact:
            if channel == "sms" and email:
                channel = "email"
                target_contact = email
            elif channel == "email" and phone and not opted_out_sms:
                channel = "sms"
                target_contact = phone
            else:
                buckets["HOLD_FOR_FRONT_DESK"].append(
                    {
                        "id": apt_id,
                        "patient_name": name,
                        "date": date,
                        "time": time,
                        "service": service,
                        "reason": "Missing phone and email — look up contact info manually.",
                        "draft": None,
                    }
                )
                continue

        fname = first_name(name)

        if status == "scheduled" and (not tomorrow_date or date == tomorrow_date):
            prep = safe_prep_line(notes)
            if channel == "email":
                subject = f"Reminder: Your {service} tomorrow at {time} — {biz_name}"
                prov_txt = f" with {provider}" if provider else ""
                body = (
                    f"Hi {fname},\n\n"
                    f"Friendly reminder about your {service} tomorrow ({date}) at {time}"
                    f"{prov_txt} at {biz_name}.{prep}\n\n"
                    f"Reply CONFIRM to keep this spot, or reply RESCHEDULE (or call {biz_phone}) if you need a different time.\n\n"
                    f"Best,\n{sign_off}"
                )
            else:
                subject = None
                body = (
                    f"Hi {fname}, friendly reminder from {biz_name}: we have your {service} "
                    f"tomorrow at {time}.{prep} Reply C to confirm or R if you need a new time."
                )

            buckets["REMINDER_DRAFT"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "channel": channel,
                    "to": target_contact,
                    "subject": subject,
                    "draft": body,
                    "status": "READY_FOR_HUMAN_OK",
                }
            )
            continue

        if status in ("no_show", "late_cancel"):
            slots = global_slots if use_open_slots else []
            if slots:
                slot_text = " or ".join(slots[:2])
                body = (
                    f"Hi {fname}, sorry we missed you for your {service} today at {biz_name} — "
                    f"no worries at all, things come up! We have openings on {slot_text}. "
                    f"Want me to hold one of those for you, or would another day work better?"
                )
            else:
                body = (
                    f"Hi {fname}, sorry we missed you for your {service} today at {biz_name} — "
                    f"no worries at all, things come up! What day and time work best for you to rebook?"
                )

            buckets["NOSHOW_REBOOK_DRAFT"].append(
                {
                    "id": apt_id,
                    "patient_name": name,
                    "date": date,
                    "time": time,
                    "service": service,
                    "channel": channel,
                    "to": target_contact,
                    "used_open_slots": bool(slots),
                    "draft": body,
                    "status": "READY_FOR_HUMAN_OK",
                }
            )
            continue

        buckets["HOLD_FOR_FRONT_DESK"].append(
            {
                "id": apt_id,
                "patient_name": name,
                "date": date,
                "time": time,
                "service": service,
                "reason": f"Unrecognized status or date ({status}, {date}) — check manually.",
                "draft": None,
            }
        )

    counts = {k: len(v) for k, v in buckets.items()}
    return {
        "business_name": biz_name,
        "run_date": run_date,
        "tomorrow_date": tomorrow_date,
        "total_input_rows": len(data.get("appointments", [])),
        "counts": counts,
        "buckets": buckets,
        "human_approval_boundary": "DRAFT-ONLY. Zero messages sent, zero calendar changes made. Front desk must review and approve each draft.",
    }


def render_markdown(report: dict[str, Any]) -> str:
    c = report["counts"]
    lines = [
        f"# Front Desk Action Sheet — {report['business_name']}",
        f"**Run Date:** {report['run_date']}  |  **Tomorrow's Schedule:** {report['tomorrow_date']}",
        f"**Boundary:** {report['human_approval_boundary']}",
        "",
        "## Quick Summary",
        f"- **Tomorrow's Reminders (Drafts Ready):** {c['REMINDER_DRAFT']}",
        f"- **No-Show / Missed Rebooking (Drafts Ready):** {c['NOSHOW_REBOOK_DRAFT']}",
        f"- **Hold for Personal Call / Manual Check (No Draft):** {c['HOLD_FOR_FRONT_DESK']}",
        f"- **Already Set / Skipped (No Action):** {c['SKIP_ALREADY_SET']}",
        "",
        "---",
        "",
        "## 1. Tomorrow's Reminders (Ready for Your OK)",
    ]

    for item in report["buckets"]["REMINDER_DRAFT"]:
        lines.append(f"### {item['patient_name']} — {item['time']} ({item['service']})")
        lines.append(f"- **Channel:** {item['channel'].upper()} to {item['to']}")
        if item.get("subject"):
            lines.append(f"- **Subject:** {item['subject']}")
        quoted = item["draft"].replace("\n", "\n> ")
        lines.append(f"- **Draft:**\n> {quoted}")
        lines.append("")

    lines.extend(["---", "", "## 2. Missed / No-Show Rebooking Drafts (Ready for Your OK)"])
    for item in report["buckets"]["NOSHOW_REBOOK_DRAFT"]:
        lines.append(f"### {item['patient_name']} — Missed {item['time']} ({item['service']})")
        lines.append(f"- **Channel:** {item['channel'].upper()} to {item['to']}")
        lines.append(f"- **Draft:**\n> {item['draft']}")
        lines.append("")

    lines.extend(["---", "", "## 3. Hold for Front Desk (Personal Call / Manual Check — No Draft)"])
    for item in report["buckets"]["HOLD_FOR_FRONT_DESK"]:
        lines.append(f"- **{item['patient_name']}** ({item['date']} {item['time']}, {item['service']}): {item['reason']}")
    lines.append("")

    lines.extend(["---", "", "## 4. Already Set / Skipped (No Action Needed)"])
    for item in report["buckets"]["SKIP_ALREADY_SET"]:
        lines.append(f"- **{item['patient_name']}** ({item['date']} {item['time']}, {item['service']}): {item['reason']}")
    lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft-only appointment reminder and no-show rebooking helper.")
    parser.add_argument("--input", required=True, help="Path to schedule JSON file")
    parser.add_argument("--out-dir", required=True, help="Directory for output files")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = process_schedule(data)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "action_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out_dir / "front_desk_action_sheet.md").write_text(render_markdown(report), encoding="utf-8")


if __name__ == "__main__":
    main()
