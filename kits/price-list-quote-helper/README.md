# Plain Price List → Quote Draft Helper ($0, Draft-Only)

Turn messy customer texts, emails, and web-form requests into clean, itemized quote drafts strictly from your own plain-English price list — without inventing prices, accidentally accepting discounts, or quoting work you don't do.

Built for local service shops (handyman, lawn care, cleaning, pressure washing, plumbing, auto detailing, catering, and solo trades) who want fast, consistent estimates without paying for heavy quoting software.

---

## Use this in 5 minutes

**Zero code. $0. Works in Grok Bot or any everyday AI chat.**

### Option A: Grok Bot Routine (automatic daily quote drafts)
1. Open [`GROK_BOT_ROUTINE.md`](GROK_BOT_ROUTINE.md).
2. Fill in your **Business Card** (name, service area, minimum visit fee, quote validity) and paste your **Plain Price List** (6–15 services + what you don't do).
3. Paste it into a new Grok Bot routine (for example, weekdays at 11:30 AM and 4:30 PM) with your email inbox connected.
4. Review the drafts Grok Bot prepares, tweak any number you want, and send only what you approve.
5. *(Optional)* Save [`GROK_BOT_SKILL.md`](GROK_BOT_SKILL.md) as a reusable Grok Bot skill so your shop's price list and rules stay loaded whenever you paste a quick text message.

### Option B: Everyday AI Chat (no Grok Bot needed)
1. Copy [`COPY_PASTE_PROMPT.md`](COPY_PASTE_PROMPT.md) into your phone's Notes app.
2. Fill in your Business Card and Plain Price List once.
3. Whenever a customer texts or emails "How much for X and Y?", paste their message at the bottom and drop it into Grok, ChatGPT, or Claude.
4. Copy the draft, check the math, and hit send yourself.

---

## Human-Approval Boundary (Read This First)

> **DRAFT ONLY — NOTHING SENDS AUTOMATICALLY.**
>
> - This workflow **never** sends an email or text to a customer.
> - It **never** invents a price for work not on your list.
> - It **never** accepts a customer's discount or cash offer on your behalf.
> - It **never** books an appointment or locks in a binding price.
> - **You** review every draft, adjust any line item or travel fee, and send only in the ways you approve.

---

## What It Catches Automatically

Every customer request gets a clear status badge before you even read the draft:

| Badge | What it means | What gets drafted |
|---|---|---|
| `QUOTE_DRAFT_READY` | Every requested item matched your price list | Warm itemized estimate with validity date + on-site check disclaimer (auto-applies minimum visit fee if needed) |
| `QUOTE_WITH_QUESTIONS_AND_DECLINE` | Mixed request (priced items + missing size + out-of-scope work) | Quotes what's clear, asks 1 quick sizing question instead of guessing, politely declines out-of-scope work |
| `NEED_MORE_INFO` | Missing critical detail (e.g., 1-story vs. 2-story) | Friendly 1-question reply sharing transparent price-list options without guessing |
| `ONSITE_ESTIMATE_ONLY` | Specialty/risky job (e.g., stone fireplace TV mount, 14 ft ceiling) | Invites 1–2 photos or a quick on-site look instead of quoting a flat rate |
| `UNLISTED_NEEDS_OWNER` | Custom job not on your price list (e.g., cedar pergola) | Flags for owner; invents **$0** in made-up prices |
| `OUT_OF_AREA_REVIEW` | Outside your normal service radius | Flags distance so you can decide whether to decline or add a travel fee |
| `OWNER_PRICING_REVIEW` | Customer asked for a discount or lower cash price | Shows list total vs. customer offer; drafts standard-rate reply for you to edit or keep |
| `SKIP_NOT_A_QUOTE` | Spam, SEO pitch, or non-customer email | Skipped cleanly (0 drafts created) |

---

## Files in This Kit

- `GROK_BOT_ROUTINE.md` — Copy-paste Grok Bot routine prompt for automatic inbox quote-draft triage.
- `GROK_BOT_SKILL.md` — Optional reusable Grok Bot skill so your price list stays ready in any chat.
- `COPY_PASTE_PROMPT.md` — Standalone copy-paste prompt for Grok, ChatGPT, or Claude.
- `quote_helper.py` — Optional offline Python 3 verifier/calculator (zero external packages).
- `sample_price_list.json` & `sample_requests.json` — **Example / synthetic test data** (fictional business: Oakridge Handyman & Home Care).
- `verify_workflow.py` — Automated test suite (10 synthetic customer requests + 4 edge/adversarial tests + 3 determinism runs).
- `LICENSE` — MIT License.

---

## Optional: Run the Offline Verification Test ($0, Python 3 Standard Library)

```bash
python3 verify_workflow.py
```

*All sample names, phone numbers (`555-01xx`), email addresses (`@example.test`), and prices in this kit are clearly labeled **synthetic/example test data** for a fictional business (Oakridge Handyman & Home Care).*
