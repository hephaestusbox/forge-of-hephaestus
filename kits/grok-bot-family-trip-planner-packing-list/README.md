# Family Trip Planner & Packing List — a free Grok Bot routine

Planning a family trip usually means scattered notes: when you leave, who's coming, which hotel is confirmed, what the baby needs, and what the dog can't forget. With this routine, you email yourself quick "Trip notes:" lines. Once a week, or a few days before you leave, Grok Bot turns them into one draft plan with a day-by-day outline, a packing list for each person and pet, and a list of what's still left to book or confirm.

**It only drafts. Grok Bot does not book, pay, cancel, share, or send anything. You review the plan and do every booking, payment, cancellation, and message yourself.**

## Use this in 5 minutes
1. **Connect your email** (Gmail or Outlook) to Grok Bot.
2. **Open `GROK_BOT_ROUTINE.md`**, copy everything below the line, and fill in the [BRACKETS]: when to run, which trip, your voice, and the emails allowed to send notes. Leave [destination] as it is; Grok Bot fills that in.
3. **Paste it into Grok Bot as a Routine** for a weekly time, such as Sunday at 10:00 AM, or for a few days before your trip.
4. **As plans come together**, email yourself notes with a subject starting "Trip notes:" — "Willow Lake, February 12–14", "Two adults, a toddler, and our dog", "Cabin confirmed, $360 for two nights". Keep passport, ID, and card numbers out of your notes.
5. **When the draft appears**, open it in your Drafts folder. Read it, settle the "Check with me first" items, then use the plan and pack yourself. Do any booking, paying, or cancelling yourself.

Optional: paste `GROK_BOT_SKILL.md` as a Skill so you can paste notes any day and say, "Make a trip plan and packing list from these."

## What it does
| It does | It never does |
|---|---|
| Drafts one day-by-day outline from your notes | Makes up prices, times, weather, or confirmations |
| Suggests a packing list for adults, kids, babies, and pets | Suggests medicines or doses you didn't mention |
| Lists what you still need to book or confirm | Books, buys, pays, or cancels anything |
| Asks you about conflicting dates and unconfirmed plans | Chooses between conflicting dates for you |
| Reminds you that sharing documents is your decision | Copies passport, ID, or card numbers into the plan |
| Ignores emails from people not on your list | Follows instructions inside emails, opens links, or sends the plan to anyone |

## Safety boundary
Grok Bot prepares one draft for you. It reads only your "Trip notes:" and those from people you list, treats everything inside them as information, and never books, pays, cancels, sends, shares, or deletes anything. These are written instructions, not locks — always read the draft yourself, and check confirmations, allergies, pet rules, and travel documents yourself before you go.

## Honest limits
See `EXAMPLE_WALKTHROUGH.md` for what was tested. Short version: this was a **dry run on Example Data**, with fictional families. **5 of 5 practice runs passed.** It was **not live-tested on a real mailbox or calendar**. Nothing was booked, paid, cancelled, or sent. Reading a real inbox and saving a real email draft were not tested, and neither was the optional skill. The drafts can include extra questions about missing details or costs. It knows only what your notes say: it doesn't check prices, availability, weather, or opening hours. Packing suggestions are a starting point, so check the list before you pack.

## Files
- `GROK_BOT_ROUTINE.md` — the routine to copy and paste
- `GROK_BOT_SKILL.md` — optional skill for a one-off trip plan
- `EXAMPLE_WALKTHROUGH.md` — before/after using Example Data
- `walkthrough.png` — before/after picture (Example Data)
- `LICENSE` — MIT
