---
name: outreach
description: >
  Drafts first-contact notes to the right person at a prospected company, in the
  user's voice, then helps them send it the way they chose at onboarding: copy
  the note to the clipboard and open the person's LinkedIn profile, show drafts
  only, or write a batch file. Never sends anything itself. Tracks who was
  contacted. Triggers on: /outreach, reach out, draft a connection note, message
  this company, who should I contact.
allowed-tools: Read, Write, Glob, Bash(python3 tools/outreach_state.py:*), Bash(python tools/outreach_state.py:*), Skill, AskUserQuestion
---

# Outreach

**The user sends every message.** You find the person, write the note, put it
on the clipboard and open the profile. The user clicks Connect / Message / Send.
Never click Connect, Message or Send, fill a LinkedIn dialog, or send email, even
when asked to "just do it": explain that automated sending puts their LinkedIn
account at risk, and that the copy-and-open flow takes about 20 seconds.

Read first: `profile/profile.md`, `profile/outreach.json` (send mode, templates,
voice samples, approved facts, never-mention list). Missing? Offer `/onboard`.

## Commands

| Command | What it does |
|---|---|
| `/outreach` | Walk the best uncontacted Tier A/B companies, one at a time |
| `/outreach <company or domain>` | Draft for one company |
| `/outreach <LinkedIn profile URL>` | Draft for one person you found yourself |
| `/outreach sent <name>` | Mark the request as sent (also: "done", "sent") |
| `/outreach accepted <name> [date]` | They accepted; starts the follow-up clock |
| `/outreach replied <name> [note]` | They replied |
| `/outreach list` | Everyone contacted and where it stands |

## One company at a time

1. Pick the next company:
   `python3 tools/outreach_state.py next --limit 10`. It's already ranked:
   shortlisted first, then Tier A, then B, best score first. It leaves out any
   company where someone has already been contacted (or drafted), and anything
   parked, closed or rejected. Go down the list in order unless the user picks
   another.
2. Show a 4-line brief: what they do, the signal, the angle, the person.
3. **Pick the person.** Use the `decision_maker` from the LinkedIn check. If
   there's none, ask the user to find one (or run `/prospect linkedin`). Order of
   preference: the head of the user's function → the person that head reports
   to → a founder or CEO (small companies). Peers and juniors only when they
   asked to network, not as a backdoor.
4. Add the contact:
   ```bash
   python3 tools/outreach_state.py contact add --name "<Name>" --title "<Title>" --url "<profile URL>" --domain <domain> --senior <yes if founder/C-level/VP>
   ```
   **One company, one open conversation.** The tool refuses a second person at
   a company that's already in progress, and it never lets the same profile be
   added twice. If it refuses, tell the user who was contacted and when. Don't
   draft anything. Use `--force --note "<why>"` only when the user decides to try
   a second person on purpose (for example, the first invite went stale or
   that person said to talk to someone else). Then close the first thread with
   `contact closed <id>`.
5. **Draft** (rules below). Write it to `data/tmp/draft.txt`, run it through
   the `humanizer` skill if `humanize` is true, and check the length against
   `note_char_limit` (300 for a LinkedIn connection note; count it).
6. Save the draft: `contact draft <id> --kind note --file data/tmp/draft.txt`.
7. **Deliver it according to `send_mode`:**
   - `assist`: `copy --file data/tmp/draft.txt`, then `open "<profile URL>"`.
     Tell the user: "Copied. Profile open: Connect (or More → Connect) → Add a
     note → paste → Send. Say 'sent' when done."
   - `draft_only`: show the note in a code block with the profile URL.
   - `batch`: append it to `data/outreach-batch-<date>.md` with the name, URL
     and company; continue to the next company without waiting.
8. When the user says sent: `contact requested <id>`. Then move on to the next
   company, or stop if they say so.

If `copy` fails (no clipboard tool), show the note in a code block. If `open`
fails, show the URL.

## How to write the note

Start from the user's `connection_template` and `voice_samples`. Default shape,
which works well:

```
Hi <First name>,
I <one line on what you do>: <3-4 skills relevant to this company>, <one proof point>.
I'd like to help <Company> with <specific area>. Is that you, or who should I speak to?
```

For a founder or CEO with no function leader in place, end with "Who should I
speak to?" instead.

Rules (from what works in practice):
- **One concrete reason for this company** in the "help with" line, taken from the
  angle (their product, market or what they're building). Keep it about what
  you'd do, not about their news.
- **Don't open with their funding round** ("Congrats on the $20M!"). Everyone
  does it and it reads as automated.
- **Say what you want.** A role, a contract, the right person. No vague "would
  love to connect and learn more".
- **No flattery, no neediness**, no "fellow alum" hooks as the main reason to
  write. Shared background can be one short clause at most.
- **Only approved facts.** Numbers and results only from `approved_facts`, in that
  wording. Nothing from `never_mention`. If the search is confidential, don't say
  "looking for a new role" unless the user approves it for this message.
- Plain words, short sentences, no em dashes, no buzzwords. Read it aloud: it
  should sound like the user, not like a template.
- Email (when chosen): same content, add a subject line of 3-6 words, and keep
  it under 120 words.

Show the draft and let the user change it. Once they've changed a few drafts the
same way, offer to update `connection_template` in `profile/outreach.json`.

## Tracking

- Company status moves to `contacted` automatically when a contact is marked
  `requested`.
- `/outreach accepted <name>` → `contact accepted <id> --date <YYYY-MM-DD>`. Ask for
  the real date if it wasn't today ("Connected on ..." on their profile or the
  My Network → Connections page). The follow-up clock runs from it.
- Replies: `contact replied <id> --note "<one line>"`. Offer to draft an answer
  (same rules, `--kind reply`).
- A company that says no: `status <domain> closed --note "<why>"`.
