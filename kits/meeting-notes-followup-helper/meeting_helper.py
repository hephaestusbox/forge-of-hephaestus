#!/usr/bin/env python3
"""Offline, rule-based meeting notes sorter. Drafts only. Python 3 standard library."""
import argparse
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

PRIVATE_TERMS = [
    "private", "off the record", "off-the-record", "off the-record", "confidential",
    "confidentiality", "salary", "salaries", "hr", "human resources", "disciplinary",
    "discipline", "disciplined", "unapproved pricing", "unapproved price", "unapproved prices",
    "pricing not approved", "legal", "attorney", "attorneys", "lawyer", "lawyers",
    "lawsuit", "do not share", "don't share", "dont share", "not for sharing",
    "keep this between us", "between you and me", "pay", "pay raise", "raise in pay",
    "compensation", "medical", "fire", "fired", "firing", "termination", "terminate",
    "performance review", "internal only", "owner only", "owners only", "sensitive",
    "under embargo", "not approved",
]

def word_pattern(terms):
    parts = []
    for term in sorted(terms, key=len, reverse=True):
        parts.append(re.escape(term).replace(r"\ ", r"\s+"))
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)

PRIVATE_RE = word_pattern(PRIVATE_TERMS)

MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
WEEKDAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
DATE = (
    r"(?:\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{4}"
    r"|(?:" + MONTHS + r")\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?"
    r"|(?:(?:this|next)\s+)?(?:" + WEEKDAYS + r")"
    r"|today|tomorrow|tonight)"
)
DUE_RE = re.compile(
    r"\s+(?:by|before|on|due(?:\s+on)?|deadline:?)\s+(?P<date>" + DATE + r")(?![\w/])",
    re.IGNORECASE,
)
MONTH_NUM = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

DECISION_RE = re.compile(r"^(?:decided|decision|agreed)\s*:\s*(.+)$", re.IGNORECASE)
DECISION_NATURAL_RE = re.compile(r"^we\s+(?:decided|agreed)\s+(?:to\s+)?(.+)$", re.IGNORECASE)
ACTION_RE = re.compile(r"^(?:action\s+item|action|to-do|todo)\s*:\s*(.+)$", re.IGNORECASE)
AMBIGUOUS_RE = re.compile(
    r"^(?:someone|somebody|anyone|anybody|we|everyone|the team|team)\s+"
    r"(?:should|could|might|may|must|needs?\s+to|will|has\s+to|have\s+to)\b",
    re.IGNORECASE,
)
WILL_RE = re.compile(r"^(?P<owner>[A-Za-z][A-Za-z' -]*?)\s+(?:will|is going to)\s+(?P<task>.+)$", re.IGNORECASE)

PRIVATE_START = re.compile(
    r"^\[?\s*(?:private|confidential|off[- ]the[- ]record|hr)(?:\s+(?:notes|section|start|begin))?\s*\]?\s*:?\s*$",
    re.IGNORECASE,
)
PRIVATE_END = re.compile(
    r"^\[?\s*(?:end\s+(?:of\s+)?(?:private|confidential|off[- ]the[- ]record|hr)(?:\s+(?:notes|section))?"
    r"|(?:private|confidential|off[- ]the[- ]record|hr)\s+end)\s*\]?\s*:?\s*$",
    re.IGNORECASE,
)

def clean(text):
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^(?:(?:[-*•]+|\d+[.)])\s*)+", "", text).strip()
    return text

def key_of(text):
    return clean(text).casefold().rstrip(" .!;")

def private_reason(text):
    # Treat underscores and repeated hyphens as separators for privacy detection.
    scan = clean(text).replace("_", " ")
    scan = re.sub(r"off[\s-]*the[\s-]*record", "off the record", scan, flags=re.IGNORECASE)
    m = PRIVATE_RE.search(scan)
    return m.group(0).casefold() if m else None

def valid_date(value):
    v = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            date.fromisoformat(v)
        elif re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", v):
            m, d, y = map(int, v.split("/"))
            date(y, m, d)
        else:
            m = re.fullmatch(
                r"(" + MONTHS + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?",
                v, re.IGNORECASE)
            if m:
                month = MONTH_NUM[m.group(1)[:3].lower()]
                year = int(m.group(3)) if m.group(3) else 2000  # leap year for undated Feb 29
                date(year, month, int(m.group(2)))
    except ValueError:
        return False
    return True

def capitalize(text):
    text = text.strip().rstrip(" .;")
    return text[:1].upper() + text[1:] if text else text

def canonical_owner(value, attendees):
    for a in attendees:
        if value.strip().casefold() == a.casefold():
            return a
    return None

JOINT_RE = re.compile(
    r"^(?P<owners>.+?)\s+(?:will|are going to|is going to)\s+(?P<task>.+)$",
    re.IGNORECASE,
)

def joint_action(body, attendees):
    m = JOINT_RE.match(body)
    if not m:
        return None
    names = [n.strip() for n in re.split(r"\s*(?:,|&|/|\band\b|\bor\b)\s*", m.group("owners"), flags=re.IGNORECASE)]
    if len(names) >= 2 and all(re.fullmatch(r"[A-Za-z][A-Za-z' ]*", n) for n in names) and any(canonical_owner(n, attendees) for n in names):
        return m
    return None

def parse_action(text, attendees):
    tagged = ACTION_RE.match(text)
    body = tagged.group(1).strip() if tagged else text
    structured = "|" in body and bool(re.search(r"\|\s*(?:owner|due|deadline)\s*:", body, re.IGNORECASE))

    is_action = bool(tagged or structured or AMBIGUOUS_RE.match(body))
    will = WILL_RE.match(body)
    if will:
        candidate = will.group("owner").strip()
        # Unlabeled "X will ..." is an action only for a known attendee or a simple name.
        if canonical_owner(candidate, attendees) or (
            len(candidate.split()) <= 3 and all(p[:1].isupper() for p in candidate.split())
        ):
            is_action = True
    joint = joint_action(body, attendees)
    if joint:
        is_action = True
    if not is_action:
        return None

    owner = "UNASSIGNED"
    due = "NO_DUE_DATE"
    issues = []
    task = body

    if structured:
        parts = [p.strip() for p in body.split("|")]
        task = parts[0]
        owners, dates = [], []
        for p in parts[1:]:
            field = re.match(r"^(owner|due|deadline)\s*:\s*(.*)$", p, re.IGNORECASE)
            if not field:
                issues.append("Unrecognized detail")
                continue
            name, value = field.group(1).casefold(), field.group(2).strip().rstrip(".")
            if name == "owner":
                owners.append(value)
            else:
                dates.append(value)
        if len(owners) == 1:
            owner = canonical_owner(owners[0], attendees) or "UNASSIGNED"
        elif len(owners) > 1:
            issues.append("More than one owner listed")
        if len(dates) == 1:
            v = dates[0]
            if re.fullmatch(DATE, v, re.IGNORECASE):
                if valid_date(v):
                    due = v
                else:
                    issues.append("Invalid due date")
            elif v:
                issues.append("Due date is unclear")
        elif len(dates) > 1:
            issues.append("More than one due date listed")
    else:
        matches = list(DUE_RE.finditer(body))
        if len(matches) == 1:
            m = matches[0]
            v = m.group("date")
            # A deadline must end the note. Extra trailing text may change its meaning.
            if body[m.end():].strip(" .;!") == "":
                if valid_date(v):
                    due = v
                    body = body[:m.start()].strip()
                else:
                    issues.append("Invalid due date")
                    body = body[:m.start()].strip()
            else:
                issues.append("Date or wording needs review")
        elif len(matches) > 1:
            issues.append("More than one date listed")

        task = body
        if AMBIGUOUS_RE.match(body):
            issues.append("No single person committed to this")
        elif joint_action(body, attendees):
            task = joint_action(body, attendees).group("task").strip()
            issues.append("More than one person named; confirm one owner")
        else:
            w = WILL_RE.match(body)
            if w:
                candidate = w.group("owner").strip()
                task = w.group("task").strip()
                owner = canonical_owner(candidate, attendees) or "UNASSIGNED"

    if re.search(r"\b(?:not|never|maybe|might|could|perhaps|possibly|if|unless|cancelled|canceled)\b", task, re.IGNORECASE) or "?" in text:
        if not AMBIGUOUS_RE.match(text if not tagged else tagged.group(1)):
            issues.append("Uncertain, negative, or conditional wording")

    if owner == "UNASSIGNED":
        issues.append("Missing owner")
    if due == "NO_DUE_DATE":
        issues.append("Missing due date")
    issues = list(dict.fromkeys(issues))
    return {
        "text": capitalize(task),
        "owner": owner,
        "due_date": due,
        "issues": issues,
    }

def process(data):
    if not isinstance(data, dict):
        raise ValueError("Meeting input must be an object.")
    notes = data.get("notes", [])
    if isinstance(notes, str):
        notes = notes.splitlines()
    if not isinstance(notes, list) or any(not isinstance(n, str) for n in notes):
        raise ValueError("Notes must be text or a list of text lines.")
    attendees = data.get("attendees", [])
    if not isinstance(attendees, list) or any(not isinstance(a, str) or not a.strip() for a in attendees):
        raise ValueError("Attendees must be a list of names.")

    # Split embedded newlines so every physical line is checked separately.
    lines = []
    for n in notes:
        parts = n.splitlines()
        lines.extend(parts if parts else [n])

    buckets = {
        "decisions": [],
        "action_items": [],
        "needs_clarification": [],
        "private_notes": [],
        "duplicates": [],
        "other_notes": [],
    }

    # Privacy is decided before anything else. Private sections stay private
    # until an explicit end marker; an unclosed section protects the remainder.
    scanned = []
    in_private = False
    for i, raw in enumerate(lines, 1):
        text = clean(raw)
        ident = f"n{i:02d}"
        if not text:
            scanned.append((ident, raw, "", None))
            continue
        if PRIVATE_END.fullmatch(text):
            in_private = False
            scanned.append((ident, raw, text, "private section marker"))
            continue
        if PRIVATE_START.fullmatch(text):
            in_private = True
            scanned.append((ident, raw, text, "private section marker"))
            continue
        reason = private_reason(text)
        if in_private:
            reason = "inside private section"
        scanned.append((ident, raw, text, reason))

    # An unmarked exact copy of a private note is still private.
    def content_key(text):
        t = clean(text)
        t = re.sub(r"^\[(?:private|confidential|off[- ]the[- ]record|hr)\]\s*:?\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^(?:private|confidential|off[- ]the[- ]record)\s*:\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^(?:action\s+item|action|to-do|todo|decided|decision|agreed)\s*:\s*", "", t, flags=re.IGNORECASE)
        return key_of(t)

    private_keys = {content_key(t) for _, _, t, reason in scanned if t and reason}

    seen = {}
    for ident, raw, text, reason in scanned:
        item = {"id": ident, "source": raw}
        if not text:
            buckets["other_notes"].append({**item, "text": "", "reason": "Blank line"})
            continue
        if not reason and content_key(text) in private_keys:
            reason = "copy of a private note"
        if reason:
            buckets["private_notes"].append({**item, "text": text, "reason": reason})
            continue

        decision = DECISION_RE.match(text)
        natural = DECISION_NATURAL_RE.match(text)
        if decision or natural:
            value = (decision or natural).group(1).strip()
            if "?" in value or re.search(r"\b(?:maybe|might|perhaps|possibly|unless)\b", value, re.IGNORECASE):
                bucket = "needs_clarification"
                parsed = parse_action("TODO: " + value, attendees)
                entry = {**item, **parsed}
            else:
                bucket = "decisions"
                entry = {**item, "text": capitalize(value)}
        else:
            parsed = parse_action(text, attendees)
            if parsed is None:
                buckets["other_notes"].append({**item, "text": text, "reason": "General note; not included in shared draft"})
                continue
            bucket = "needs_clarification" if parsed["issues"] else "action_items"
            entry = {**item, **parsed}

        if bucket == "decisions":
            k = ("decision", key_of(entry["text"]))
        else:
            k = ("action", key_of(entry["text"]), entry["owner"].casefold(), entry["due_date"].casefold(),
                 tuple(entry["issues"]))
        if k in seen:
            buckets["duplicates"].append({**item, "text": entry["text"], "duplicate_of": seen[k]})
        else:
            seen[k] = ident
            buckets[bucket].append(entry)

    # The same task with different owners or deadlines is a conflict.
    # Hold every version instead of presenting contradictory assignments as ready.
    groups = {}
    for bucket in ("action_items", "needs_clarification"):
        for entry in buckets[bucket]:
            groups.setdefault(key_of(entry["text"]), []).append(entry)
    conflicts = set()
    for group in groups.values():
        versions = {(e["owner"].casefold(), e["due_date"].casefold()) for e in group}
        if len(versions) > 1:
            for e in group:
                conflicts.add(e["id"])
                e["issues"].append("Conflicting owners or due dates")
    if conflicts:
        held = [e for e in buckets["action_items"] if e["id"] in conflicts]
        buckets["action_items"] = [e for e in buckets["action_items"] if e["id"] not in conflicts]
        buckets["needs_clarification"] = sorted(
            buckets["needs_clarification"] + held, key=lambda e: int(e["id"][1:])
        )

    meeting = clean(str(data.get("meeting", "Team meeting")))
    sign_off = clean(str(data.get("sign_off", "")))
    if private_reason(meeting):
        meeting = "Team meeting"
    if private_reason(sign_off):
        sign_off = ""

    shared_count = len(buckets["decisions"]) + len(buckets["action_items"]) + len(buckets["needs_clarification"])
    draft = None
    if shared_count:
        subject = "Follow-up: " + meeting
        body = ["Hi team,", "", "Thanks for joining our meeting. Here is a quick recap."]
        if buckets["decisions"]:
            body += ["", "Decisions made:"]
            body += ["- " + d["text"] + "." for d in buckets["decisions"]]
        if buckets["action_items"]:
            body += ["", "Action items:"]
            body += [
                f"- {a['text']} — Owner: {a['owner']} — Due: {a['due_date']}"
                for a in buckets["action_items"]
            ]
        if buckets["needs_clarification"]:
            body += ["", "Open items to confirm:"]
            for a in buckets["needs_clarification"]:
                owner = "owner to confirm" if a["owner"] == "UNASSIGNED" else "Owner: " + a["owner"]
                due = "due date to confirm" if a["due_date"] == "NO_DUE_DATE" else "Due: " + a["due_date"]
                suffix = " — conflicting notes, please confirm" if "Conflicting owners or due dates" in a["issues"] else ""
                body.append(f"- {a['text']} — {owner} — {due}{suffix}")
        body += ["", "Thanks,"]
        if sign_off:
            body.append(sign_off)
        draft = {
            "status": "READY_FOR_HUMAN_OK",
            "subject": subject,
            "body": "\n".join(body),
            "sent": False,
            "requires_human_approval": True,
        }

    return {
        "label": data.get("label", ""),
        "meeting": data.get("meeting", "Team meeting"),
        "meeting_date": data.get("meeting_date", ""),
        "attendees": list(attendees),
        "raw_notes": list(lines),
        "total_lines": len(lines),
        "counts": {k: len(v) for k, v in buckets.items()},
        "buckets": buckets,
        "follow_up_email": draft,
        "sent": False,
        "calendar_invites_created": 0,
    }

def to_markdown(r):
    b = r["buckets"]
    out = ["# Meeting Brief — " + str(r["meeting"]), ""]
    if r.get("label"):
        out += ["**" + str(r["label"]) + "**", ""]
    out += ["**Owner-only report. Do not forward this full report.**", "", "## Decisions Made"]
    out += ["- " + x["text"] for x in b["decisions"]] or ["- None"]
    out += ["", "## Action Items"]
    out += [f"- {x['text']} — Owner: {x['owner']} — Due: {x['due_date']}" for x in b["action_items"]] or ["- None"]
    out += ["", "## Needs Clarification / Missing Owner or Date"]
    out += [
        f"- {x['text']} — Owner: {x['owner']} — Due: {x['due_date']} ({'; '.join(x['issues'])})"
        for x in b["needs_clarification"]
    ] or ["- None"]
    out += ["", "## Private Notes Kept Out of Shared Recap"]
    out += ["- " + x["text"] for x in b["private_notes"]] or ["- None"]
    out += ["", "## Duplicates Removed", f"- {len(b['duplicates'])} repeated note(s)"]
    out += ["", "## Follow-Up Email Draft"]
    d = r["follow_up_email"]
    if d:
        out += [f"Status: {d['status']} | Sent: false", "", "Subject: " + d["subject"], "", d["body"]]
    else:
        out += ["No shareable meeting items. No draft created."]
    out += ["", "Nothing has been sent. No calendar invites have been created."]
    return "\n".join(out) + "\n"

def main():
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description="Turn meeting notes into a draft-only brief.")
    p.add_argument("input", nargs="?", default=str(here / "sample_meeting.json"))
    p.add_argument("output", nargs="?", default="out")
    args = p.parse_args()
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    r = process(data)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "meeting_brief.json").write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "meeting_brief_owner_only.md").write_text(to_markdown(r), encoding="utf-8")
    d = r["follow_up_email"]
    shared = "" if not d else "DRAFT — WAITING FOR YOUR OK — NOT SENT\n\nSubject: " + d["subject"] + "\n\n" + d["body"] + "\n"
    (out / "follow_up_draft.txt").write_text(shared, encoding="utf-8")
    print(json.dumps(r["counts"]))

if __name__ == "__main__":
    main()
