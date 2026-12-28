# Weekly Business Snapshot & Receipt Sorter ($0, Read-Only / Draft-Only)

Turn a messy week of receipts, jobs, calls, bookings, and customer reviews into one Friday summary, a sorted receipt list, and a short list of things only you can decide.

## Use this in 5 minutes
1. Open [COPY_PASTE_PROMPT.md](COPY_PASTE_PROMPT.md) and copy the whole prompt.
2. Fill in your business name and the vendors you regularly buy from.
3. Paste this week's receipts, jobs and invoices, calls and bookings, and customer reviews at the bottom. Remove card numbers and other sensitive details first.
4. Run it in Grok, ChatGPT, or Claude.
5. Check the totals and the flagged items. Copy and send only the drafts you approve.

Want it every Friday? Use [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md). To run it whenever you need it, use [GROK_BOT_SKILL.md](GROK_BOT_SKILL.md).

## Your approval boundary
- **Read-only summary and drafts only.** It reads the information you provide and prepares a report.
- It **never edits your accounting books**, never charges cards or customers, and never sends emails or texts or posts review replies without your approval.
- Every draft is marked **READY_FOR_HUMAN_OK** (waiting for your OK). You decide what to do next.
- This is an organizing aid, not tax or accounting advice. Check with your bookkeeper before filing.

## See it with Example Test Data
The images below use **Example Test Data** for **Alder Creek Landscaping**, a fictional landscaping business.

- [1. The messy week](screenshots/01-messy-week-input.png)
- [2. The Friday snapshot](screenshots/02-friday-snapshot.png)
- [3. Items flagged for the owner](screenshots/03-flagged-for-owner.png)

![Example Test Data: messy week input](screenshots/01-messy-week-input.png)

![Example Test Data: Friday snapshot](screenshots/02-friday-snapshot.png)

![Example Test Data: flagged for owner](screenshots/03-flagged-for-owner.png)

## How it sorts your week
| Situation | What happens |
|---|---|
| Vendor you recognize | Sorted into Materials & Supplies, Fuel & Vehicle, Equipment & Tools, Software & Admin, Marketing, or Meals |
| Unknown vendor | Marked **Uncategorized — Owner Review**. It stays in spending totals so money isn't lost from view |
| Same vendor, amount, and date | Flagged as a possible duplicate and left out of proposed totals until you check |
| Refund or credit | Subtracted from spending, not added as another expense |
| Personal purchase | Flagged and kept separate from business expenses |
| $75 or more with no receipt | Flagged so you can find the receipt |
| Unpaid completed job | Friendly payment reminder drafted for the remaining balance |
| Review with 3 stars or fewer, or a complaint | Held for you, with no reply drafted |
| Positive 5-star review | Short thank-you drafted for your OK |

The $75 receipt check is a conservative reminder used by this kit. The IRS uses $75 for certain travel-expense documentation; other recordkeeping rules still apply to smaller purchases. Keep your receipts.

## What's in this folder
| File | What it is |
|---|---|
| [COPY_PASTE_PROMPT.md](COPY_PASTE_PROMPT.md) | Main copy-paste prompt for any AI chat |
| [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md) | Friday 4:00 PM Grok Bot routine |
| [GROK_BOT_SKILL.md](GROK_BOT_SKILL.md) | On-demand Grok Bot skill |
| [sample_week.json](sample_week.json) | **Example Test Data**: 16 expenses and refunds, 8 jobs, 6 calls and bookings, 5 reviews |
| [snapshot_helper.py](snapshot_helper.py) | Optional offline checker |
| [verify_workflow.py](verify_workflow.py) | 28 automated checks |
| [probe_edge_cases.py](probe_edge_cases.py) | Extra tricky cases |

## Optional offline check
If you have Python 3, open a terminal in this folder and run:

```bash
python3 verify_workflow.py
python3 probe_edge_cases.py
python3 snapshot_helper.py sample_week.json out
```

No installs or internet connection are needed. The last command creates a report in `out/`; you can delete that folder afterward. To use your own data, copy `sample_week.json`, replace its contents, and add your regular vendors to the approved vendor list in `snapshot_helper.py`.

## Honest limits
- Two real purchases at the same store for the same amount on the same day will look like duplicates. Check before removing either one.
- An unmarked personal purchase at a business store won't be recognized as personal.
- Review checks only recognize common English complaint words.
- Estimated net cashflow is money collected on this week's invoices minus this week's business expenses. It is not accounting profit.
- The automated tests cover the offline checker. AI chat answers can vary, so review every report.

MIT licensed. All sample walkthroughs are **Example Test Data**.
