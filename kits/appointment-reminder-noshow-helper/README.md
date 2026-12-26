# Appointment Reminder & No-Show Rebooking Helper ($0, Draft-Only)

Turn tomorrow's appointment list and today's missed visits into a clean **Front Desk Action Sheet** in 60 seconds — with warm, short reminder drafts, zero-guilt rebooking drafts, and hard human-handoff rules for opt-outs, repeat no-shows, and sensitive notes.

Built for small and medium service businesses: dental/chiro clinics, salons, barbershops, auto shops, pet groomers, vet clinics, HVAC/plumbing offices, and local trades.

---

## Use this in 5 minutes (No coding needed)

### Human-Approval Boundary (Read First)
**This setup is 100% draft-only.** It never texts, emails, calls, cancels, or edits your calendar on its own. It only drafts the messages and flags the exceptions so you (or your front desk) review every single one and tap Send yourself.

### Option A: Copy-Paste Prompt (Fastest — works in Grok, ChatGPT, or Claude)
1. Open [`COPY_PASTE_PROMPT.md`](./COPY_PASTE_PROMPT.md) and fill in the 5-line **Business Card** at the top (Business Name, Phone, Sign-Off, Repeat No-Show Limit, Optional Open Slots).
2. Save it in your Notes app.
3. Every afternoon around 4:00 PM, paste tomorrow's appointment list and today's missed visits at the bottom, and paste the whole thing into your AI chat.
4. Review the 4-bucket **Front Desk Action Sheet**, tweak anything you want, and send only the drafts you approve.

### Option B: Grok Bot Routine (Hands-Free Afternoon Prep)
1. Open [`GROK_BOT_ROUTINE.md`](./GROK_BOT_ROUTINE.md) and fill in your Business Card.
2. Paste it into a new Grok Bot routine set for weekdays at 4:00 PM (with your calendar or schedule sheet connected read-only).
3. *(Optional)* Save [`GROK_BOT_SKILL.md`](./GROK_BOT_SKILL.md) as a reusable skill so you can also paste a quick list of no-shows anytime during the day.

---

## What It Produces (4 Clear Buckets)
1. **Tomorrow's Reminders (Drafts Ready for Your OK):** Short, friendly SMS or email reminders with easy confirm/reschedule wording. Only includes safe prep notes (like *"arrive 10 minutes early"* or *"bring insurance card"*).
2. **Missed / No-Show Rebooking (Drafts Ready for Your OK):** Warm, zero-guilt texts to recover missed visits. Uses **only** the open slots you paste — if you don't paste open slots, it asks what day/time works best instead of guessing.
3. **Hold for Front Desk (Zero Drafts Created):** Automatically holds anyone who:
   - Replied **STOP** / opted out of texts
   - Hit your repeat no-show threshold (default: 2+ prior no-shows)
   - Has a sensitive clinical, pain/emergency, or billing complaint note
   - Is missing both phone and email
4. **Already Set / Skipped (Never Double-Texted):** Skips anyone already confirmed, already rebooked, cancelled in advance, or listed twice in the same schedule export.

---

## Optional: Offline Verification Helper ($0, Python Standard Library)
Everything above works with zero code. If you want to test the exact sorting and guardrail rules locally on example data (zero network calls, zero paid APIs):

```bash
python3 appointment_helper.py --input sample_schedule.json --out-dir ./out
python3 verify_workflow.py
```

> **Note on Example Data:** `sample_schedule.json` uses a fictional clinic (**Cedar Creek Dental**) and synthetic test patients for verification only.

## License
MIT License — free to use, adapt, and share.
