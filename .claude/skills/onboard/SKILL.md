---
name: onboard
description: >
  First-run setup. Interviews the user about their background, the companies they
  want, where they can work, and how they want to handle messages and follow-ups,
  then writes profile/profile.md, profile/targets.json and profile/outreach.json.
  Triggers on: /onboard, set up my profile, onboarding, change my targets,
  update my preferences.
allowed-tools: Read, Write, Glob, Bash(python3 tools/outreach_state.py:*), Bash(python tools/outreach_state.py:*), AskUserQuestion
---

# Onboarding

Goal: understand the person well enough that every later step (which companies to
look for, who to message, what to say) fits them. Be friendly and quick: one
section at a time, multiple choice wherever possible, free text only where it adds
something. Expect it to take around 10 minutes.

## Before you start

1. If `profile/targets.json` exists, ask whether to **update one section** or
   **start over**. Updating: run only that section, then rewrite the files. Never
   delete the old files without a yes.
2. Tell the user in two lines what will happen: "I'll ask about your background,
   the companies you want, where you can work, and how you like to message
   people. Everything stays in `profile/` on this machine and is never committed."
3. Accept `/onboard <section>` to jump straight to one section: `background`,
   `companies`, `location`, `messaging`.

Use `AskUserQuestion` for every choice (up to 4 questions per call, 2-4 options
each, "Other" is always added for free text). Ask open questions as plain chat.
Don't ask for anything you can already read from the resume.

## Section 1: Background

1. Ask for the resume: "Paste your resume or LinkedIn 'About + Experience' text, or
   give me a file path (PDF, DOCX, Markdown or text)." Read the file if a path is
   given. A LinkedIn URL alone can't be read (LinkedIn blocks logged-out fetches),
   so ask them to paste the text instead.
2. Extract: current role, years of experience, roles and employers, top skills,
   domains, education, 2-4 proof points (results with numbers), languages.
   Show a 5-8 line summary and ask "Anything wrong or missing?"
3. Then ask, with `AskUserQuestion`:
   - **Function** you want to do next (offer 3 guesses from the resume).
   - **Seniority** (multi-select): IC, senior IC, lead, manager, head of / director.
   - **Employment** (multi-select): full-time, contract, part-time, advisory.
   - **What you want more of** (multi-select): building from scratch, scale-up
     problems, leadership, deep technical work, customer-facing work.
4. Ask in chat, one at a time, and keep the answers short:
   - "Which results can I mention in messages, and in what wording?" (the
     approved facts; anything not listed never goes in a message)
   - "Anything I must never mention?" (employer clients, internal project names,
     salary, the reason for leaving, a confidential job search)
   - "Is your search public, or does your current employer not know?" If it's
     confidential, note it: messages then never say "looking for a new role"
     unless the user approves it per message.

## Section 2: Companies

Start from the background: suggest 3-4 sectors where this person's experience
is worth the most, each with one line on why. Then ask:

- **Sectors** (multi-select, from your suggestions + Other). For each chosen
  sector write a short description and 3-5 search terms. Show them and let the
  user edit.
- **Stage** (multi-select): pre-seed/seed, Series A, Series B, Series C+, growth /
  established, any.
- **Size** (multi-select): 1-10, 11-50, 51-200, 201-500, 500+.
- **Signals to search for** (multi-select). These become the "lenses":
  - `funding`: just raised an equity round (new money, new hiring)
  - `hiring`: hiring for your function, or for its first leader
  - `expansion`: new product line, new market or new office
  - `debt`: raised a debt or credit facility (mostly lenders and asset-heavy
    businesses; offer it when the sectors are financial)
- **Boosts**: "Is there anything that would make a company a much better fit for
  you?" Give 2-3 suggestions from their background (a niche they know deeply,
  "would be the first hire in my function", a product type they've built).
  Each boost gets points: 5 (nice) or 10 (strong).
- **Exclusions**: sectors, business models or company types to skip.
- **Already talking to**: companies they've applied to or are in touch with. Write
  these to `profile/skip_companies.txt`, one per line.

## Section 3: Location and work rights

1. Ask for their city and country (chat).
2. **Work mode** (multi-select): remote, hybrid in my city, onsite in my city.
   If remote, ask: "Do you need companies that hire across borders (contract or
   employer-of-record), or only ones with entities in your country?"
3. **Work authorization**: which countries or blocs they can work in without
   sponsorship. Explain why it matters: if they're remote-only without a visa
   for, say, the US, they need companies that hire internationally, and the
   verifier will check for that.
4. **Regions** (multi-select): show the list from `tools/outreach_state.py`:
   US & Canada, UK & Ireland, Continental Europe, Middle East & North Africa,
   South Asia, Southeast Asia & ANZ, East Asia, Latin America, Sub-Saharan Africa.
   Help them choose:
   - Remote seekers: suggest regions with time-zone overlap and a habit of
     remote hiring, plus their home region.
   - Hybrid or onsite seekers: their home region first, maybe a neighbour.
5. **Weighting**: "Should any region get more attention?" Options: all equal
   (Recommended when unsure); one main region (weight 2-3 for that one); custom
   (ask for weights 1-3). A weight-2 region gets searched about twice as often
   and returns twice as many companies per search.

## Section 4: Messaging and follow-ups

Explain first, in 3 lines: "I never send anything myself. I find the right person,
draft the note in your voice, and you send it. You choose how much I help."

- **How do you want to send messages?** (`send_mode`)
  - **Assist (Recommended)**: for each person I copy the note to your clipboard
    and open their LinkedIn profile in your browser. You click Connect, Add a
    note, paste, Send. About 20 seconds per person.
  - **Drafts only**: I show the drafts, you copy and send them yourself.
  - **Batch file**: I write all drafts to one file to go through later.
- **Channels** (multi-select): LinkedIn connection note (300-character limit),
  LinkedIn message or InMail, email.
- **Your voice**: "Paste 1-2 messages you've sent before that you liked." If they
  have none, offer the default templates (see `/outreach`) and ask which tone
  they want: plain and direct (Recommended), warm and conversational, or formal.
- **What are you asking for?** full-time role, contract work, an intro to the
  right person, or advice. This goes at the end of each note.
- **Follow-up timing** (`followup_wait_days`): explain "After someone accepts,
  I wait before suggesting a follow-up, so you don't look pushy. Most people
  reply within 3 days if they're going to."
  Options: 3 days (Recommended), 2 days (sooner), 5 days (more patient), Other.
- **Seniors** (`senior_extra_days`): "Give founders and C-level people extra time?"
  +2 days (Recommended), no extra, +4 days.
- **Second follow-up** (`second_nudge_days`): none (Recommended), one more after
  7 days, one more after 14 days.

## Write the files

1. `profile/profile.md`: the human-readable profile: summary, roles, skills,
   proof points, approved facts (exact wording), never-mention list, search
   visibility, what they want more of. The outreach skills read this file.
2. `profile/targets.json`: same shape as `examples/targets.remote-data-engineer.json`:
   `function`, `seniority`, `employment`, `candidate_summary` (3 lines, plain, used
   by verifiers to write the angle), `home`, `work_modes`, `work_authorization`,
   `sectors`, `exclude`, `stages`, `size_bands`, `regions` with weights, `lenses`,
   `boosts`, `home_presence_bonus` (10, or 0 if they don't care about local
   teams), `shared_background` (schools and past employers, for finding warm
   paths on LinkedIn).
3. `profile/outreach.json`: same shape as `examples/outreach.example.json`. Put
   their sample messages into `voice_samples`, and write templates that match their
   voice.
4. `profile/skip_companies.txt` if they named any.

Then run:

```bash
python3 tools/outreach_state.py check
```

Fix anything it reports. Show the user a short summary of what you saved (one
line per section, plus the search map from `check`) and offer next steps:

- `/prospect lite` for a small first run (Recommended for the first time)
- `/prospect` for a full run

## Rules

- Ask; don't assume. Never fill in sectors, regions or facts the user didn't
  confirm.
- Keep the user's data in `profile/` only. Don't put it in `CLAUDE.md`, memory
  files, commits or any web request.
- If they skip a question, use the default and say which default you used.
