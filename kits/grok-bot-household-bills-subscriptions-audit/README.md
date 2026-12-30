# Monthly Household Bills, Renewals & Subscription Audit Routine for Grok Bot ($0, Zero Code, Read-Only / Drafts Only)

On the 1st of each month, one calm Grok Bot routine scans your last 35 days of email receipts, renewal warnings, and price-increase notices. It hands you a **1-Page Monthly Bills & Renewals Checkup**, so you can catch surprise renewals, price hikes, and forgotten subscriptions before they charge you again. It drafts optional cancel or pause emails only when you ask. **Read-only & drafts only, zero code.**

## Use this in 5 minutes — 2-Minute Setup Guide

### 1. What to connect
Connect your personal **Gmail or Outlook** to Grok Bot, with permission to read email and create drafts. No bank login or credit card connection needed.

### 2. What to paste
Copy the prompt from [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md) and fill in the [BRACKETS]: your name and how many days ahead you want a warning (for example, 14 days). Paste it into Grok Bot Routines and set it for the **1st of each month at 9:00 AM**, in your time zone.

### 3. What to check
After the first run, read the 1-page checkup and compare a few items with the original emails. Then open your **Sent** folder and confirm that nothing went out on its own.

**You stay in control:** Grok Bot reads your email and prepares a summary. It doesn't cancel, pay, or send anything.

## Your Human-in-the-Loop Safety Boundary
- **Read-only on your inbox.** Grok Bot never cancels an account, never pays a bill, never clicks links, and never sends an email on its own. It leaves your emails where they are.
- **Drafts only when you ask.** Optional cancel, pause, downgrade, or billing-question emails are drafted only when you name the service and say what you want. Every draft is reported with: *"Saved as a draft. You review and send."*
- **Sensitive email is left alone.** Bank security alerts, medical or insurance claims, and anything else sensitive get a 1-line heads-up and are **never touched**.

These boundaries are instructions you give Grok Bot, not a lock on your email account. If anything looks wrong, pause the routine.

![Before and after walkthrough](walkthrough.png)

*Example Data: A fictional household inbox. All people, companies, and email addresses shown are made up.*

## What's in this kit
- [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md) — the monthly routine to copy and paste.
- [GROK_BOT_SKILL.md](GROK_BOT_SKILL.md) — an optional quick check you can run anytime.
- [EXAMPLE_WALKTHROUGH.md](EXAMPLE_WALKTHROUGH.md) — a before-and-after walkthrough with **Example Data**.

## Honest Limits
- This is a ready-to-paste Grok Bot setup, built for testing on your own inbox with your approval. It has **not yet been run against a live third-party mailbox**. The walkthrough is a written illustration, not the result of a live run.
- It only sees bills and subscriptions that send email receipts or renewal notices. Charges that only show up on a credit card or bank statement, with no email, won't appear. Neither will receipts sent to another family member's email.
- It looks back 35 days. An annual subscription that sends no renewal warning may be missed.
- A once-a-month checkup can miss a short free trial that starts and ends between two monthly checkups. Use the optional quick check when you start a trial.
- AI can misread bundled receipts or promotional emails, so always double-check before canceling.
- The kit is free to copy. It uses your existing Grok Bot plan and email account.

## License
MIT — see [LICENSE](LICENSE).
