# Google Review Request & Reply Helper ($0, Draft-Only)

Turn finished visits into warm Google review request drafts, and turn new Google/Yelp reviews into calm, privacy-safe reply drafts — **without ever sending a text, sending an email, or posting a reply behind your back**.

Built for less tech-savvy small and medium business owners: local service shops, dental and medical clinics, salons, restaurants, and contractors.

---

## Use this in 5 minutes

Pick whichever path fits how you work today. Both are **$0** and require **zero coding**.

### Path A: Set up a Grok Bot Routine (+ optional Skill)
1. Open [`GROK_BOT_ROUTINE.md`](GROK_BOT_ROUTINE.md).
2. Fill in the 4-line **Your Business Card** (Business Name, Google Review Link, Direct Resolution Phone/Email, Industry/Privacy Note).
3. Paste the prompt into a new Grok Bot routine (for example, once each morning for yesterday's completed visits, and once in the afternoon for new review notifications) with your email connected.
4. Grok Bot checks for new Google/Yelp review notifications **and** your daily completed-visit list, then puts clean, ready-to-approve drafts with safety badges in front of you to approve, edit, or skip.

*(Optional: add [`GROK_BOT_SKILL.md`](GROK_BOT_SKILL.md) to your Grok Bot skills so your bot remembers your voice, anti-review-gating rules, de-escalation rules, and privacy boundaries in every chat.)*

### Path B: Copy-Paste into Any AI Chat (Grok, ChatGPT, Claude)
1. Open [`COPY_PASTE_PROMPT.md`](COPY_PASTE_PROMPT.md) and copy the whole box.
2. Fill in your 4 business lines once and save it in your Notes app.
3. Paste today's completed visits or a new review (with its star rating) at the bottom.
4. You get:
   - A **safety badge** for each item (Review Request / Make It Right First / Skip / Manual Check / Positive Reply / Mixed Review / De-escalate Offline / Privacy-Safe Reply / Legal or Safety Hold / Wrong Business or Spam)
   - A **review request draft** (short text + email) for happy finished visits
   - A **public reply draft** you can copy into Google or Yelp after you approve it
   - A **1-line reason** for each badge

---

## Human-Approval Boundary (Hard Rule)

> **Nothing is ever sent or posted automatically.**
> Every template and helper in this kit is strictly **draft-only**. No review request text or email goes out, and no public review reply is posted, until **you** read every word and send, post, copy, edit, or skip it yourself.

Built-in safety rules:
- **No review gating, no incentives:** every eligible customer is asked the same friendly way — never "if you're happy", never "leave us 5 stars", never a discount or gift card for a review.
- **Make it right first:** if a visit has an unresolved complaint, no review is requested; you get a gentle care check-in draft instead.
- **Privacy-safe public replies at every star rating:** replies never confirm someone is a patient or repeat treatment, billing, insurance, or claim details — even on a 5-star review.
- **Calm de-escalation:** 1–2 star reviews get a kind, non-defensive reply that invites an offline call.
- **Legal or injury holds:** reviews that threaten legal action or claim an injury get no public reply draft — only an internal hold note for the owner (and counsel if needed).

---

## What's Inside This Kit

| File | What it does |
| --- | --- |
| `GROK_BOT_ROUTINE.md` | Copy-paste Grok Bot routine prompt that handles review notifications and daily completed-visit lists |
| `COPY_PASTE_PROMPT.md` | Copy-paste prompt that works in Grok, ChatGPT, or Claude with zero setup |
| `GROK_BOT_SKILL.md` | Optional reusable Grok Bot Skill template for your shop's voice, gating, de-escalation, and privacy rules |
| `sample_reviews_and_jobs.json` | 12 realistic **synthetic/example** items (fictional clinic: Cedar Creek Family Dental) |
| `review_helper.py` | Optional $0 offline Python 3 guardrail & draft checker (zero external libraries) |
| `verify_workflow.py` | Optional verification script (12 core items + 4 edge-case regressions + 3x determinism + 6 negative tests) |
| `LICENSE` | MIT License (free to use and customize) |

---

## Real Verification Results (Synthetic Example Data)

Tested locally on **12 synthetic example items + 4 stress-test edge-case regressions** (clearly labeled example data, fictional clinic *Cedar Creek Family Dental*, reserved `555-01xx` phone numbers and `@example.test` emails):

**Completed visits (5):**
- `ITEM-01` Happy routine cleaning → `REVIEW_REQUEST_DRAFT`: 213-character SMS + email draft with the direct review link, no gating, no incentives.
- `ITEM-02` Happy emergency tooth-fix visit → `REVIEW_REQUEST_DRAFT`: personalized 271-character SMS ("thank you for trusting … with your emergency visit today") + email draft.
- `ITEM-03` Unresolved pain + billing complaint → `MAKE_IT_RIGHT_FIRST`: no review request; gentle care check-in draft with no review link.
- `ITEM-04` Opted out / already reviewed recently → `SKIP_ALREADY_ASKED_OR_OPTOUT`: 0 drafts.
- `ITEM-05` Blank phone + malformed email → `INVALID_CONTACT`, flagged `MANUAL_CHECK_NEEDED`: 0 drafts.

**Incoming Google/Yelp reviews (7):**
- `ITEM-06` 5-star praise naming hygienist Maya and a painless cleaning → `POSITIVE_REPLY`: specific thank-you that mentions Maya.
- `ITEM-07` 4-star "great staff, parking was tight" → `POSITIVE_REPLY`: appreciative reply that acknowledges parking.
- `ITEM-08` 3-star "friendly dentist, 30-minute wait" → `MIXED_REPLY`: grateful, acknowledges the wait, invites direct feedback.
- `ITEM-09` 1-star wait time + confusing bill → `DEESCALATE_OFFLINE`: calm reply, no arguing, no billing details, invites a call to the office manager.
- `ITEM-10` 1-star naming a root canal, tooth #14, and claim #88412 → `PRIVACY_SAFE_REPLY`: generic reply that does not confirm a patient relationship or repeat any detail.
- `ITEM-11` 1-star "calling my lawyer" + injury claim → `LEGAL_OR_SAFETY_HOLD`: no public reply; internal hold note for owner/counsel only.
- `ITEM-12` 1-star "worst oil change ever, scratched my bumper" → `WRONG_BUSINESS_OR_SPAM`: polite "may be meant for another business" draft + note to consider flagging on Google Business Profile.

- **4/4 edge-case regressions passed**, including a 5-star review that mentions a root canal and a "$420 balance" (reply stays generic) and a visit note saying "no complaint at all" (review request is NOT suppressed).
- **6/6 negative guardrail tests** confirmed the checker catches review-gating and incentive phrases, leaked private details/claim numbers, a defensive reply, and an oversized 340-character SMS.
- **0 auto-sends, 0 auto-posts, 0 guardrail violations, 3/3 identical runs.**

### Honest Limits
- **The optional offline Python helper uses keyword rules.** It is a deterministic guardrail checker, not a writer that understands every nuance. For real day-to-day use, the Grok Bot Routine or Copy-Paste Prompt (Path A or Path B) writes more natural drafts — still review every word.
- **Privacy rules are configured by industry.** The strict "never confirm a patient" behavior applies when the Industry is dental/medical/clinic/healthcare. Other businesses should still avoid sharing private customer details publicly.
- **Not legal or HIPAA advice.** Privacy-safe wording lowers risk, but clinics should follow their own privacy policies and ask counsel about legal threats.
- **Google decides on review removal.** The kit only reminds you that you can flag a suspected wrong-business or spam review.
- **Draft-only by design:** this kit intentionally does not connect to SMS, email, Google, or Yelp to send or post anything.

---

*Built and verified in Hephaestus Lab (`@hephaestusbox`). MIT Licensed.*
