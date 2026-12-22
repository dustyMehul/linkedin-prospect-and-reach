# linkedin-prospect-and-reach

Find companies likely to need you, then reach the right person on LinkedIn, with Claude Code.

Most good roles never get posted, or get filled before they are. This repo turns
Claude Code into an assistant for the other route: find companies that are likely
to need someone like you, get to the right person, and follow up without being
pushy.

It does four things:

1. **Learns what you want.** A short Q&A covers your background, the kind of
   companies you're after, where you can work, and how you like to message people.
2. **Finds companies.** It searches news and job boards for companies in your
   sectors and regions that just raised money, are hiring for your kind of role,
   or are expanding. It checks each one on its own, scores it for fit, and
   remembers what it has seen, so every run brings new names. Companies are
   ranked into tiers (A, B, C) so you start with the best fits.
3. **Drafts your outreach.** For each company it picks the person to contact,
   writes a short note in your voice, copies it to your clipboard and opens their
   LinkedIn profile. You click Send. It keeps one conversation per company, so
   you never message the same company or person twice by accident.
4. **Reminds you to follow up.** It tracks who accepted and when, waits a few days
   (3 by default, longer for senior people), then drafts the follow-up.

It never sends anything on your behalf.

## Get started

You need [Claude Code](https://claude.com/claude-code) and Python 3.10+.

```bash
git clone https://github.com/dustyMehul/linkedin-prospect-and-reach.git
cd linkedin-prospect-and-reach
claude
```

Then type `/onboard` and answer the questions. After that:

| Command | Use it to |
|---|---|
| `/prospect lite` | do a small first search (start here) |
| `/prospect` | do a full search run |
| `/outreach` | go through the best companies and draft notes |
| `/followup` | see who's due a follow-up |
| `/onboard companies` | change your targets later (also `background`, `location`, `messaging`) |

## What it asks you

- **Background:** your resume (pasted or a file), the role you want next, and
  which results you're happy to mention.
- **Companies:** sectors, stage, size, which signals matter (funding, hiring,
  expansion), anything that makes a company a great fit, anything to skip.
- **Location:** where you live, remote / hybrid / onsite, where you can legally
  work, which regions to target and whether any of them should count for more.
- **Messaging:** how much help you want sending (clipboard + open the profile,
  drafts only, or a batch file), your tone, and how long to wait before
  following up.

## Good to know

- **Your data stays on your machine.** Your profile and everything it finds live
  in `profile/` and `data/`, which git ignores.
- **LinkedIn is used view-only, and only if you agree.** If you're logged in
  through a browser Claude can use, it can look up the right people. It keeps the
  numbers low and stops at any warning. Without a browser, everything except
  that lookup still works.
- **Searching costs usage.** A full run starts 8 research agents; `lite` starts 4.
- **Examples:** `examples/` has two made-up profiles if you want to see the format.

## What's inside

```
.claude/skills/   onboard, prospect, outreach, followup, humanizer
.claude/agents/   prospect-scout (finds), prospect-verifier (checks)
tools/            outreach_state.py: memory, scoring, follow-up dates, clipboard
examples/         sample profile files
tests/            python3 -m unittest discover -s tests
```

## Credits

- **[Humanizer](https://github.com/blader/humanizer)** by blader (MIT): bundled in
  `.claude/skills/humanizer/`. It rewrites drafts so they don't read as
  AI-written. All credit for it goes to its author; see that repo for the latest
  version.
