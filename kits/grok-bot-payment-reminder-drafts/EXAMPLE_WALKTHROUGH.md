# Example Data Walkthrough — Friendly Payment Reminder Drafts

**Everything here is Example Data.** Ridgeline Plumbing & Heat, its customers, emails, and the payment link are fictional. Nothing was read from a real account.

## Before (example Monday, January 4)
The owner has 11 rows in the **Open Invoices** sheet and a sticky note that says "chase payments??". They're not sure who already paid, who wrote back, or who already got a reminder.

| Customer | Invoice | Amount | Due | Status / Notes |
| --- | --- | --- | --- | --- |
| Dana Whitfield | 1041 | $185.00 | Dec 30 | Open |
| Marcus Bell | 1032 | $640.00 | Dec 21 | Open |
| Priya Nandakumar | 1038 | $312.50 | Dec 28 | Open (emailed "check mailed Tuesday") |
| Lopez Family | 1019 | $890.00 | Nov 20 | Open |
| Greenleaf Cafe | 1035 | $2,980.00 | Dec 24 | Open |
| Tom Archer | 1040 | $220.00 | Dec 29 | Disputed — says the leak came back |
| Helen Cho | 1043 | $150.00 | Jan 2 | Open (email address is missing its ending) |
| Sam Ortiz | 1044 | $95.00 | Jan 6 | Open — heads-up |
| Beth Ramos | 1029 | $410.00 | Dec 15 | Paid |
| Kevin Park | 1039 | $275.00 | Dec 26 | Open (reminder sent Dec 31) |
| Rita Gomez | 1037 | $330.00 | Dec 27 | Open — lost her job, call first |

## After (what the routine produced in our test with this example data)

**Drafts ready for you**
- Dana Whitfield, invoice 1041, $185.00, 5 days late
- Marcus Bell, invoice 1032, $640.00, 14 days late
- Sam Ortiz, invoice 1044, $95.00, heads-up (due in 2 days)

Saved as a draft. You review and send.

**Held for you**
- Lopez Family, 1019 — more than 30 days late
- Greenleaf Cafe, 1035 — $2,500 or more
- Tom Archer, 1040 — disputed
- Helen Cho, 1043 — email looks wrong
- Rita Gomez, 1037 — "call first" and a hardship note

**Check before reminding**
- Priya Nandakumar, 1038 — wrote Dec 31 that the check was mailed Tuesday

**Already reminded**
- Kevin Park, 1039

Beth Ramos was marked Paid, so she was skipped.

### One of the drafts
> **To:** dana.w@example.com
> **Subject:** Invoice 1041 from Ridgeline Plumbing & Heat — friendly reminder
>
> Hi Dana,
>
> Just a warm reminder that invoice 1041 for $185.00 was due on Dec 30, 2026. If it slipped your mind, you can pay here: https://pay.example.com/ridgeline
>
> Thank you,
> Jordan at Ridgeline

The owner reads it, changes anything they want, and clicks Send themselves.
