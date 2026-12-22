---
name: followup
description: >
  Shows who is due a follow-up message (people who accepted the connection a few
  days ago and haven't replied), drafts the follow-ups in the user's voice, and
  helps send them (clipboard + open profile, or drafts only). Respects the wait
  window set at onboarding (3 days by default, longer for senior people).
  Triggers on: /followup, follow ups, who should I follow up with, due
  follow-ups, nudge.
allowed-tools: Read, Write, Glob, Bash(python3 tools/outreach_state.py:*), Bash(python tools/outreach_state.py:*), Skill, AskUserQuestion
---

# Follow-ups

Same rule as `/outreach`: **the user sends everything.**

## Commands

| Command | What it does |
|---|---|
| `/followup` | Who's due now, who's due later, stale invites; then draft the due ones |
| `/followup sooner` | Same, with a shorter wait for this check only (ask how many days) |
| `/followup sent <name>` | Mark the follow-up as sent |
| `/followup timing` | Change the wait window (updates `profile/outreach.json`) |

## Steps

1. **Update acceptances first.** Ask: "Anyone new accept your requests since last
   time?" For each one, record the real date it was accepted:
   `python3 tools/outreach_state.py contact accepted <id> --date <YYYY-MM-DD>`.
   If a logged-in browser is available and the user agrees, you may *read* the
   My Network → Connections page (sorted by recently added) to get the
   "Connected on" dates. View only, same rules as
   `.claude/skills/prospect/linkedin-browser.md`.
2. **Check what's due:**
   ```bash
   python3 tools/outreach_state.py due
   ```
   (`--wait <days>` for `sooner`.) Show three short lists:
   - **Due now**: name, company, accepted date.
   - **Due later**: name and the date it becomes due.
   - **Stale invites**: requested 3+ weeks ago and not accepted. Suggest
     withdrawing the invite or trying a second person at that company.
3. **Never draft or copy a follow-up for anyone in "due later".** The wait exists so
   the user doesn't look pushy. If the user wants one sooner anyway, they can say
   so for that person; confirm once, then go ahead.
4. For each due-now person, one at a time:
   - Draft from `followup_template` (rules below), humanize it if `humanize`
     is true, save it with `contact draft <id> --kind followup --file data/tmp/draft.txt`.
   - Deliver per `send_mode`: `assist` → `copy` + `open <profile URL>` ("Copied.
     Profile open: Message → paste → Send"); `draft_only` → show it; `batch` →
     append to the batch file.
   - When sent: `contact followed_up <id>`.
5. For a second nudge (`kind: nudge`, only if `second_nudge_days` is set): one or
   two lines, no pressure, then `contact nudged <id>`. After that, stop. Don't
   send a third message.

## How to write the follow-up

Default shape:

```
Hi <First name>,
Thanks for connecting. I'd like to learn more about how <function> works at <Company>.
I've spent <N> years <one-line background>. I'm looking for a <full-time / contract> role. Would there be a fit at <Company>?
```

Rules:
- **Don't ask probing questions about their internals** ("how do you handle X
  today?"). A stranger has no reason to answer, and it reads as fishing.
- One clear ask; it's fine to be open that you're looking (unless the search is
  confidential).
- Don't repeat the connection note word for word. Keep it under ~400 characters.
- Approved facts only; nothing from `never_mention`.
- The nudge: "Hi <Name>, just bumping this in case it got buried. Happy to send
  a short summary of what I've done if useful." Or the user's own version.

## Timing settings (`profile/outreach.json`)

| Key | Default | Meaning |
|---|---|---|
| `followup_wait_days` | 3 | Days after acceptance before the follow-up is due |
| `senior_extra_days` | 2 | Extra days for founders, C-level, VPs |
| `second_nudge_days` | 0 | Days after the follow-up for one last nudge (0 = never) |
| `stale_invite_days` | 21 | When an unaccepted invite counts as stale |

For `/followup timing`, ask with `AskUserQuestion` (2 days / 3 days / 5 days /
Other), update the file, and run `check` to confirm.
