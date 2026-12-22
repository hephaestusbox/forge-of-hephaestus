# Missed-Call & New-Lead Instant Follow-Up ($0, No-Code Kit)

Turn a missed call, voicemail email, or website contact form into a warm, ready-to-send reply draft + a gentle 24-hour follow-up draft — **without ever sending a message behind your back**.

Built for busy local business owners (HVAC, plumbing, dental, cleaning, landscaping, auto shops, clinics, real estate) who miss calls while working with customers.

---

## Use this in 5 minutes

Pick whichever path fits how you work today. Both are **$0** and require **zero coding**.

### Path A: Set up a Grok Bot Routine (hands-free draft queue)
1. Open [`GROK_BOT_ROUTINE.md`](GROK_BOT_ROUTINE.md).
2. Fill in the 4-line **Your Business Card** (business name, service area, hours, callback number).
3. Paste the prompt into a new Grok Bot routine (for example, every 15–30 minutes during business hours) with your email connected.
4. When a missed-call notification or web lead lands in your inbox, Grok Bot puts a clean **Immediate Reply Draft + 24-Hour Follow-Up Draft** in front of you to approve, edit, or skip.

*(Optional: drop [`GROK_BOT_SKILL.md`](GROK_BOT_SKILL.md) into your Grok Bot skills folder so your bot remembers your tone, ZIP codes, and safety rules every time.)*

### Path B: Copy-Paste into Any AI Chat (Grok, ChatGPT, Claude)
1. Open [`COPY_PASTE_PROMPT.md`](COPY_PASTE_PROMPT.md) and copy the whole box.
2. Fill in your 4 business lines once and save it in your Notes app.
3. Whenever you finish a job and see a missed call or web form email, paste it at the bottom.
4. In 10 seconds you get:
   - **Urgency badge** (Safety Emergency / Urgent / Standard / Out of Area / Skip-Spam)
   - **Immediate Reply Draft** (short text + email version)
   - **24-Hour Follow-Up Draft** (ready if they don't reply)
   - **Callback Checklist** (3 things to ask so you don't forget)

---

## Human-Approval Boundary (Hard Rule)

> **Nothing ever sends automatically.**
> Every template and helper in this kit is strictly **draft-only**. You see every word first, tap **Approve / Send** yourself (or edit/skip), and you stay 100% in control of what goes out under your business name.

Built-in safety rules:
- **Never invents prices or arrival times** (quotes always invite a quick callback or walkthrough).
- **Flags safety emergencies immediately** (gas smell, carbon monoxide, burst pipe, smoke) instead of sending a casual "we'll get back to you" text.
- **Skips vendor spam & duplicate calls** so you never reply to SEO pitches or double-text the same customer.
- **Honest after-hours expectations** (tells evening leads you will call first thing next business morning).

---

## What's Inside This Kit

| File | What it does |
| --- | --- |
| `GROK_BOT_ROUTINE.md` | Copy-paste Grok Bot routine prompt for automatic draft-only triage |
| `COPY_PASTE_PROMPT.md` | Copy-paste prompt that works in Grok, ChatGPT, or Claude with zero setup |
| `GROK_BOT_SKILL.md` | Optional reusable Grok Bot Skill template for your shop's tone & rules |
| `sample_leads.json` | 10 realistic **synthetic/example** leads (fictional shop: Ridgeway Heating & Plumbing) |
| `followup_helper.py` | Optional $0 offline Python 3 guardrail & draft checker (zero external libraries) |
| `verify_workflow.py` | Optional verification script (10 core leads + 2 edge-case regressions + 3x determinism) |
| `LICENSE` | MIT License (free to use and customize) |

---

## Real Verification Results (Synthetic Example Data)

Tested locally on **10 synthetic example leads + 2 real-world edge-case regressions** (clearly labeled example data, fictional shop *Ridgeway Heating & Plumbing*, reserved `555-01xx` phone numbers):
- **10/10 core leads** triaged accurately (urgent AC/leak drafts, gas-smell safety escalation, quote inquiry with $0 invented prices, no-voicemail missed call, out-of-area polite decline, SEO spam skipped, duplicate call merged, after-hours lead handled honestly, typo email `@gmial` flagged for manual check).
- **2/2 regression edge cases passed** (negated safety phrase *"no smell of gas"* does not false-alarm; repeat caller whose first call dropped and second call reported a burst pipe is **never** suppressed by deduplication).
- **0 auto-sends**, **0 invented prices**, **0 SMS drafts over 320 characters**, **3/3 identical runs**.

### Honest Limits
- **Voicemail quality depends on your phone provider:** If your phone carrier's voicemail-to-text mangles a name or address, always glance at the audio or caller ID before tapping send.
- **No automatic SMS sending:** This kit intentionally stops at ready-to-approve drafts so your business never sends a wrong or tone-deaf message automatically.
- **Optional offline Python helper uses keyword rules:** For nuanced multi-paragraph customer questions, use the Grok Bot Routine or Copy-Paste AI Prompt (Path A or Path B) rather than the offline script.

---

*Built and verified in Hephaestus Lab (`@hephaestusbox`). MIT Licensed.*
