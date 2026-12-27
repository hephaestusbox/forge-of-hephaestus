# Front Desk FAQ Answer & Handoff Helper ($0, draft-only)

Turns a pile of customer questions (texts, emails, website forms) into one **Front Desk Answer Sheet**: reply drafts written only from the answers you approved, urgent safety messages flagged for an immediate call, and tricky ones (complaints, custom prices, unknown questions) held for you, with no draft.

## Use this in 5 minutes
1. Open **COPY_PASTE_PROMPT.md** and copy the box.
2. Fill in your business name, sign-off, emergency line, and your approved answers (hours, area, fees, payment, booking, warranty).
3. Save it in your Notes app.
4. When questions come in, paste them at the bottom and run it in Grok, ChatGPT, or Claude.
5. Read each draft, then copy and send the ones you like yourself.

Want it hands-free? Use **GROK_BOT_ROUTINE.md** (twice-a-day sheet) or **GROK_BOT_SKILL.md** (answer one message on demand).

## Your approval boundary
- It **only writes drafts**. Nothing is sent, replied to, or deleted, only in the ways you approve.
- It **never makes up** a price, time, or fact. If your approved answers don't cover it, it hands it to you.
- **Safety messages** (gas smell, flooding, burst pipe, CO alarm, sparks, smoke) always come to you as "call back now", never as a canned reply.

## What's in this folder
| File | What it is |
|---|---|
| COPY_PASTE_PROMPT.md | The main copy-paste prompt for any AI chat |
| GROK_BOT_ROUTINE.md | Twice-a-day Grok Bot routine (read-only, drafts only) |
| GROK_BOT_SKILL.md | Reusable "answer this customer" Grok Bot skill |
| sample_inbox.json | **Example test data**: a fictional plumbing shop, 14 fictional messages, fake 555 numbers |
| faq_helper.py | Optional offline checker (Python 3, no installs, no internet) that sorts the sample the same way |
| verify_workflow.py | 25 checks that prove the sorting rules work |
| probe_edge_cases.py | Extra tricky messages so you can see the known limits |

Optional check (if you have Python 3): `python3 verify_workflow.py` should print `25/25 checks passed`.

## Honest limits
- It matches words, it doesn't truly understand. A message like "No gas smell, just asking your hours" still gets flagged urgent. That's on purpose: a false alarm costs a phone call, a missed one could cost much more.
- If a customer asks in different words than your list (for example "Do you work on Sundays?" instead of "hours"), it holds the message for you instead of answering. Add the phrases your customers really use.
- It's English-only in testing. A Spanish question was held for the owner, not answered.

MIT licensed. Example data only; no real customers.
