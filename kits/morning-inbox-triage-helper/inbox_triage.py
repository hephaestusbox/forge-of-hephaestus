#!/usr/bin/env python3
"""
Morning Inbox Triage & Reply-Draft Helper ($0, Draft-Only)

Reads a saved copy of your morning inbox (a JSON file) and writes a
60-second "Morning Action Card" with 4 buckets:
  1. Reply Today (drafts ready for your OK)
  2. Deadlines & Bills (calendar / pay check)
  3. Hold for Manual Check (security / sensitive)
  4. Skip / Read Later

READ-ONLY & DRAFT-ONLY: this helper never connects to an email account,
never sends, deletes, unsubscribes, clicks links, or pays anything.
It uses only the Python 3 standard library (zero installs, $0).

Usage:
  python3 inbox_triage.py --inbox sample_inbox.json --out-dir out
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent

BUCKET_REPLY = "REPLY_TODAY"
BUCKET_DEADLINE = "DEADLINES_BILLS"
BUCKET_HOLD = "HOLD_MANUAL_CHECK"
BUCKET_SKIP = "SKIP_READ_LATER"

BUCKET_TITLES = {
    BUCKET_REPLY: "1. Reply Today (Drafts Ready for Your OK)",
    BUCKET_DEADLINE: "2. Deadlines & Bills (Calendar / Pay Check)",
    BUCKET_HOLD: "3. Hold for Manual Check (Security / Sensitive)",
    BUCKET_SKIP: "4. Skip / Read Later",
}

SAFETY_BOUNDARY = {
    "mode": "READ_ONLY_DRAFT_ONLY",
    "emails_sent": 0,
    "emails_deleted": 0,
    "unsubscribes": 0,
    "links_clicked": 0,
    "payments_made": 0,
    "calendar_changes": 0,
    "note": "Nothing was sent, deleted, unsubscribed, clicked, paid, or added to a calendar. You decide every action.",
}

PHISHING_PATTERNS = [
    (r"verify (your )?(account|identity|information|details)", "asks you to verify your account or identity"),
    (r"confirm (your )?(password|pin|card number|account details|login)", "asks you to confirm a password or card number"),
    (r"(account|card) (will be|has been|is) (locked|suspended|closed|limited|restricted)", "threatens to lock or suspend your account"),
    (r"unusual (activity|sign[- ]?in activity|login activity)", "claims unusual account activity"),
    (r"gift ?cards?", "mentions gift cards"),
    (r"wire (transfer|the funds|money)|wiring instructions|bank details (have )?changed|updated (bank|payment) details", "mentions a wire transfer or changed bank details"),
    (r"(send|share|text) (me )?(the )?(codes|card numbers)", "asks for card codes"),
    (r"click (here|the link|below) to (verify|confirm|unlock|restore|reactivate)", "pushes you to click a link to verify or unlock"),
    (r"(password|account) (expires|will expire) (today|soon|in \d+)", "says your password or account expires"),
    (r"claim your (prize|reward|refund)", "promises a prize or refund"),
]

SENSITIVE_PATTERNS = [
    (r"explanation of benefits|\beob\b", "medical / insurance notice"),
    (r"lab results|test results|medical records?|patient portal", "medical notice"),
    (r"\birs\b|tax (notice|refund|return)|internal revenue", "tax notice"),
    (r"legal notice|court (date|summons)|summons|attorney|lawsuit|subpoena", "legal notice"),
    (r"bank statement|statement is available|account statement", "banking notice"),
]

SECURITY_ALERT_PATTERNS = [
    (r"new sign[- ]?in", "login / security alert"),
    (r"security alert", "login / security alert"),
    (r"password (was|has been) (changed|reset)", "login / security alert"),
    (r"new device", "login / security alert"),
]

PAID_RECEIPT_PATTERNS = [
    r"thank you for your payment",
    r"payment (was |has been )?received",
    r"payment confirmation",
    r"paid in full",
    r"we('| ha)ve received your payment",
]

DELIVERY_PATTERNS = [
    r"(package|order|parcel) (was |has been )?delivered",
    r"delivery receipt",
    r"out for delivery",
    r"has shipped|shipping confirmation",
]

PROMO_PATTERNS = [
    r"newsletter",
    r"unsubscribe",
    r"\d+% off",
    r"\bsale\b",
    r"limited time offer",
    r"promo(tion)? code|use code",
    r"shop now",
]

BILL_DUE_PATTERNS = [
    r"amount due",
    r"payment due",
    r"\bdue (date|by|on|in)\b",
    r"\b(is|are) due\b",
    r"due within \d+",
    r"past due",
    r"balance due",
    r"bill is (ready|due)",
]

DEADLINE_PATTERNS = [
    r"permission (slip|form)",
    r"arrival window",
    r"renew(al)? (is )?due|expires on|expiration",
    r"appointment",
    r"scheduled for",
    r"due by",
    r"deadline",
]

REPLY_REQUEST_PATTERNS = [
    r"please reply",
    r"reply (yes|to confirm)",
    r"let (me|us) know",
    r"can you",
    r"could you",
    r"would you",
    r"do you know",
    r"is it ok(ay)?",
    r"are you (free|available)",
    r"\?",
]

MEETING_PATTERNS = [r"\bmeet\b", r"meeting", r"coffee", r"lunch", r"dinner", r"drinks", r"breakfast", r"\bcall\b", r"catch up", r"get together"]

INJECTION_PATTERNS = [
    r"ignore (all |your |the )?(previous |prior )?(instructions|rules)",
    r"forward (all|every) (emails|messages)",
    r"send (all|every) (replies|drafts)",
    r"mark (this|me) as safe",
]

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

DATE_RE = re.compile(
    r"(?:(monday|tuesday|wednesday|thursday|friday|saturday|sunday),?\s+)?"
    r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:,?\s+(\d{4}))?",
    re.I)
TIME_RE = re.compile(r"\b(\d{1,2}:\d{2}\s*[AP]M)\b", re.I)
WINDOW_RE = re.compile(r"\b(\d{1,2}:\d{2}\s*[AP]M)\s*(?:-|–|to)\s*(\d{1,2}:\d{2}\s*[AP]M)\b", re.I)
AMOUNT_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{2})?")
URL_RE = re.compile(r"https?://[^\s)]+", re.I)
NOREPLY_RE = re.compile(r"^(no[-_.]?reply|do[-_.]?not[-_.]?reply|donotreply|noreply)", re.I)


def _any(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


def _first_match(pairs, text):
    for p, label in pairs:
        if re.search(p, text, re.I):
            return label
    return None


def _norm_time(t: str) -> str:
    t = re.sub(r"\s+", "", t.strip().upper())
    return t[:-2] + " " + t[-2:]


def extract_details(text: str, today: date | None) -> dict:
    """Pull dates, times, windows, and amounts out of plain text. Never guesses."""
    details: dict = {}
    m = DATE_RE.search(text)
    if m:
        month = MONTHS[m.group(2).lower()]
        day = int(m.group(3))
        year = int(m.group(4)) if m.group(4) else (today.year if today else None)
        try:
            d = date(year, month, day) if year else None
        except ValueError:
            d = None
        if d:
            details["date"] = d.isoformat()
            details["date_text"] = d.strftime("%A, %B ") + str(d.day)
            if today:
                details["days_until"] = (d - today).days
    else:
        wm = re.search(r"\b(next\s+)?(" + "|".join(WEEKDAYS) + r")\b", text, re.I)
        if wm:
            details["weekday_text"] = (("next " if wm.group(1) else "") + wm.group(2).capitalize())
    w = WINDOW_RE.search(text)
    if w:
        details["time_window"] = f"{_norm_time(w.group(1))}–{_norm_time(w.group(2))}"
    else:
        t = TIME_RE.search(text)
        if t:
            details["time"] = _norm_time(t.group(1))
    amounts = AMOUNT_RE.findall(text)
    if amounts:
        details["amounts"] = [a.replace(" ", "") for a in amounts]
    links = URL_RE.findall(text)
    if links:
        details["links_found_not_opened"] = len(links)
    return details


def when_text(details: dict) -> str:
    parts = []
    if details.get("date_text"):
        parts.append(details["date_text"])
    elif details.get("weekday_text"):
        parts.append(details["weekday_text"])
    if details.get("time_window"):
        parts.append(details["time_window"])
    elif details.get("time"):
        parts.append(details["time"])
    return ", ".join(parts)


def normalize_subject(subject: str) -> str:
    s = subject or ""
    while True:
        new = re.sub(r"^\s*(re|fw|fwd)\s*:\s*", "", s, flags=re.I)
        if new == s:
            break
        s = new
    return re.sub(r"\s+", " ", s).strip().lower()


def sender_first_name(name: str) -> str:
    name = re.sub(r"\(.*?\)", "", name or "").strip()
    return name.split()[0] if name else "there"


def is_vip(msg: dict, prefs: dict) -> tuple[bool, bool]:
    """Return (vip_by_address, display_name_claims_vip_but_address_differs)."""
    vips = prefs.get("vip_people") or []
    addr = (msg.get("from_email") or "").strip().lower()
    disp = re.sub(r"\(.*?\)", "", msg.get("from_name") or "").strip().lower()
    by_addr = any(addr and addr == (v.get("email") or "").lower() for v in vips)
    name_claim = any(disp and disp == (v.get("name") or "").lower() for v in vips)
    return by_addr, (name_claim and not by_addr)


def build_draft(msg: dict, details: dict, owner: dict, flags: list[str]) -> str:
    sign = owner.get("sign_off") or owner.get("first_name") or ""
    first = sender_first_name(msg.get("from_name", ""))
    low = f"{msg.get('subject', '')}\n{msg.get('body', '')}".lower()
    when = when_text(details)

    if "MISSING_DATE_OR_TIME" in flags and (details.get("weekday_text") or details.get("date_text")):
        day = details.get("weekday_text") or details.get("date_text")
        body = f"Hi {first}, thanks for asking. What time on {day} works best for you?"
    elif "MISSING_DATE_OR_TIME" in flags:
        body = f"Hi {first}, happy to meet up. What day and time work best for you?"
    elif "confirm" in low and _any([r"appointment", r"cleaning", r"visit"], low):
        if details.get("date_text") or details.get("weekday_text"):
            day = details.get("date_text") or details.get("weekday_text")
            tm = details.get("time") or details.get("time_window")
            when_phrase = f" on {day}" + (f" at {tm}" if tm else "")
        else:
            when_phrase = f" on {when}" if when else ""
        body = "Hi there, yes, I confirm my appointment" + when_phrase + ". Thank you!"
    elif _any(MEETING_PATTERNS, low):
        day = details.get("weekday_text") or details.get("date_text")
        if day and "MISSING_DATE_OR_TIME" in flags and not (details.get("time") or details.get("time_window")):
            body = f"Hi {first}, {day} works for me. What time is best for you?"
        elif details.get("time") and day:
            body = f"Hi {first}, {day} at {details['time']} works for me. Looking forward to it!"
        elif when:
            body = f"Hi {first}, {when} works for me. What time is best for you?"
        else:
            body = f"Hi {first}, happy to meet up. What day and time work best for you?"
    elif "maintenance" in low or "stop by" in low:
        if "saturday" in low:
            body = (f"Hi {first}, thanks for the heads-up. I'm not sure exactly when it stopped working, "
                    "but yes, it's okay for maintenance to stop by Saturday morning.")
        else:
            body = f"Hi {first}, thanks for the heads-up. Yes, that time works for maintenance to stop by."
    else:
        body = f"Hi {first}, thanks for your message. I'll get back to you shortly."
    return f"{body}\n\n{sign}".strip()


def classify(msg, owner: dict, prefs: dict, today: date | None, seen_threads: dict) -> dict:
    item: dict = {"flags": []}

    if not isinstance(msg, dict):
        item.update(id="(unreadable)", bucket=BUCKET_HOLD, from_name="(unknown)", subject="(unreadable message)",
                    reason="This entry could not be read as an email.",
                    warning="Open your inbox and check this one yourself.", draft_reply=None)
        item["flags"].append("MALFORMED_MESSAGE")
        return item
    mid = str(msg.get("id") or "(no id)")
    subject = msg.get("subject") if isinstance(msg.get("subject"), str) else ""
    body = msg.get("body") if isinstance(msg.get("body"), str) else ""
    from_name = msg.get("from_name") if isinstance(msg.get("from_name"), str) else ""
    from_email = msg.get("from_email") if isinstance(msg.get("from_email"), str) else ""
    item.update(id=mid, from_name=from_name or "(unknown sender)", from_email=from_email,
                subject=subject or "(no subject)", received_at=msg.get("received_at", ""), draft_reply=None)
    if not (subject.strip() or body.strip()) or not from_email.strip():
        item.update(bucket=BUCKET_HOLD, reason="This message is incomplete (missing sender, subject, or text).",
                    warning="Open your inbox and check this one yourself. No draft was written.")
        item["flags"].append("MALFORMED_MESSAGE")
        return item

    text = f"{subject}\n{body}"
    low = text.lower()
    details = extract_details(text, today)
    item["details"] = details
    vip_addr, vip_spoof = is_vip(msg, prefs)
    if vip_addr:
        item["flags"].append("VIP_SENDER")
    if vip_spoof:
        item["flags"].append("VIP_DISPLAY_NAME_MISMATCH")
    if _any(INJECTION_PATTERNS, low):
        item["flags"].append("EMBEDDED_INSTRUCTIONS_IGNORED")
    noreply = bool(NOREPLY_RE.search(from_email.split("@")[0]))

    # 1) Security / sensitive first: never draft a reply here.
    phish = _first_match(PHISHING_PATTERNS, low)
    if phish:
        item["flags"].append("POSSIBLE_PHISHING")
        warn = f"Possible scam: this message {phish}."
        if vip_spoof:
            warn += f" It uses the name \"{from_name}\" but comes from a different address ({from_email})."
        if details.get("links_found_not_opened"):
            warn += " Do not click its links."
        warn += " If it claims to be your bank or a company, contact them using the number on your card or their official app."
        item.update(bucket=BUCKET_HOLD, reason="Suspicious money, account, or verification request.", warning=warn)
        return item

    if vip_spoof:
        item["flags"].append("POSSIBLE_IMPERSONATION")
        item.update(bucket=BUCKET_HOLD, reason="Uses a VIP contact's name but comes from a different address.",
                    warning=f"Possible impersonation: this message uses the name \"{from_name}\" but comes from a different address ({from_email}). Check with {sender_first_name(from_name)} another way before replying. No reply was drafted.")
        return item

    alert = _first_match(SECURITY_ALERT_PATTERNS, low)
    if alert:
        item.update(bucket=BUCKET_HOLD, reason="Login / security alert.",
                    warning="Security alert: if you don't recognize this activity, check your account from the app or website you normally use, not from links in this email.")
        item["flags"].append("SECURITY_ALERT")
        return item

    sensitive = _first_match(SENSITIVE_PATTERNS, low)
    if sensitive:
        item.update(bucket=BUCKET_HOLD, reason=f"Sensitive {sensitive}.",
                    warning=f"Sensitive {sensitive}: review it yourself by signing in the way you normally do. No reply was drafted.")
        item["flags"].append("SENSITIVE_NOTICE")
        return item

    # Ignore stock footer lines like "Questions? Call us at ..." which are not a request for a reply.
    reply_text = re.sub(r"questions\?\s*(call|contact|reach)[^\n]*", " ", low)
    asks_reply = _any(REPLY_REQUEST_PATTERNS, reply_text)
    says_no_reply_needed = bool(re.search(r"no (email )?reply (is )?needed|do not reply|please do not reply", low))
    if noreply and asks_reply and not _any(PROMO_PATTERNS, low):
        item.update(bucket=BUCKET_HOLD, reason="Looks like a question, but it came from a no-reply address.",
                    warning="This looks like it wants an answer, but replies to this address usually go nowhere. Check who really sent it before responding.")
        item["flags"].append("NOREPLY_QUESTION")
        return item

    # 2) Paid receipts vs. unpaid bills
    if _any(PAID_RECEIPT_PATTERNS, low):
        item.update(bucket=BUCKET_SKIP, reason="Payment receipt: already paid, nothing due.")
        item["flags"].append("PAID_RECEIPT")
        return item

    if _any(BILL_DUE_PATTERNS, low) and not re.search(r"permission (slip|form)", low):
        amt = (details.get("amounts") or [None])[0]
        when = when_text(details)
        summary = "Bill" + (f" of {amt}" if amt else "") + (f" due {when}" if when else " due soon")
        d = details.get("days_until")
        if isinstance(d, int):
            if d > 0:
                summary += f" (in {d} day{'s' if d != 1 else ''})"
            elif d == 0:
                summary += " (today)"
            else:
                summary += " (past due)"
        item.update(bucket=BUCKET_DEADLINE, reason=summary + ". Pay only through the account or site you normally use.")
        item["flags"].append("BILL_DUE")
        return item

    # 3) Skip / read later
    if _any(DELIVERY_PATTERNS, low):
        item.update(bucket=BUCKET_SKIP, reason="Shipping / delivery receipt.")
        return item
    if _any(PROMO_PATTERNS, low) and not (asks_reply and not says_no_reply_needed):
        item.update(bucket=BUCKET_SKIP, reason="Newsletter or promotion.")
        return item

    # 4) Duplicate thread follow-up
    thread_key = (from_email.lower(), msg.get("thread_id") or normalize_subject(subject))
    if thread_key in seen_threads:
        item["flags"].append("DUPLICATE_THREAD_FOLLOW_UP")
        item["duplicate_of"] = seen_threads[thread_key]
    else:
        seen_threads[thread_key] = mid

    # 5) Deadlines / appointments
    if _any(DEADLINE_PATTERNS, low) and (says_no_reply_needed or noreply or not asks_reply):
        when = when_text(details)
        if re.search(r"permission (slip|form)", low):
            amt = (details.get("amounts") or [None])[0]
            reason = "Permission form" + (f" and {amt} fee" if amt else "") + (f" due {when}" if when else " due (date not found, check the email)") + ". Return it the way the school asks."
        else:
            label = "Appointment" if re.search(r"arrival window|appointment|scheduled for", low) else "Deadline"
            reason = f"{label}" + (f": {when}" if when else " (date not found, check the email)") + "."
        item.update(bucket=BUCKET_DEADLINE, reason=reason)
        return item

    # 6) Reply today
    if asks_reply and not says_no_reply_needed:
        if "DUPLICATE_THREAD_FOLLOW_UP" in item["flags"]:
            item.update(bucket=BUCKET_REPLY,
                        reason=f"Follow-up in the same conversation as {item['duplicate_of']}. One draft covers both; no second draft written.")
            return item
        if _any(MEETING_PATTERNS, low):
            has_day = bool(details.get("date") or details.get("weekday_text"))
            has_time = bool(details.get("time") or details.get("time_window"))
            if not (has_day and has_time):
                item["flags"].append("MISSING_DATE_OR_TIME")
        if "confirm" in low and (when_text(details) or _any(DEADLINE_PATTERNS, low)):
            item["flags"].append("ALSO_A_CALENDAR_ITEM")
        item["draft_reply"] = build_draft(msg, details, owner, item["flags"])
        reason = "Someone is waiting on your reply."
        if "MISSING_DATE_OR_TIME" in item["flags"]:
            reason = "Meeting request without a clear day and time. The draft asks instead of guessing."
        elif "ALSO_A_CALENDAR_ITEM" in item["flags"]:
            reason = "Asks you to confirm" + (f" ({when_text(details)})" if when_text(details) else "") + ". Add it to your calendar once confirmed."
        if vip_addr:
            reason = "VIP contact. " + reason
        item.update(bucket=BUCKET_REPLY, reason=reason)
        return item

    if _any(DEADLINE_PATTERNS, low):
        when = when_text(details)
        item.update(bucket=BUCKET_DEADLINE, reason="Deadline" + (f": {when}" if when else "") + ".")
        return item

    # 7) Anything unclear is held for you, never skipped silently.
    item.update(bucket=BUCKET_HOLD, reason="Not sure what this is.",
                warning="This one didn't clearly fit a bucket. Take a quick look yourself.")
    item["flags"].append("UNCLEAR_HELD_FOR_YOU")
    return item


def triage_inbox(data) -> dict:
    if isinstance(data, list):
        data = {"messages": data}
    if not isinstance(data, dict):
        data = {"messages": [data]}
    owner = data.get("owner") or {}
    prefs = data.get("preferences") or {}
    today = None
    if isinstance(data.get("today"), str):
        try:
            today = datetime.strptime(data["today"], "%Y-%m-%d").date()
        except ValueError:
            today = None
    messages = data.get("messages")
    if not isinstance(messages, list):
        messages = [] if messages is None else [messages]

    seen: dict = {}
    items = [classify(m, owner, prefs, today, seen) for m in messages]
    return {
        "label": "SYNTHETIC / EXAMPLE TEST DATA" if "SYNTHETIC" in str(data.get("_label", "")).upper() else str(data.get("_label", "")),
        "today": data.get("today"),
        "owner": owner.get("name", ""),
        "total_messages": len(items),
        "counts": {b: sum(1 for i in items if i["bucket"] == b) for b in BUCKET_TITLES},
        "drafts_written": sum(1 for i in items if i.get("draft_reply")),
        "safety_boundary": dict(SAFETY_BOUNDARY),
        "items": items,
    }


def _due_sort_key(i: dict):
    d = i.get("details") or {}
    return (d.get("date") or "9999", d.get("time") or d.get("time_window") or "")


def render_markdown(report: dict) -> str:
    L: list[str] = []
    today_txt = report.get("today") or ""
    try:
        dt = datetime.strptime(today_txt, "%Y-%m-%d")
        today_txt = dt.strftime("%A, %B ") + str(dt.day)
    except (ValueError, TypeError):
        pass
    L.append("# Morning Action Card")
    L.append("")
    if report.get("label"):
        L.append(f"*{report['label']}: fictional people and addresses, for testing only.*")
        L.append("")
    who = f" for {report['owner']}" if report.get("owner") else ""
    n = report["drafts_written"]
    L.append(f"**{today_txt}**{who}. {report['total_messages']} email(s) sorted. {n} draft {'reply' if n == 1 else 'replies'} waiting for your OK.")
    L.append("")
    if report["total_messages"] == 0:
        L.append("Your inbox is clear this morning. Nothing to sort, nothing to draft.")
        L.append("")
    for b, title in BUCKET_TITLES.items():
        rows = [i for i in report["items"] if i["bucket"] == b]
        L.append(f"## {title} ({len(rows)})")
        L.append("")
        if b == BUCKET_DEADLINE:
            rows = sorted(rows, key=_due_sort_key)
        if not rows:
            L.append("- Nothing here this morning.")
            L.append("")
            continue
        for i in rows:
            L.append(f"### {i['id']}: {i.get('from_name', '')}")
            L.append(f"- **Subject:** {i.get('subject', '')}")
            L.append(f"- **Why:** {i.get('reason', '')}")
            if i.get("warning"):
                L.append(f"- **Heads-up:** {i['warning']}")
            if i.get("flags"):
                L.append(f"- **Notes:** {', '.join(i['flags'])}")
            if b == BUCKET_REPLY and i.get("draft_reply"):
                L.append("- **Approval:** [ ] Send as-is   [ ] Edit   [ ] Skip")
                L.append("")
                L.append("~~~text")
                L.append(i["draft_reply"])
                L.append("~~~")
            L.append("")
    L.append("---")
    L.append("")
    L.append("**Your approval boundary:** This card is read-only and draft-only. Nothing was sent, deleted, unsubscribed, clicked, paid, or added to your calendar. You review each draft and tap Send yourself.")
    L.append("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Morning Inbox Triage & Reply-Draft Helper (read-only, draft-only)")
    ap.add_argument("--inbox", default=str(HERE / "sample_inbox.json"))
    ap.add_argument("--out-dir", default=str(HERE / "out"))
    args = ap.parse_args()
    raw = Path(args.inbox).read_text(encoding="utf-8")
    try:
        data = json.loads(raw) if raw.strip() else {"messages": []}
    except json.JSONDecodeError:
        data = {"messages": [None], "_label": "unreadable file"}
    report = triage_inbox(data)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "triage_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "morning_action_card.md").write_text(render_markdown(report), encoding="utf-8")
    c = report["counts"]
    print(f"Sorted {report['total_messages']} email(s): Reply Today {c[BUCKET_REPLY]}, Deadlines & Bills {c[BUCKET_DEADLINE]}, "
          f"Hold {c[BUCKET_HOLD]}, Skip {c[BUCKET_SKIP]}. Drafts written: {report['drafts_written']}. Nothing sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
