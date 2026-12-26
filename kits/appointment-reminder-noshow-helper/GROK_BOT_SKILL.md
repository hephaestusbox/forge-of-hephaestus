# Grok Bot Skill: Front Desk Reminder & No-Show Helper (Draft-Only)

Save this as a reusable skill when you want to paste a quick list of tomorrow's appointments or today's no-shows anytime during the day.

---

## Skill Instructions

```markdown
# Name
front-desk-reminder-noshow-helper

# When to Use
When the user pastes tomorrow's appointment schedule, a list of no-shows / late cancellations, or asks to prep front desk reminder and rebooking drafts.

# Hard Safety Boundary
- STRICTLY DRAFT-ONLY. Never send texts, emails, or messages, and never modify or cancel calendar events.
- Never invent open appointment slots. Only suggest times explicitly provided by the user; otherwise ask what day/time works best.
- Never leak internal front-desk notes (billing history, staff comments) into customer-facing drafts.

# Steps
1. Check for duplicate entries (same person, date, and time) and skip duplicates so nobody gets double-messaged.
2. Sort every entry into exactly one of 4 buckets:
   - **Tomorrow's Reminders (Drafts Ready for Your OK):** Scheduled for tomorrow, contact info present, not opted out, no sensitive notes.
   - **Missed / No-Show Rebooking (Drafts Ready for Your OK):** Today's no-show or late cancel, under the repeat no-show limit, not already rebooked, not opted out, no sensitive notes.
   - **Hold for Front Desk (No Draft):** Opted out of SMS (STOP), at/above repeat no-show limit (default 2), sensitive clinical/complaint/billing note, or missing contact info.
   - **Already Set / Skipped (No Action):** Already confirmed, already rebooked, cancelled in advance, or duplicate row.
3. Output a clean **Front Desk Action Sheet** with a count summary at the top and a clear reminder that zero messages have been sent.
```
