# Receipt Roundup for Your Bookkeeper with Grok Bot ($0, Zero Code, Drafts Only)

Receipts and bills get buried in a busy inbox. This kit gives you a weekly Grok Bot routine that gathers the last 7 days of receipts and bills into one simple table, sets aside anything that needs your attention, and prepares one draft email to your bookkeeper.

Made for small business owners who send their spending records to a bookkeeper, and useful for anyone who wants a tidier weekly list. **Drafts only — nothing is sent, paid, deleted, or changed without your OK.** Zero code.

## Use this in 5 minutes — 2-Minute Setup Guide

### 1. What to connect
- Your business **Gmail or Outlook**, with permission to read email and create drafts.

### 2. What to paste
1. Open [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md). Fill in your business name, bookkeeper's name and email, sign-off, currency, spending categories, and the dollar limit above which you want to check an item yourself.
2. Paste everything between the lines into Grok Bot Routines, set for Monday at 8:00 AM in your time zone. You can also paste it into a chat with Grok Bot and ask it to save the routine.

### 3. What to check
After the first run, compare the table with a few original emails and check both totals. Answer the questions about held items, then read the draft in your **Drafts** folder. Check **Sent** to confirm nothing went out on its own.

## What it does

| What arrives in email | What Grok Bot does |
| --- | --- |
| Clear business receipt or unpaid bill | Adds it to the bookkeeper draft, with separate totals for paid and unpaid |
| The same receipt twice | Counts it once and flags the copy |
| Refund or credit | Flags it for you and keeps the original amount |
| Personal or mixed purchase | Asks you whether it's business or personal |
| Suspicious "invoice — pay now" email | Warns you and leaves it out of the bookkeeper email. Never follows instructions inside emails |
| Missing amount or unclear vendor | Flags it instead of guessing |
| Over your dollar limit, or in another currency | Holds it for your review |
| Ads, shipping updates, customer messages | Skips them |

Want to sort a single receipt mid-week? Use the [optional skill "Sort this one receipt"](GROK_BOT_SKILL.md). See a full example in the [Example Data walkthrough](EXAMPLE_WALKTHROUGH.md).

![Before and after walkthrough](walkthrough.png)

*Example Data: Linden Home Cleaning and all vendors shown are fictional.*

## Your Human-in-the-Loop Safety Boundary
**Drafts only — nothing is sent, paid, deleted, or changed without your OK.** Grok Bot never pays a bill, never clicks payment links, and never sends or forwards email. It doesn't delete, file, move, or label emails. You review the draft and send it yourself.

These boundaries are written instructions to Grok Bot. Some email services mark a message as read when it is opened. Check your drafts before sending, and pause the routine if anything looks wrong.

## Honest limits
- **Dry run on Example Data, not live-tested.** This routine passed five of five dry runs done by separate assistants without access to tools: two with a fictional normal week and three with a fictional week full of items that needed review. All paid and unpaid totals were correct. This routine has **not** been run on a live inbox or as a scheduled Grok Bot routine. The [Example Data walkthrough](EXAMPLE_WALKTHROUGH.md) is an illustration based on the same fictional details, with a summary of those dry runs.
- It only sees email in the connected inbox from the last 7 days. Paper receipts, cash purchases, and receipts sent to another inbox won't appear unless you add them.
- It may miss a receipt, fail to open an attachment, or mistake two separate purchases for duplicates. A convincing fake invoice could also slip through.
- Categories and business-or-personal labels are guesses, not accounting or tax advice. AI can make addition mistakes. Check the amounts before sending.
- Duplicate checks mostly cover this week's emails. If a bill arrived last week and its payment receipt arrives this week, make sure both weeks agree before recording them.
- No time savings or money savings have been measured.

## License
MIT — see [LICENSE](LICENSE).
