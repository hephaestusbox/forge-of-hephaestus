# Meeting Notes, Action Items & Follow-Up Draft Helper ($0, Draft-Only)

## Use this in 5 minutes
1. Open [COPY_PASTE_PROMPT.md](COPY_PASTE_PROMPT.md) and copy everything inside the box.
2. Fill in your meeting name, the people who attended, and your sign-off.
3. Remove anything highly sensitive before pasting. Mark any other notes you don't want shared with **[Private]**.
4. Paste your messy meeting notes or rough transcript at the bottom and run it in Grok, ChatGPT, or Claude.
5. Compare the result with your original notes. Fill in any missing owners or dates yourself.
6. Copy only the follow-up email draft, edit it, and send it yourself when you're happy with it.

Want a daily version? Use [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md) for a 4:30 PM weekday recap, or [GROK_BOT_SKILL.md](GROK_BOT_SKILL.md) whenever you say, "Turn these meeting notes into action items and a follow-up draft."

## Your approval boundary
- **Drafts only.** You review and approve every follow-up.
- It never sends follow-up emails.
- It never creates calendar invites or changes your calendar.
- It never guesses missing owners or due dates. Missing details are flagged for you.
- It never includes private, HR, or off-the-record notes in shared follow-up drafts.
- Keep the full meeting brief to yourself. It contains a private section. Share only the separate follow-up email draft after reviewing it.

## See it work — Example Test Data
These images use **Example Test Data** for a fictional small team: **Willamette Coffee Roasters — Weekly Ops & Wholesale Check-In**. All people, phone numbers, and email addresses in the sample are fictional.

**1. Messy notes before sorting**

![Example Test Data: raw meeting notes](screenshots/01-raw-notes.png)

**2. Decisions and action items sorted out**

![Example Test Data: clean action sheet](screenshots/02-clean-action-sheet.png)

**3. Unclear and private notes held back, with a follow-up waiting for approval**

![Example Test Data: held and private notes beside the follow-up draft](screenshots/03-held-private-and-draft.png)

## What's in this folder
| File | What it is |
|---|---|
| [COPY_PASTE_PROMPT.md](COPY_PASTE_PROMPT.md) | The main no-code prompt for Grok, ChatGPT, or Claude |
| [GROK_BOT_ROUTINE.md](GROK_BOT_ROUTINE.md) | End-of-day Grok Bot routine, weekdays at 4:30 PM |
| [GROK_BOT_SKILL.md](GROK_BOT_SKILL.md) | Reusable on-demand Grok Bot skill |
| [sample_meeting.json](sample_meeting.json) | **Example Test Data**: 16 messy notes from a fictional coffee roaster |
| [meeting_helper.py](meeting_helper.py) | Optional offline checker that sorts notes using fixed rules |
| [verify_workflow.py](verify_workflow.py) | 25 automated checks |
| [probe_edge_cases.py](probe_edge_cases.py) | Extra tricky cases and known limits |
| [LICENSE](LICENSE) | MIT license |

## Optional offline checker
You don't need this to use the copy-paste prompt. If you have Python 3, run these from this folder. No installation or internet connection is needed.

```bash
python3 -B verify_workflow.py
python3 -B probe_edge_cases.py
python3 -B meeting_helper.py sample_meeting.json ../meeting-output
```

The last command creates an owner-only report and a separate \`follow_up_draft.txt\`. Only consider sharing the separate draft, after you review it.

The offline checker recognizes one note per line. Use forms such as:
- \`Decided: Keep the current delivery days.\`
- \`Hannah will send the order form by Friday.\`
- \`TODO: Update the display | Owner: Priya | Due: January 4\`
- \`[Private] ...\` for a single private note.
- \`[Private]\` on its own line starts a private section; \`[End private]\` ends it.

Owners must match a name in the sample's attendee list. Dates are kept as written.

## Honest limits
- The optional offline checker follows fixed English-language rules. It is not an AI model and will miss some natural ways of describing decisions or tasks.
- Privacy filtering depends on recognizable words and labels. An unmarked sensitive note can slip through. Remove sensitive material before using any AI tool, and read every draft before sending.
- The checker may also hold harmless notes that mention a sensitive word. That's intentional.
- The automated tests cover the offline checker only. The copy-paste prompt, routine, and skill were not run in a live AI chat for this kit. AI responses can vary.
- Free AI accounts may have usage limits. This kit itself requires no paid service.

MIT licensed. All sample content is **Example Test Data**.
