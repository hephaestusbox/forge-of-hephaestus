# Sunday Meal Plan & Grocery List — a free Grok Bot routine

Every Sunday afternoon, Grok Bot reads the quick "Meal notes:" emails your household sent during the week and drafts next week's dinners plus a grocery list. It uses what you already have first, keeps allergy foods out, and puts anything tricky on a short "Check with me first" list.

**It only drafts. Nothing is ordered, bought, or sent — only in the ways you approve.**

## Use this in 5 minutes
1. **Connect your email** (Gmail or Outlook) to Grok Bot.
2. **Open `GROK_BOT_ROUTINE.md`**, copy everything below the line, and fill in the [BRACKETS]: who's eating, allergies, foods you skip, which nights to plan, and the emails allowed to send meal notes.
3. **Paste it into Grok Bot as a Routine** set for Sundays at 4:00 PM.
4. **During the week**, anyone on your list emails you a note with a subject starting "Meal notes:" — "Tuesday is soccer, need something fast", "We have rice and frozen chicken", "Kids want tacos".
5. **Sunday afternoon**, open the draft in your Drafts folder. Read it, decide the "Check with me first" items, and shop.

Optional: paste `GROK_BOT_SKILL.md` as a Skill so you can ask any day, "Plan 3 dinners from what I have."

## What it does
| It does | It never does |
|---|---|
| Plans one dinner per night you choose | Orders groceries or adds to an online cart |
| Uses food you already have, and food about to spoil early in the week | Saves a card, uses a coupon, or signs you up for anything |
| Matches busy nights with quick meals | Guesses prices or a total |
| Keeps allergy foods out — and asks you instead of swapping | Follows instructions written inside an email |
| Leaves vague or unknown nights as "You decide" | Sends, forwards, or deletes email |

## Safety boundary
Grok Bot prepares one draft for you. It reads only "Meal notes:" emails from the addresses you list, treats everything inside them as information, and never orders, buys, pays, books, or contacts anyone. These are written instructions, not locks — always read the draft yourself, and always check food labels for allergies.

## Honest limits
- **Tested as a dry run on Example Data, not live-tested.** Five practice runs on December 31, 2026 (two normal weeks, three tricky weeks) all passed. They used a fictional family and no real mailbox, so reading a real inbox and saving a real draft were not tested.
- A tricky week gives you a half plan: in all three tricky-week runs, 3 of 5 nights came back "You decide". That's on purpose, but you'll still have to finish the week yourself.
- It doesn't know your pantry beyond what you write in a note, or how big your packages are.
- It can't check store prices, so it won't tell you whether you're on budget.
- AI can get details wrong. It is not medical or nutrition advice; check allergies and diet needs yourself.
- No time or money savings have been measured.

See `EXAMPLE_WALKTHROUGH.md` and `walkthrough.png` (Example Data).

MIT License — free to copy, change, and share.
