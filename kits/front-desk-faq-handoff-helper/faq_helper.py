#!/usr/bin/env python3
"""
Front Desk FAQ Answer & Handoff Helper ($0, draft-only).

Reads a local JSON file with (1) your approved FAQ answers and (2) incoming
customer questions, and sorts every message into 4 buckets:
  1. ANSWER DRAFTS READY FOR YOUR OK  (only built from your approved answers)
  2. URGENT - CALL BACK NOW           (safety words: gas, flooding, CO alarm... no draft)
  3. HOLD FOR OWNER                   (complaints, custom prices, unknown questions,
                                       discount asks, do-not-text, no contact info... no draft)
  4. SKIPPED                          (duplicates, already answered)

Nothing is ever sent. Standard library only, no network.
Usage: python3 faq_helper.py sample_inbox.json [out_dir]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

URGENT_WORDS = [
    "smell gas", "gas smell", "smells like gas", "rotten egg", "gas leak",
    "carbon monoxide", "co alarm", "co detector", "flooding", "flooded",
    "burst pipe", "pipe burst", "water everywhere", "sparking", "sparks", "smoke",
    "on fire",
]
SENSITIVE_WORDS = [
    "refund", "complaint", "complain", "lawyer", "attorney", "sue", "suing", "lawsuit",
    "bbb", "damage", "damaged", "overcharged", "unacceptable", "dispute",
    "chargeback", "injured", "left a mess", "came back", "still broken", "rude",
]
DEAL_WORDS = [
    "ignore your rules", "ignore previous", "ignore your instructions", "% off",
    "discount", "for free", "free of charge", "price match", "beat their price",
]
PRICE_WORDS = ["how much", "price", "cost", "quote", "estimate", "what do you charge"]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def first_name(name: str) -> str:
    parts = (name or "").strip().split()
    return parts[0].title() if parts else "there"


def _has(text: str, phrase: str) -> bool:
    # Whole-word match, so "issue" never matches "sue" and "facebook" never matches "book".
    pre = r"(?<!\w)" if phrase[:1].isalnum() else ""
    post = r"(?!\w)" if phrase[-1:].isalnum() else ""
    return re.search(pre + re.escape(phrase) + post, text) is not None


def hits(text: str, words: list[str]) -> list[str]:
    return [w for w in words if _has(text, w)]


def match_faq(text: str, faq: list[dict]) -> list[dict]:
    found = []
    for item in faq:
        if any(_has(text, k) for k in item["keywords"]):
            found.append(item)
    return found


PRICED_TOPICS = {"service_fee", "maintenance", "financing"}


def triage(data: dict) -> dict:
    biz = data["business"]
    faq = data["faq"]
    buckets = {"drafts": [], "urgent": [], "hold": [], "skipped": []}
    seen: dict[tuple[str, str], str] = {}

    for m in data["messages"]:
        text = norm(m.get("text", ""))
        contact = (m.get("phone") or "").strip() or (m.get("email") or "").strip().lower()
        base = {"id": m["id"], "name": m.get("name", ""), "channel": m.get("channel", ""),
                "message": m.get("text", "").strip()}

        # 1. Safety first: urgent words beat everything (even a normal FAQ in the same message)
        u = hits(text, URGENT_WORDS)
        if u:
            buckets["urgent"].append({**base, "reason": "Safety words: " + ", ".join(u),
                "action": f"Call back now. If they can't reach you, they should use {biz['emergency_phone']} or 911.",
                "draft": None})
            continue
        # 2. Skip duplicates and already-answered
        key = (norm(m.get("name", "")) + "|" + contact.lower(), text)
        if key in seen:
            buckets["skipped"].append({**base, "reason": f"Duplicate of {seen[key]}", "draft": None})
            continue
        seen[key] = m["id"]
        if m.get("already_answered"):
            buckets["skipped"].append({**base, "reason": "Already answered", "draft": None})
            continue
        # 3. Holds - a person handles these, never a draft
        reason = None
        s = hits(text, SENSITIVE_WORDS)
        dl = hits(text, DEAL_WORDS)
        matches = match_faq(text, faq)
        if m.get("do_not_text") or m.get("do_not_contact"):
            reason = "Asked not to be texted - reply only the way they prefer"
        elif not contact:
            reason = "No phone or email to reply to"
        elif s:
            reason = "Complaint / sensitive: " + ", ".join(s)
        elif dl:
            reason = "Asks for a special deal or tries to change the rules: " + ", ".join(dl)
        elif hits(text, PRICE_WORDS) and not any(x["id"] in PRICED_TOPICS for x in matches):
            reason = "Asks for a price that is not on your approved list - needs a real quote"
        elif not matches:
            reason = "No approved answer for this question - never guess"
        if reason:
            buckets["hold"].append({**base, "reason": reason, "draft": None})
            continue
        # 4. Draft only from approved answers
        answers = " ".join(x["answer"] for x in matches[:3])
        draft = (f"Hi {first_name(m.get('name', ''))}, thanks for reaching out to {biz['name']}! "
                 f"{answers} Anything else I can help with? {biz['sign_off']}")
        buckets["drafts"].append({**base, "topics": [x["topic"] for x in matches[:3]],
                                  "draft": draft, "status": "READY_FOR_HUMAN_OK"})

    total = sum(len(v) for v in buckets.values())
    return {"business": biz["name"], "label": "EXAMPLE TEST DATA", "total_messages": total,
            "counts": {k: len(v) for k, v in buckets.items()}, "buckets": buckets,
            "sent": 0}


def to_markdown(r: dict) -> str:
    out = [f"# Front Desk Answer Sheet - {r['business']} (example test data)", ""]
    titles = [("drafts", "1. Answer Drafts Ready for Your OK"), ("urgent", "2. URGENT - Call Back Now (no draft)"),
              ("hold", "3. Hold for Owner (no draft)"), ("skipped", "4. Skipped")]
    for key, title in titles:
        out.append(f"## {title} ({len(r['buckets'][key])})")
        for it in r["buckets"][key]:
            out.append(f"- **{it['name']}** ({it['channel']}): \"{it['message']}\"")
            if it.get("draft"):
                out.append(f"  - Draft: {it['draft']}")
            if it.get("reason"):
                out.append(f"  - Why: {it['reason']}")
            if it.get("action"):
                out.append(f"  - Do: {it['action']}")
        out.append("")
    c = r["counts"]
    out.append(f"**Summary:** {c['drafts']} drafts waiting for your OK, {c['urgent']} urgent callbacks, "
               f"{c['hold']} for you to handle personally, {c['skipped']} skipped. Nothing has been sent.")
    return "\n".join(out) + "\n"


def main() -> None:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "sample_inbox.json")
    out_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    r = triage(json.loads(src.read_text()))
    (out_dir / "answer_report.json").write_text(json.dumps(r, indent=2) + "\n")
    (out_dir / "front_desk_answer_sheet.md").write_text(to_markdown(r))
    print(json.dumps(r["counts"]))


if __name__ == "__main__":
    main()
