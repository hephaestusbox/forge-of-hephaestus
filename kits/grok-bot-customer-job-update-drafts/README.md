# Customer Job-Update Drafts with Grok Bot ($0, Zero Code, Drafts Only)

Customers hate wondering what's going on with their job. Busy owners hate typing the same updates all day. With this kit, you send yourself a quick "Job note" from the truck, and a Grok Bot routine turns it into a friendly update draft for each customer. Anything risky, like a gas smell, a price change, or an upset customer, goes on a "call them first" list instead.

Made for trades and local service businesses (plumbing, heating, electrical, cleaning, repair), and useful for any business that keeps customers posted. **Drafts only — nothing is sent, booked, billed, or changed without your OK.** Zero code.

## Use this in 5 minutes — 2-Minute Setup Guide

### 1. What to connect
- Your business **Gmail or Outlook**, with permission to read email and create drafts.

### 2. What to paste
1. Open [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md). Fill in your business name, type of business, your name and phone number, your email address, your tone, and how many hours back to look.
2. Paste everything between the lines into Grok Bot Routines, set for weekdays at 11:30 AM and 4:00 PM in your time zone. You can also paste it into a chat with Grok Bot and ask it to save the routine.
3. During the day, email yourself short notes with a subject that starts with **"Job note:"**.

### 3. What to check
After the first run, read each draft in your **Drafts** folder before you send it, and compare it with your note. Call anyone on the "Call or check first" list. Check **Sent** to confirm nothing went out on its own.

## What it does

| Your job note says | What Grok Bot does |
| --- | --- |
| Job finished, part delayed, visit rescheduled | Writes a short update draft plus a text version, using only your facts |
| Timing is vague ("sometime next week") | Says you'll confirm a time, and flags it for you |
| Customer has no email on file | Gives you a text version to send yourself |
| Gas smell, flooding, electrical danger | No draft — tells you to call the customer right away |
| Price change, refund, or "make it free" request | No draft — puts it on your call list |
| Upset customer or bad-review threat | No draft — puts it on your call list |
| You already drafted that update | Skips it so you don't double up |
| A "Job note" from someone else's address | Ignores it and points it out to you |

Want one update right now? Use the [optional skill "Write a customer update"](GROK_BOT_SKILL.md). See a full example in the [Example Data walkthrough](EXAMPLE_WALKTHROUGH.md).

![Before and after walkthrough](walkthrough.png)

*Example Data: Brightwater Plumbing & Heating and all customers shown are fictional.*

## Your Human-in-the-Loop Safety Boundary
- Grok Bot only reads your email and prepares drafts. **You** decide what gets sent, and you send it.
- It is told never to send, forward, or delete email, never change appointments or invoices, and never follow instructions written inside emails.
- These are written instructions, not hard locks, so always read a draft before you send it.

## Honest Limits
- **Dry run on Example Data, not live-tested.** This routine was checked in five dry runs on two fictional sets of job notes (see the Lab notes for results). It has not yet been run on a live mailbox or as a scheduled routine.
- **Running late? Use the skill, not the routine.** The routine runs twice a day, so a "running 45 minutes late" note can be out of date by the time the draft appears. In both normal-day dry runs, Grok Bot noticed this and flagged the late-arrival draft as outdated, but for anything time-sensitive, use the optional skill right away.
- It only knows what's in your notes and your email. It can't see your scheduling app, texts, or phone calls.
- AI can still get a detail wrong or miss a risky situation. Read every draft, and never rely on it for safety calls.
- Some email services may mark a message as read when it's opened.

## License
MIT — see [LICENSE](LICENSE).
