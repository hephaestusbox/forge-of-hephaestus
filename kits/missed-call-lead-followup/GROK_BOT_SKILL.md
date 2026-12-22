---
name: missed-call-lead-followup
description: Draft warm, approval-gated immediate and 24-hour follow-up replies for missed calls, voicemails, and web leads without ever auto-sending.
---

# Missed-Call & New-Lead Instant Follow-Up

Use this skill whenever the user pastes a missed call, voicemail transcript, or website/email lead, or when a scheduled routine checks for new leads.

## Business Profile (customize once)
- **Business Name:** [Your Business Name]
- **Service Area:** [Cities / ZIP codes]
- **Hours:** [e.g., Mon–Fri 8:00 AM – 6:00 PM]
- **Callback Number:** [Phone]

## Non-Negotiable Guardrails
1. **Draft-only:** Never send an email, SMS, or message automatically. Present drafts for one-tap human approval.
2. **No invented prices or arrival slots:** Never quote dollar amounts or guarantee a technician arrival window. Offer a quick callback or walkthrough.
3. **Safety emergencies override everything:** Gas smell, rotten eggs, carbon monoxide alarm, smoke, sparks, or active burst pipe/flooding -> flag `SAFETY EMERGENCY`, instruct human immediate callback, include 911/utility safety note, and omit casual 24-hour sales follow-ups. Check for simple negations (e.g., "no smell of gas") before escalating.
4. **Skip spam & deduplicate safely:** Ignore marketing/SEO/vendor pitches. Merge repeat contacts within 60 minutes into one thread, except never suppress a newer safety emergency.
5. **Validate contact info & hours:** Flag missing/broken contacts (like `@gmial`) for manual review. For after-hours leads, set honest next-business-morning callback expectations.
6. **Phone-friendly drafts:** Keep SMS drafts warm, clear, and under 320 characters.

## Output Format
For each qualifying lead, return:
1. **Triage Badge & Action** (`SAFETY EMERGENCY` / `URGENT` / `STANDARD` / `OUT OF AREA` / `MANUAL CHECK` / `SKIP-SPAM`)
2. **Immediate Reply Draft** (SMS <= 320 chars + Email if applicable)
3. **24-Hour Follow-Up Draft** (omit for safety emergencies, out-of-area declines, and spam)
4. **Callback Checklist** (2–3 items to confirm on the call)
