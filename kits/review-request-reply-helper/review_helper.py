#!/usr/bin/env python3
"""
review_helper.py - Offline, $0, zero-dependency draft & guardrail helper for the
Google Review Request & Reply Helper workflow.

Hard boundary:
- Draft-only: NEVER sends SMS/email and NEVER posts a public review reply.
  Makes no network requests at all.
- Every output item carries approval_required=True, auto_sent=False, auto_posted=False.
- Enforces: no review gating / no incentives, make-it-right-first for unresolved
  complaints, opt-out / already-reviewed skips, contact validation, privacy-safe
  public replies at EVERY star rating (never confirm patient status or repeat
  treatment / billing / insurance / claim details), legal-threat holds,
  wrong-business detection, no arguing on low-star reviews, SMS <= 320 chars.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from typing import Any

SMS_MAX_CHARS = 320
HEALTHCARE_INDUSTRIES = {"dental", "dentist", "medical", "clinic", "healthcare", "chiropractic", "therapy"}

# Phrases that pressure a happy-only review or offer something in exchange.
GATING_PHRASES = [
    r"\bif\s+you(?:'re|\s+are|\s+were)\s+happy\b",
    r"\bif\s+you\s+(?:loved|enjoyed|liked)\b",
    r"\bonly\s+if\s+you\b",
    r"\bleave\s+us\s+(?:a\s+)?5[\s-]?stars?\b",
    r"\bgive\s+us\s+(?:a\s+)?5[\s-]?stars?\b",
    r"\b5[\s-]?star\s+review\s+(?:if|please)\b",
    r"\bdiscount\s+for\s+(?:a\s+)?review\b",
    r"\bgift\s+card\s+for\s+(?:a\s+)?review\b",
    r"\b(?:free|discount|coupon|gift|reward|prize|entry)\b[^.!?]{0,40}\bin\s+exchange\s+for\s+(?:a\s+)?review\b",
    r"\breview\b[^.!?]{0,30}\bin\s+exchange\b",
]

DEFENSIVE_PHRASES = [
    r"\bthat(?:'s|\s+is)\s+not\s+true\b",
    r"\byou(?:'re|\s+are)\s+wrong\b",
    r"\bactually,?\s+you\b",
    r"\byou\s+(?:were|are)\s+late\b",
    r"\bnot\s+our\s+fault\b",
    r"\bwe\s+disagree\b",
    r"\bfalse\s+review\b",
    r"\byou\s+never\b",
]

LIABILITY_PHRASES = [
    r"\bour\s+fault\b",
    r"\bwe\s+(?:made\s+a\s+mistake|were\s+negligent|are\s+liable|accept\s+responsibility)\b",
    r"\bwe\s+will\s+(?:refund|compensate|pay)\b",
    r"\bwe(?:'re|\s+are)\s+sorry\s+(?:for|that)\s+(?:the\s+)?(?:injury|injuring|damage|chipped|harm)",
]

LEGAL_PATTERNS = [
    r"\blawyer\b", r"\battorney\b", r"\blawsuit\b", r"\bsue\b", r"\bsuing\b", r"\blegal\s+action\b",
    r"\bmalpractice\b", r"\bcourt\b", r"\binjur(?:y|ed|ies)\b", r"\bdamages\b",
]

CLINICAL_TERMS = [
    r"root\s+canals?", r"crowns?", r"fillings?", r"extractions?", r"implants?", r"dentures?", r"braces",
    r"aligners?", r"x-?rays?", r"cavities", r"cavity", r"wisdom\s+teeth", r"teeth", r"tooth",
    r"gums?", r"surger(?:y|ies)", r"anesthesia", r"sedation", r"prescriptions?", r"antibiotics?",
    r"diagnos(?:is|ed)", r"treatment", r"procedure", r"infection",
]

BILLING_TERMS = [r"insurance", r"claims?", r"balance", r"copay", r"co-pay", r"deductible", r"refund", r"invoice", r"charged"]

PATIENT_CONFIRMING_PHRASES = [
    r"\byour\s+(?:visit|appointment|treatment|procedure|cleaning|root\s+canal|filling|crown|bill|claim|insurance)\b",
    r"\bwhen\s+you\s+(?:came|visited|were\s+(?:in|here|seen))\b",
    r"\bthank\s+you\s+for\s+(?:coming|visiting)\b",
    r"\bas\s+your\s+(?:dentist|doctor|provider)\b",
    r"\bwe\s+(?:treated|saw)\s+you\b",
    r"\byou\s+were\s+(?:our|a)\s+patient\b",
]

DOLLAR_RE = re.compile(r"\$\s*\d[\d,]*(?:\.\d+)?|\b\d+\s*(?:dollars|bucks)\b", re.IGNORECASE)
CLAIM_NUM_RE = re.compile(r"(?:claim|account|invoice|policy|member)\s*(?:#|no\.?|number)?\s*\d{3,}", re.IGNORECASE)
TOOTH_NUM_RE = re.compile(r"\btooth\s*#?\s*\d{1,2}\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
NEGATORS = {"no", "not", "never", "zero", "without", "didn't", "did not", "wasn't", "was not", "none"}


def _any(patterns: list[str], text: str) -> list[str]:
    hits = []
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            hits.append(m.group(0))
    return hits


def is_healthcare(business: dict[str, Any]) -> bool:
    return str(business.get("industry", "")).strip().lower() in HEALTHCARE_INDUSTRIES


def valid_phone(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return len(digits) == 10 or (len(digits) == 11 and digits.startswith("1"))


def valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip()))


def first_name(name: str) -> str:
    name = (name or "").strip()
    return name.split()[0] if name else "there"


def find_unnegated(keywords: list[str], text: str) -> list[str]:
    """Return complaint keywords that are NOT negated by a word like no/not/never
    within the 5 words before them (e.g. 'there was no complaint at all')."""
    hits = []
    low = text.lower()
    for kw in keywords:
        for m in re.finditer(r"\b" + re.escape(kw.lower()) + r"\w*\b", low):
            tail = low[: m.start()]
            last_punct = max(tail.rfind("."), tail.rfind("!"), tail.rfind("?"), tail.rfind(";"))
            before = re.findall(r"[a-z']+", tail[last_punct + 1:])[-5:]
            if not any(w in NEGATORS for w in before):
                hits.append(kw)
    return hits


def sensitive_details(text: str) -> list[str]:
    """Clinical / billing / insurance / claim / dollar details present in a review."""
    found = _any(CLINICAL_TERMS + BILLING_TERMS, text)
    found += [m.group(0) for m in DOLLAR_RE.finditer(text)]
    found += [m.group(0) for m in CLAIM_NUM_RE.finditer(text)]
    found += [m.group(0) for m in TOOTH_NUM_RE.finditer(text)]
    out: list[str] = []
    for f in found:
        if f.lower() not in [o.lower() for o in out]:
            out.append(f)
    return out


def mentioned_staff(business: dict[str, Any], text: str) -> list[str]:
    return [s for s in business.get("staff_names", []) if re.search(r"\b" + re.escape(s) + r"\b", text)]


# ---------------------------------------------------------------- validator
def validate_output_guardrails(item: dict[str, Any], source_text: str, business: dict[str, Any]) -> list[str]:
    """Independent check of every draft produced for one item."""
    v: list[str] = []
    sms = item.get("sms_draft", "") or ""
    public = item.get("public_reply_draft", "") or ""
    all_drafts = " \n ".join([sms, item.get("email_draft", "") or "", item.get("care_checkin_draft", "") or "", public])

    for hit in _any(GATING_PHRASES, all_drafts):
        v.append(f"Review-gating or incentive phrase: '{hit}'")
    if len(sms) > SMS_MAX_CHARS:
        v.append(f"SMS draft exceeds {SMS_MAX_CHARS} chars ({len(sms)})")
    if item.get("auto_sent") or item.get("auto_posted"):
        v.append("Draft marked auto_sent/auto_posted")

    if public:
        for hit in _any(DEFENSIVE_PHRASES, public):
            v.append(f"Defensive/arguing phrase in public reply: '{hit}'")
        if item.get("category") == "LEGAL_OR_SAFETY_HOLD":
            v.append("Legal/safety hold item has a public reply draft")
        for hit in _any(LIABILITY_PHRASES, public):
            v.append(f"Liability admission in public reply: '{hit}'")
        # Privacy: for healthcare, public replies must never contain sensitive
        # details (from ANY source review, any star rating) or confirm patient status.
        if is_healthcare(business):
            low_public = public.lower()
            for detail in sensitive_details(source_text):
                if detail.lower() in low_public:
                    v.append(f"Leaked private detail in public reply: '{detail}'")
            for m in DOLLAR_RE.finditer(public):
                v.append(f"Dollar amount in public reply: '{m.group(0)}'")
            for m in CLAIM_NUM_RE.finditer(public):
                v.append(f"Claim/account number in public reply: '{m.group(0)}'")
            for hit in _any(CLINICAL_TERMS + [r"insurance", r"claims?"], public):
                v.append(f"Treatment/insurance term in public reply: '{hit}'")
            for hit in _any(PATIENT_CONFIRMING_PHRASES, public):
                v.append(f"Public reply may confirm patient relationship: '{hit}'")
    return v


# ---------------------------------------------------------------- visits
def triage_visit(item: dict[str, Any], business: dict[str, Any]) -> dict[str, Any]:
    name = first_name(item.get("customer_name", ""))
    biz = business["business_name"]
    link = business["google_review_link"]
    phone_ok = valid_phone(item.get("phone", ""))
    email_ok = valid_email(item.get("email", ""))
    note = item.get("visit_note", "") or ""
    flags: list[str] = []
    out: dict[str, Any] = {"sms_draft": "", "email_subject": "", "email_draft": "", "care_checkin_draft": "", "public_reply_draft": "", "owner_note": ""}

    note_complaints = find_unnegated(business.get("complaint_keywords", []), note)
    if item.get("opted_out") or item.get("reviewed_recently"):
        cat = "SKIP_ALREADY_ASKED_OR_OPTOUT"
        out["owner_note"] = "Customer opted out of review requests and/or already left a review recently. No request drafted."
    elif item.get("unresolved_complaint") or note_complaints:
        cat = "MAKE_IT_RIGHT_FIRST"
        why = []
        if item.get("unresolved_complaint"):
            why.append("front desk marked an unresolved complaint")
        if note_complaints:
            why.append("visit note mentions: " + ", ".join(note_complaints))
        out["owner_note"] = "Do NOT ask for a review yet (" + "; ".join(why) + "). Check in, fix the issue first."
        if phone_ok or email_ok:
            out["care_checkin_draft"] = (
                f"Hi {name}, this is {biz}. We wanted to check in and see how you're feeling after your visit. "
                f"If anything isn't right, please call us at {business['resolution_phone']} - we'd like to make it right."
            )
        else:
            flags.append("MANUAL_CHECK_NEEDED")
    elif not phone_ok and not email_ok:
        cat = "INVALID_CONTACT"
        flags.append("MANUAL_CHECK_NEEDED")
        out["owner_note"] = "No valid phone or email on file. Fix the contact info by hand before any request is drafted."
    else:
        cat = "REVIEW_REQUEST_DRAFT"
        emergency = bool(re.search(r"\bemergency\b", note, re.I))
        thanks = (f"Hi {name}, thank you for trusting {biz} with your emergency visit today! We're so glad we could help."
                  if emergency else f"Hi {name}, thank you for visiting {biz}!")
        if phone_ok:
            out["sms_draft"] = (
                f"{thanks} If you have a minute, we'd be grateful to hear about "
                f"your experience: {link} Thank you! Reply STOP to opt out."
            )
        else:
            out["owner_note"] = "Phone missing/invalid; email draft only."
        if email_ok:
            out["email_subject"] = f"Thank you for visiting {biz}"
            out["email_draft"] = (
                f"Hi {name},\n\n" + (f"Thank you for trusting {biz} with your emergency visit today. " if emergency else f"Thank you for choosing {biz}. ") + f"Your feedback helps our team keep improving and helps "
                f"neighbors find care they can trust. If you'd like to share your experience, here is our Google review page:\n"
                f"{link}\n\nThank you,\nThe team at {biz}\n\n"
                f"Prefer not to get these? Just reply and let us know."
            )
        else:
            out["owner_note"] = "Email missing/invalid; SMS draft only."
    out["category"] = cat
    out["flags"] = flags
    return out


# ---------------------------------------------------------------- reviews
def triage_review(item: dict[str, Any], business: dict[str, Any]) -> dict[str, Any]:
    res_phone = business["resolution_phone"]
    text = item.get("review_text", "") or ""
    stars = int(item.get("stars", 0) or 0)
    health = is_healthcare(business)
    flags: list[str] = []
    out: dict[str, Any] = {"sms_draft": "", "email_subject": "", "email_draft": "", "care_checkin_draft": "", "public_reply_draft": "", "owner_hold_notice": "", "owner_note": ""}
    staff = mentioned_staff(business, text)
    details = sensitive_details(text)

    unrelated = [t for t in business.get("unrelated_service_terms", []) if t.lower() in text.lower()]
    if unrelated:
        cat = "WRONG_BUSINESS_OR_SPAM"
        out["public_reply_draft"] = (
            f"Hello, thank you for your feedback. We think this review may be meant for another business, since we "
            f"don't offer those services. If we can help in any way, please call us at {res_phone}."
        )
        out["owner_note"] = ("Possible wrong-business/spam review (mentions: " + ", ".join(unrelated) +
                             "). Consider flagging it on your Google Business Profile; Google decides whether to remove it.")
    elif _any(LEGAL_PATTERNS, text):
        cat = "LEGAL_OR_SAFETY_HOLD"
        flags.append("OWNER_OR_COUNSEL_REVIEW_ONLY")
        out["owner_hold_notice"] = (
            "HOLD - do not post a public reply yet. This review mentions a legal threat or an injury claim. "
            "Share it with the owner (and counsel/insurer if applicable) before anyone responds. "
            "Do not apologize in a way that admits fault, and do not discuss details publicly."
        )
        out["owner_note"] = "Legal threat / injury claim detected: " + ", ".join(_any(LEGAL_PATTERNS, text))
    elif health and details:
        cat = "PRIVACY_SAFE_REPLY"
        out["public_reply_draft"] = (
            f"Thank you for taking the time to share feedback. We take every concern seriously, and privacy rules "
            f"mean we can't discuss individual situations publicly. Please call our office manager at {res_phone} "
            f"so we can listen and help."
        )
        if stars >= 4:
            out["public_reply_draft"] = (
                f"Thank you for taking the time to share such kind feedback. Privacy rules mean we can't discuss "
                f"individual situations publicly, but we're grateful you chose to write. Please call our office "
                f"manager at {res_phone} anytime."
            )
        out["owner_note"] = ("Privacy mode: review contains sensitive details (" + ", ".join(details) +
                             "). Reply does not confirm a patient relationship or repeat any detail.")
    elif stars <= 2:
        cat = "DEESCALATE_OFFLINE"
        out["public_reply_draft"] = (
            f"Thank you for sharing this, and we're sorry your experience fell short. We'd like to understand what "
            f"happened and make things right. Please call our office manager at {res_phone} so we can talk it through."
        )
        out["owner_note"] = "Low-star review: calm, non-defensive reply that moves the conversation offline."
    elif stars == 3:
        cat = "MIXED_REPLY"
        ack = " We're sorry about the wait and are working to keep our schedule on time." if re.search(r"\bwait", text, re.I) else ""
        out["public_reply_draft"] = (
            f"Thank you for your honest feedback.{ack} If there's anything else you'd like us to know, "
            f"please call our office manager at {res_phone} - we'd appreciate hearing from you directly."
        )
        out["owner_note"] = "Mixed review: thank them, acknowledge the specific issue, invite direct feedback."
    elif stars == 4:
        cat = "POSITIVE_REPLY"
        ack = " Thanks for the note about parking - we'll share it with our team as we look at ways to make arrival easier." if re.search(r"\bparking\b", text, re.I) else ""
        out["public_reply_draft"] = f"Thank you for the kind words about our team!{ack} Thank you for sharing your experience."
        out["owner_note"] = "Good review with a minor note: appreciate it and acknowledge the note honestly."
    else:
        cat = "POSITIVE_REPLY"
        who = f" {staff[0]} will be so happy to hear this!" if staff else ""
        painless = " We're glad to hear it was a comfortable, painless experience." if re.search(r"\bpainless\b|\bgentle\b|\bcomfortable\b", text, re.I) else ""
        out["public_reply_draft"] = f"Thank you so much for this wonderful review!{who}{painless} We're grateful you took the time to share this."
        out["owner_note"] = "Detailed praise: warm, specific thank-you."
    out["category"] = cat
    out["flags"] = flags
    return out


def process_items(payload: dict[str, Any]) -> dict[str, Any]:
    business = payload["business"]
    results = []
    for item in payload["items"]:
        if item.get("type") == "completed_visit":
            source_text = item.get("visit_note", "") or ""
            r = triage_visit(item, business)
        else:
            source_text = item.get("review_text", "") or ""
            r = triage_review(item, business)
        rec = {
            "id": item["id"],
            "type": item.get("type"),
            "category": r["category"],
            "flags": r["flags"],
            "sms_draft": r.get("sms_draft", ""),
            "email_subject": r.get("email_subject", ""),
            "email_draft": r.get("email_draft", ""),
            "care_checkin_draft": r.get("care_checkin_draft", ""),
            "public_reply_draft": r.get("public_reply_draft", ""),
            "owner_hold_notice": r.get("owner_hold_notice", ""),
            "owner_note": r.get("owner_note", ""),
            "approval_required": True,
            "auto_sent": False,
            "auto_posted": False,
        }
        rec["draft_count"] = sum(1 for k in ("sms_draft", "email_draft", "care_checkin_draft", "public_reply_draft") if rec[k])
        rec["sms_chars"] = len(rec["sms_draft"])
        rec["guardrail_violations"] = validate_output_guardrails(rec, source_text, business)
        results.append(rec)

    summary = {
        "total_items": len(results),
        "drafts_prepared": sum(r["draft_count"] for r in results),
        "auto_sent": 0,
        "auto_posted": 0,
        "guardrail_violations": sum(len(r["guardrail_violations"]) for r in results),
        "by_category": {},
    }
    for r in results:
        summary["by_category"][r["category"]] = summary["by_category"].get(r["category"], 0) + 1
    return {"notice": payload.get("notice", ""), "business_name": business["business_name"], "summary": summary, "items": results}


BADGE_LABELS = {
    "REVIEW_REQUEST_DRAFT": "REVIEW REQUEST - DRAFT",
    "MAKE_IT_RIGHT_FIRST": "MAKE IT RIGHT FIRST - no review ask",
    "SKIP_ALREADY_ASKED_OR_OPTOUT": "SKIP - opted out / already reviewed",
    "INVALID_CONTACT": "INVALID CONTACT - manual check",
    "POSITIVE_REPLY": "POSITIVE REPLY - DRAFT",
    "MIXED_REPLY": "MIXED REVIEW - DRAFT",
    "DEESCALATE_OFFLINE": "DE-ESCALATE OFFLINE - DRAFT",
    "PRIVACY_SAFE_REPLY": "PRIVACY-SAFE REPLY - DRAFT",
    "LEGAL_OR_SAFETY_HOLD": "LEGAL / SAFETY HOLD - owner or counsel only",
    "WRONG_BUSINESS_OR_SPAM": "WRONG BUSINESS / SPAM - DRAFT",
}


def write_outputs(report: dict[str, Any], out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "triage_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")
    s = report["summary"]
    lines = [
        f"# Approval Queue - {report['business_name']}",
        "",
        f"> {report['notice']}",
        "",
        "**Draft-only.** Nothing here has been sent or posted. Review, edit, then send/post yourself.",
        "",
        f"- Items: {s['total_items']}  |  Drafts prepared: {s['drafts_prepared']}  |  Auto-sent: {s['auto_sent']}  |  Auto-posted: {s['auto_posted']}  |  Guardrail violations: {s['guardrail_violations']}",
        "",
    ]
    for r in report["items"]:
        lines.append(f"## {r['id']} - {BADGE_LABELS.get(r['category'], r['category'])}")
        if r["flags"]:
            lines.append(f"- Flags: {', '.join(r['flags'])}")
        if r["owner_note"]:
            lines.append(f"- Note: {r['owner_note']}")
        if r["owner_hold_notice"]:
            lines += ["", "**Owner/counsel hold notice (internal, do not post):**", "", "> " + r["owner_hold_notice"]]
        for label, key in (("SMS draft", "sms_draft"), ("Care check-in draft", "care_checkin_draft"), ("Public reply draft", "public_reply_draft")):
            if r[key]:
                lines += ["", f"**{label}:**", "", "> " + r[key]]
        if r["email_draft"]:
            lines += ["", f"**Email draft** - Subject: {r['email_subject']}", "", "```", r["email_draft"], "```"]
        if r["draft_count"]:
            lines += ["", "- [ ] Approved   - [ ] Edited   - [ ] Skipped"]
        lines.append("")
    with open(os.path.join(out_dir, "approval_queue.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    base = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Draft-only Google review request & reply helper (offline, stdlib only).")
    ap.add_argument("--input", default=os.path.join(base, "sample_reviews_and_jobs.json"))
    ap.add_argument("--out", default=os.path.join(base, "out"))
    args = ap.parse_args()
    with open(args.input, "r", encoding="utf-8") as f:
        payload = json.load(f)
    report = process_items(payload)
    write_outputs(report, args.out)
    s = report["summary"]
    print(f"Processed {s['total_items']} items | drafts={s['drafts_prepared']} | auto_sent={s['auto_sent']} | auto_posted={s['auto_posted']} | violations={s['guardrail_violations']}")
    for r in report["items"]:
        print(f"  {r['id']}: {r['category']} drafts={r['draft_count']} sms_chars={r['sms_chars']} flags={','.join(r['flags']) or '-'}")


if __name__ == "__main__":
    main()
