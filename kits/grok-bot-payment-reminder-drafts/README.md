# Friendly Payment Reminder Drafts for Grok Bot ($0, Zero Code, Drafts Only)

Chasing unpaid invoices is awkward, so it slips. This kit gives you one Grok Bot routine that checks your invoice list twice a week, writes polite reminder emails for the customers who are a little late, and hands you everything tricky instead of guessing.

Made for small businesses that send invoices: trades, home services, cleaners, landscapers, tutors, clinics, and local shops. **Drafts only, zero code.**

## Use this in 5 minutes — 2-Minute Setup Guide

### 1. What to connect
- Your business **Gmail or Outlook**, with permission to read email and create drafts.
- **Google Sheets**, viewing only if your connection settings offer it.

### 2. What to set up and paste
1. Make a Google Sheet called **Open Invoices** with these columns: Customer, Email, Invoice #, Amount, Due date, Status, Notes. Status is Open, Paid, Payment plan, or Disputed.
2. Open [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md), fill in the [BRACKETS] (business name, payment link, phone, how you sign emails, and the dollar amount you always want to handle yourself).
3. Paste it into Grok Bot Routines, set for Monday and Thursday at 9:00 AM. You can also paste it into a chat with Grok Bot and ask it to save the routine.

### 3. What to check
After the first run, open your **Drafts** folder and read each reminder. Check your **Sent** folder to confirm nothing went out. Change any wording you don't like.

**Your approval comes first:** Grok Bot only prepares drafts. Nothing reaches a customer until you read it and click Send. It never charges anyone, never adds fees, and never changes your invoice list.

## What it does

| Invoice situation | What Grok Bot does |
| --- | --- |
| 1–7 days late | Writes a short, warm reminder |
| 8–30 days late | Writes a friendly but clearer reminder that invites questions |
| Due in 3 days, and you wrote "heads-up" | Writes a short heads-up |
| Customer recently wrote about the bill | No draft. Tells you what they said |
| Already reminded in the last 6 days | No draft. Lists it so you know |
| Disputed, payment plan, "call first", hardship, over 30 days late, big amount, or bad email | No draft. Held for you with the reason |
| An email asks it to mark something paid or skip its rules | No draft. Flagged as an odd message for you to read |

Want one reminder right now? Use the [optional skill](GROK_BOT_SKILL.md). See a full example in the [Example Data walkthrough](EXAMPLE_WALKTHROUGH.md).

![Before and after walkthrough](walkthrough.png)

*Example Data: Ridgeline Plumbing & Heat and all customers shown are fictional.*

## Your Human-in-the-Loop Safety Boundary
- The summary ends the drafts section with: *"Saved as a draft. You review and send."*
- It never sends email, never charges a card, never adds late fees or interest, and never edits your sheet.
- Anything sensitive comes to you with no draft.

These boundaries are written instructions to Grok Bot. Check your drafts before sending, and pause the routine if anything looks wrong.

## Honest limits
- We ran this routine on fictional example invoices and emails pasted into an AI assistant, five times across two example weeks. We have **not** yet run it on a live inbox or live Google Sheet. No time savings or payment results have been measured.
- The first version wrote a reminder to a customer whose email tried to tell the assistant to mark the bill paid. It didn't obey the email, but it also didn't warn the owner. We added the "odd message" rule, and the retest held that invoice for the owner.
- It only knows what's in your sheet and the last 14 days of email. If someone paid by phone or in person, mark the row Paid first.
- AI can misread messy email threads. Read every draft before sending.

## License
MIT — see [LICENSE](LICENSE).
