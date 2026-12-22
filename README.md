<div align="center">

# LinkedIn Prospect & Reach

### Skip the job board. Reach the people who hire.

An open-source job-search assistant for [Claude Code](https://claude.com/claude-code).<br/>
It finds companies that are about to need someone like you, and helps you get in touch before a job is ever posted.

[![Claude Code](https://img.shields.io/badge/built_for-Claude_Code-D97757?style=flat-square)](https://claude.com/claude-code)
[![Python](https://img.shields.io/badge/python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-2EA44F?style=flat-square)](LICENSE)

[Quick start](#-quick-start) · [How it works](#-how-it-works) · [What you get](#-what-you-get) · [FAQ](#-faq)

</div>

<br/>

## 💡 Why

|  | Applying to job posts | Reaching out directly |
|:--|:--|:--|
| **When you show up** | After the role is public, with hundreds of other applicants | Before it's posted, often the only one |
| **Who reads it** | An applicant tracking system | The person who decides |
| **What it takes** | Many applications | A few well-aimed notes a day |

Reaching out directly works, but it's slow by hand: finding the companies,
checking them, working out who to write to, writing a decent note, and
remembering when to follow up. This repo does the slow parts. You make the calls
and click Send.

## ⚡ Quick start

```bash
git clone https://github.com/dustyMehul/linkedin-prospect-and-reach.git
cd linkedin-prospect-and-reach
claude
```

Type **`/onboard`**, answer a few questions (about 10 minutes), then run **`/prospect lite`**.

> **Needs:** Claude Code and Python 3.10+. A browser that Claude can use, logged in to LinkedIn, is optional but helps it find the right people.

## 🔁 How it works

```mermaid
flowchart LR
    A("<b>/onboard</b><br/>learns about you") --> B("<b>/prospect</b><br/>finds & ranks companies")
    B --> C("<b>/outreach</b><br/>drafts your note")
    C --> D("<b>/followup</b><br/>nudges on time")
    D -.->|each run finds new companies| B
    classDef step fill:#FDF1EC,stroke:#D97757,stroke-width:2px,color:#1F1F1F
    class A,B,C,D step
```

| | Step | You | It |
|:--:|:--|:--|:--|
| 1 | **Onboard** | Share your resume and answer questions | Learns your strengths, target sectors, regions, work rights and writing voice |
| 2 | **Prospect** | Run `/prospect` | Scans funding news and job boards in your regions, checks each company itself, scores it and ranks it into tiers **A / B / C** |
| 3 | **Reach out** | Click **Connect → Add a note → Paste → Send** | Picks the decision-maker, writes the note, copies it to your clipboard and opens their profile |
| 4 | **Follow up** | Run `/followup` | Tracks who accepted, waits 3 days (more for founders), then drafts a short follow-up |

## 🎯 What you get

<table>
<tr>
<td width="50%" valign="top">

**A ranked company, checked**

```text
Gridly (gridly.io)          Tier A · 88
What     Grid-forecasting software, UK
Signal   $14M Series A, 6 weeks ago
Team     Hiring 2 data engineers
Remote   Team in 5 countries
Person   Ana Silva, CTO
Angle    They're rebuilding the data
         platform behind their forecasts
```

</td>
<td width="50%" valign="top">

**A note in your voice**

```text
Hi Ana,
I'm a data engineer: streaming
pipelines, dbt and warehouse
migrations, most recently cutting a
nightly batch from 6 hours to 40 min.
I'd like to help Gridly with the data
platform behind your forecasts. Is
that you, or who should I speak to?
```

</td>
</tr>
</table>

<sub>Made-up examples. Your results depend on your profile.</sub>

## 🧰 Commands

| Command | Use it to |
|:--|:--|
| `/onboard` | set up your profile, or redo one part (`/onboard location`) |
| `/prospect lite` | run a small search, a good first run |
| `/prospect` | run a full search |
| `/outreach` | work through your best companies, one at a time |
| `/followup` | see who's due a follow-up today |

## 🛡️ Built to be safe

- **You send everything.** It never clicks Connect, Message or Send.
- **One conversation per company.** It won't message the same company or person twice.
- **LinkedIn is view-only**, only with your permission, at low volume, and it stops at any warning.
- **Your data stays local.** Your profile and results live in `profile/` and `data/`, which git ignores.
- **Facts you approve.** Notes only use the results and numbers you cleared during onboarding.

## ❓ FAQ

<details>
<summary><b>Does it only work for tech jobs?</b></summary>
<br/>
No. You pick the sectors during onboarding: fintech, climate, health, retail, anything. The search terms, regions and scoring all come from your answers.
</details>

<details>
<summary><b>I need remote work and don't have a visa. Does that matter?</b></summary>
<br/>
Yes, and it's handled. You say where you can legally work, and it checks whether each company actually hires remotely in your country, scoring down the ones that don't.
</details>

<details>
<summary><b>Can I focus on certain regions?</b></summary>
<br/>
Yes. Pick any of nine regions and give some of them more weight. A region with double weight is searched twice as often and returns twice as many companies.
</details>

<details>
<summary><b>Will this get my LinkedIn account restricted?</b></summary>
<br/>
It's built to avoid that. It never sends anything, it only views pages when you allow it, it keeps to a few dozen views per run, and it stops at any CAPTCHA or warning.
</details>

<details>
<summary><b>How are companies ranked?</b></summary>
<br/>
Each company gets a score from 0 to 100. It counts sector fit, how fresh its funding or hiring news is, whether it needs your function, whether it works your way (remote or local), size, and any boosts you set. Red flags lower the score. <b>Tier A</b> is 70 or more, <b>Tier B</b> is 55 or more, and everything else is <b>Tier C</b>.
</details>

<details>
<summary><b>What does it cost?</b></summary>
<br/>
Nothing beyond your Claude usage. A full search starts 8 research agents and <code>lite</code> starts 4, so begin with <code>lite</code>.
</details>

<details>
<summary><b>What's in the repo?</b></summary>
<br/>

```text
.claude/skills/   onboard · prospect · outreach · followup · humanizer
.claude/agents/   prospect-scout (finds) · prospect-verifier (checks)
tools/            outreach_state.py: memory, scoring, follow-up dates
examples/         two made-up profiles showing the format
tests/            python3 -m unittest discover -s tests
```

</details>

## 🙏 Credits

[Humanizer](https://github.com/blader/humanizer) by blader (MIT) is bundled in
`.claude/skills/humanizer/` and keeps every draft sounding like you. All credit
for it goes to its author.

<div align="center">
<sub>MIT licensed · Built for Claude Code</sub>
</div>
