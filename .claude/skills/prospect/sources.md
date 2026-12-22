# Where to look (for prospect-scout)

Starting points, not a checklist. Use `WebSearch` with the patterns below and open
only the pages you need. Prefer pages with a date and a named company. Paywalled
databases (Crunchbase, PitchBook) aren't needed: public news pages and the
companies' own announcements carry the same facts.

## Query patterns

Combine a **sector term** (from the brief's `sectors[].search_terms`), a **signal
term** and the **region**. Add the month and year to bias towards fresh news
("March 2027").

- Funding: raises, "Series A", "Series B", "seed round", "pre-seed", funding, backed by
- Debt: "debt facility", "credit facility", "venture debt", "warehouse facility", "forward flow"
- Hiring: the brief's function, "head of <function>", "first <function> hire", with
  ATS site filters: `site:boards.greenhouse.io`, `site:jobs.lever.co`,
  `site:jobs.ashbyhq.com`, `site:apply.workable.com`, `site:wellfound.com`,
  `site:workatastartup.com`
- Expansion: launches, "expands to", "enters", "opens office", "new product"

Also search for **sector trade press**: "<sector> news funding" usually finds the
one or two outlets that cover that niche well. Use them.

## General sources by region

| Region | Startup and deal news |
|---|---|
| US & Canada | TechCrunch, Axios Pro Rata, Business Wire, PR Newswire, BetaKit (Canada), GeekWire |
| UK & Ireland | Sifted, UKTN, Tech.eu, Silicon Republic (Ireland), Business Cloud |
| Continental Europe | Sifted, EU-Startups, Tech.eu, Trending Topics, Deutsche Startups, Maddyness |
| MENA | Wamda, MAGNiTT, Zawya, Arabian Business, Gulf Business |
| South Asia | Inc42, Entrackr, YourStory, TechCrunch India, Profit (Pakistan) |
| SEA & ANZ | DealStreetAsia, e27, Tech in Asia, KrASIA, SmartCompany, Startup Daily |
| East Asia | Bridge (Japan), The Bridge, KoreaTechDesk, TechNode, DigiTimes Asia |
| Latin America | LatamList, Contxto, LAVCA, Bloomberg Línea, Startupi (Brazil) |
| Sub-Saharan Africa | TechCabal, Techpoint Africa, Disrupt Africa, Africa: The Big Deal |

Across regions: YC company directory (filter by industry and recent batch),
VC firms' portfolio and news pages for the sector, accelerator demo-day lists.

## What counts

- **In:** companies whose main business is in one of the brief's sectors, with a
  signal on or after `backfill_to`.
- **Out:** anything in the brief's `exclude` list (set `"excluded": true` if you
  return one by mistake), public companies and large corporates unless the
  brief's `stages` include growth/established, companies in `skip_companies`.
- **Prefer:** companies matching a `boosts` item. One extra search per brief for
  them is well spent.
