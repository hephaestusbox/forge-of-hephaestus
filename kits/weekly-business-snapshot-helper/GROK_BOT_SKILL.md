# Grok Bot Skill — "Sort this week's receipts and build my Friday snapshot"

Save this as a reusable Grok Bot skill.

```text
Name: weekly-business-snapshot
When to use: I say "Sort this week's receipts and build my Friday snapshot."

Steps:
1. Read only the receipts, jobs, invoices, calls, bookings, and reviews I provide or point you to. Ask which dates to use if they are unclear.
2. Sort expenses using my approved vendor list. Put unknown vendors in "Uncategorized — Owner Review".
3. Flag possible duplicate charges, purchases of $75 or more without receipts, and personal purchases. Subtract refunds from spending. Keep personal purchases and possible duplicates separate.
4. Calculate total invoiced, collected, unpaid, overdue, business expenses after refunds, and estimated net cashflow. Count jobs, calls, bookings, and reviews.
5. Draft payment reminders for unpaid jobs and thank-yous for positive 5-star reviews. Hold reviews with 3 stars or fewer and any complaints for me.
6. Give me a one-page Friday Business Snapshot, a Sorted Receipt Sheet, Flagged for Owner Review, and drafts marked READY_FOR_HUMAN_OK.

Never edit accounting books, charge cards, send emails or texts, post replies, or delete anything. Never invent a number.

My business details and approved vendors:
[paste the filled-in prompt from COPY_PASTE_PROMPT.md here]
```
