# Friday Cash-Flow & Vendor Check-In Routine for Grok Bot ($0, Zero Code, Read-Only / Drafts Only)

Friday afternoon is a bad time to hunt through your inbox for bills. This kit gives you one calm Friday 3:30 PM Grok Bot routine. It checks your recent vendor emails and your simple weekly sales/bills sheet, then hands you a **1-Page Friday Money & Vendor Check-In**. It also prepares polite vendor follow-up drafts, such as a request for a missing invoice, a question about a price jump, or a check on a late delivery. **Drafts only, zero code.**

Made for trades, home services, local shops, bakeries, coffee shops, restaurants, and clinics.

## Use this in 5 minutes — 2-Minute Setup Guide

### 1. What to connect
- **Gmail or Outlook:** connect your business email so Grok Bot can read email and create drafts.
- **Google Sheets (optional):** connect your simple weekly sales/bills list, with view-only access. Name it **Weekly Sales & Bills** and use these columns: Date, Money in or Bill, Who, Description, Amount, Invoice #, Due date, Status, Notes. Mark each bill Paid, Unpaid, or Disputed.
- If you don't connect a sheet, Grok Bot will use your email and tell you what information is missing.

### 2. What to paste
- Copy the prompt from [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md).
- Fill in the [BRACKETS]: your business name, how you sign off, and your dollar limit for big bills.
- Paste it into Grok Bot Routines and set it for **Fridays at 3:30 PM** in your time zone.

### 3. What to check
- After the first run, read the 1-page Friday check-in and compare the amounts with your original bills.
- Open **Drafts** and **Sent** to confirm the follow-ups are waiting as drafts and nothing went out on its own.

Need to look at one bill in the middle of the week? Use the [optional skill](GROK_BOT_SKILL.md). To see how a week could look, read the [Example Data walkthrough](EXAMPLE_WALKTHROUGH.md).

![Before and after walkthrough](walkthrough.png)

*Example Data: Cedar & Pine Bakery and all vendors, emails, and amounts shown are fictional.*

## Your Human-in-the-Loop Safety Boundary
- **Read-only on your sheet:** Grok Bot never edits numbers, never pays a bill, and never moves money.
- **Drafts only on email:** Every vendor follow-up draft ends with: *"Saved as a draft. You review and send."* This is a private reminder for you. Delete that last line before you click Send.
- **Held for you personally:** Disputed vendor charges, bills over your dollar limit, bank notices, and tax/legal emails are always **held for you personally**, with no draft.
- Grok Bot never deletes, archives, or forwards email.

These boundaries are written instructions to Grok Bot. Review your check-in and drafts yourself, and pause the routine if anything looks wrong.

## Honest Limits
- This routine has **not yet been run against a live third-party mailbox or live spreadsheet**. It is a ready-to-paste Grok Bot setup built for human-approved testing on your own inbox and sheet. The walkthrough is a written illustration, not a recorded run.
- It only sees bills and receipts that arrive by email or sit in your connected sheet. Paper invoices and cash purchases won't show up unless you add them to your sheet.
- AI can misread messy vendor threads or totals. Always verify dollar amounts before paying or sending.
- The check-in compares recorded money received with upcoming bills. It is not your bank balance, and it is not accounting, tax, or legal advice.
- This kit costs nothing extra to copy and use. You need access to Grok Bot and the email account you connect.

## License
MIT — see [LICENSE](LICENSE).
