#!/usr/bin/env python3
"""State, memory and scoring for the LinkedIn outreach workflow.

Everything durable goes through this tool. The agents only read the web and
report back as JSON; this tool cleans it, dedupes it, scores it and saves it.

Files (all gitignored, all local):
  profile/targets.json   what the user is looking for (written by /onboard)
  profile/outreach.json  how the user wants to message and follow up
  data/companies.json    companies, contacts, search coverage
  data/runs/<run>.md     one digest per /prospect run

Commands:
  check        validate the profile files and print the search map
  plan         pick the shards to search this run and print the scout briefs
  criteria     print the brief verifiers need (sectors, exclusions, location)
  ingest       add one scout's candidates, dedupe, mark that shard searched
  queue        companies waiting for verification
  record       store verifier results, score and tier them
  li-queue     verified Tier A/B companies not yet checked on LinkedIn
  li-record    store LinkedIn findings
  digest       write data/runs/<run>.md and print it
  list         companies, best first
  status       set a company's status by hand
  adjust       correct a scoring input found later, then re-score
  contact      add / update a person you are reaching out to
  contacts     list people and where each conversation stands
  next         ranked companies ready for first contact (nobody contacted yet)
  due          follow-ups that are due now, due later, and stale invites
  copy         copy a text file to the clipboard
  open         open a URL in the default browser
  stats        counts and shard coverage

Writes are atomic, so an interrupted run never loses earlier state.
"""

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import webbrowser
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "companies.json"
TARGETS = ROOT / "profile" / "targets.json"
OUTREACH = ROOT / "profile" / "outreach.json"

FIRST_LOOKBACK_DAYS = 180   # first search of a shard: newest first, back to here
MAX_LOOKBACK_DAYS = 365     # backfill limit when the new window runs dry
OVERLAP_DAYS = 2            # re-cover the tail of the last window
MAX_SCOUT_RESULTS = 5       # per scout, scaled by the region's weight
MAX_SCOUT_RESULTS_CAP = 10
MAX_RUN_LOG = 200

# ----------------------------------------------------------- catalogues

REGIONS = {
    "us_ca": "United States and Canada",
    "uk_ie": "United Kingdom and Ireland",
    "europe": "Continental Europe (EU, EEA, Switzerland)",
    "mena": "Middle East and North Africa (UAE, Saudi Arabia, Qatar, Egypt, Turkey, ...)",
    "south_asia": "South Asia (India, Pakistan, Bangladesh, Sri Lanka)",
    "sea_anz": "Southeast Asia, Australia and New Zealand",
    "east_asia": "East Asia (Japan, South Korea, Taiwan, Hong Kong, China)",
    "latam": "Latin America (Mexico, Brazil, Colombia, Chile, Argentina, ...)",
    "africa": "Sub-Saharan Africa (Nigeria, Kenya, South Africa, Ghana, ...)",
}

LENSES = {
    "funding": "Announced an equity round (pre-seed to Series C) in the last months",
    "debt": "Announced a debt, credit, warehouse or venture-debt facility (a business scaling up)",
    "hiring": "Hiring for {function} roles, or looking for a first {function} leader",
    "expansion": "Launched a new product line, entered a new market, or opened a new office",
}

SECTOR_FIT = {"core": 30, "adjacent": 18, "weak": 8, "none": 0}
TEAM = {"hiring": 25, "none_found": 20, "junior_only": 18, "unknown": 12, "has_leader": 10}
REMOTE = {"remote_first": 15, "remote_some": 10, "unknown": 6, "remote_restricted": 2, "onsite_only": 0}
HOME_PRESENCE = {"office_in_city", "team_in_country", "none", "unknown"}
HEADCOUNT = ("1-10", "11-50", "51-200", "201-500", "500+", "unknown")
CONFIDENCE = {"high": 0, "medium": -3, "low": -10}
VERDICTS = {"qualified", "rejected"}
TIERS = ((70, "A"), (55, "B"), (0, "C"))
WORK_MODES = {"remote", "hybrid", "onsite"}

STATUSES = {
    "discovered", "verified", "rejected",                                   # set by the tool
    "shortlisted", "contacted", "replied", "call", "parked", "closed",       # set by the user
}
USER_STATUSES = STATUSES - {"discovered", "verified"}
COMPANY_PROGRESS = ["discovered", "verified", "shortlisted", "contacted", "replied", "call"]

CONTACT_STATES = ["drafted", "requested", "accepted", "followed_up", "nudged", "replied", "closed"]
PERSON_ROLES = {"decision_maker", "function_leader", "function_team", "founder", "shared_background", "other"}

OUTREACH_DEFAULTS = {
    "send_mode": "assist",            # assist | draft_only | batch
    "copy_to_clipboard": True,
    "open_profile": True,
    "followup_wait_days": 3,
    "senior_extra_days": 2,
    "second_nudge_days": 0,           # 0 = no second follow-up
    "stale_invite_days": 21,
    "note_char_limit": 300,
}


# --------------------------------------------------------------------- io

def today() -> date:
    return datetime.now(timezone.utc).date()


def norm(text) -> str:
    """Ignore case and separators (and Inc / Ltd style suffixes) when comparing names."""
    text = unicodedata.normalize("NFC", str(text or "").casefold())
    text = re.sub(r"\b(inc|ltd|llc|gmbh|plc|limited|corp|co|sa|bv|pte)\b\.?", " ", text)
    return "".join(ch for ch in text if ch.isalnum() or unicodedata.category(ch).startswith("M"))


def load(path: Path) -> dict:
    if not path.is_file():
        return {"version": 1, "companies": {}, "contacts": {}, "shards": {}, "runs": []}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        sys.exit(f"{path} is not valid JSON ({exc}); fix or restore it first")
    for key, empty in (("companies", {}), ("contacts", {}), ("shards", {}), ("runs", [])):
        doc.setdefault(key, empty)
    return doc


def save(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot read {path}: {exc}")


def as_list(data, key="results") -> list:
    if isinstance(data, dict):
        data = data.get(key, data.get("companies"))
    if not isinstance(data, list):
        raise SystemExit("input must be a JSON array (or an object with a 'results' array)")
    return data


def emit(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


# ------------------------------------------------------------- cleaning

def clean_text(value, limit=300) -> str:
    """Single line, no markup, bounded: these strings land in markdown digests."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"[<>`|]", "", text)
    return text[:limit]


def clean_url(value) -> str:
    url = str(value or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or any(c.isspace() for c in url):
        return ""
    return url[:500]


def clean_urls(values, limit=6) -> list:
    out = []
    for value in values or []:
        if isinstance(value, dict):
            value = value.get("url")
        url = clean_url(value)
        if url and url not in out:
            out.append(url)
    return out[:limit]


def domain_key(value) -> str:
    """Company identity: bare host, lowercase, no www."""
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    host = (urlsplit(text).hostname or "").strip(".")
    if host.startswith("www."):
        host = host[4:]
    if "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
        return ""
    return host


def parse_date(value):
    text = str(value or "").strip()
    for fmt, size in (("%Y-%m-%d", 10), ("%Y-%m", 7)):
        try:
            return datetime.strptime(text[:size], fmt).date()
        except ValueError:
            continue
    return None


def iso_date(value) -> str:
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else ""


def pick(value, allowed, default: str) -> str:
    value = str(value or "").strip().lower()
    return value if value in allowed else default


def slug(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


# ------------------------------------------------------------- profile

def load_targets(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"{path} not found: run /onboard first")
    t = read_json(path)
    problems = []
    regions = t.get("regions") or {}
    if not isinstance(regions, dict) or not regions:
        problems.append("regions: pick at least one region")
    for rid, cfg in (regions.items() if isinstance(regions, dict) else []):
        if rid not in REGIONS:
            problems.append(f"regions: unknown region {rid!r} (choose from {', '.join(REGIONS)})")
        weight = (cfg or {}).get("weight", 1) if isinstance(cfg, dict) else cfg
        if not isinstance(weight, (int, float)) or weight <= 0:
            problems.append(f"regions.{rid}: weight must be a positive number")
    lenses = t.get("lenses") or ["funding", "hiring"]
    for lens in lenses:
        if lens not in LENSES:
            problems.append(f"lenses: unknown lens {lens!r} (choose from {', '.join(LENSES)})")
    sectors = t.get("sectors") or []
    if not sectors:
        problems.append("sectors: add at least one target sector")
    for s in sectors:
        if not isinstance(s, dict) or not s.get("id") or not s.get("label"):
            problems.append("sectors: each needs an id and a label")
    modes = t.get("work_modes") or []
    if not modes or any(m not in WORK_MODES for m in modes):
        problems.append("work_modes: one or more of remote, hybrid, onsite")
    if not (t.get("home") or {}).get("country"):
        problems.append("home.country is required")
    if not t.get("function"):
        problems.append("function: the kind of work you do (e.g. 'data engineering')")
    for b in t.get("boosts") or []:
        if not isinstance(b, dict) or not b.get("id") or not isinstance(b.get("points", 0), (int, float)):
            problems.append("boosts: each needs an id, a label and numeric points")
    bands = t.get("size_bands") or []
    if any(b not in HEADCOUNT for b in bands):
        problems.append(f"size_bands: choose from {', '.join(HEADCOUNT[:-1])}")
    if problems:
        raise SystemExit(f"{path} has problems:\n- " + "\n- ".join(problems))
    t["lenses"] = lenses
    return t


def region_weight(cfg) -> float:
    return cfg.get("weight", 1) if isinstance(cfg, dict) else cfg


def build_shards(t: dict) -> list:
    """region x lens. Within each lens, heavier regions come first."""
    regions = sorted(t["regions"].items(), key=lambda kv: -region_weight(kv[1]))
    shards = []
    for lens in t["lenses"]:
        for rid, cfg in regions:
            shards.append({"id": f"{rid}:{lens}", "region": rid, "lens": lens, "weight": region_weight(cfg)})
    return shards


def lens_text(t: dict, lens: str) -> str:
    sectors = ", ".join(s["label"] for s in t["sectors"])
    return LENSES[lens].format(function=t["function"]) + f". Sectors: {sectors}."


def load_outreach(path: Path) -> dict:
    cfg = dict(OUTREACH_DEFAULTS)
    if path.is_file():
        cfg.update({k: v for k, v in read_json(path).items() if v is not None})
    return cfg


# ------------------------------------------------------------- scoring

def work_mode_points(c: dict, t: dict) -> tuple:
    modes = set(t.get("work_modes") or ["remote"])
    remote = c.get("remote_signal")
    presence = c.get("home_presence")
    points, why = 0, "no fit with your work mode"
    if "remote" in modes:
        points, why = REMOTE.get(remote, 0), f"remote {remote}"
    if modes & {"hybrid", "onsite"} and presence == "office_in_city" and points < 15:
        points, why = 15, "office in your city"
    return points, why


def score(c: dict, t: dict) -> tuple:
    parts = []
    total = SECTOR_FIT.get(c.get("sector_fit"), 0)
    parts.append(f"sector {c.get('sector_fit')} +{total}")

    signal = parse_date((c.get("signal") or {}).get("date"))
    age = (today() - signal).days if signal else None
    fresh = 0 if age is None else 25 if age <= 90 else 20 if age <= 180 else 12 if age <= 365 else 0
    total += fresh
    parts.append(f"signal {'%dd ago' % age if age is not None else 'unknown'} +{fresh}")

    team = TEAM.get(c.get("function_team"), 0)
    total += team
    parts.append(f"{t.get('function', 'function')} team {c.get('function_team')} +{team}")

    mode, why = work_mode_points(c, t)
    total += mode
    parts.append(f"{why} +{mode}")

    bands = t.get("size_bands") or []
    band = c.get("headcount_band")
    size = 5 if band == "unknown" or not bands else 10 if band in bands else 2
    total += size
    parts.append(f"size {band} +{size}")

    home_bonus = t.get("home_presence_bonus", 10)
    if home_bonus and c.get("home_presence") in ("office_in_city", "team_in_country"):
        total += home_bonus
        parts.append(f"people already in {t['home']['country']} +{home_bonus}")

    boost_points = {b["id"]: b.get("points", 10) for b in t.get("boosts") or []}
    for bid in c.get("boosts") or []:
        if bid in boost_points:
            total += boost_points[bid]
            parts.append(f"boost {bid} +{boost_points[bid]}")

    flags = len(c.get("red_flags") or [])
    if flags:
        penalty = min(30, 10 * flags)
        total -= penalty
        parts.append(f"red flags x{flags} -{penalty}")
    conf = CONFIDENCE.get(c.get("confidence"), -10)
    if conf:
        total += conf
        parts.append(f"confidence {c.get('confidence')} {conf}")

    total = max(0, min(100, round(total)))
    tier = next(tier for floor, tier in TIERS if total >= floor)
    return total, tier, parts


def rescore(c: dict, t: dict) -> None:
    if c.get("status") not in ("discovered", "rejected") and c.get("verified_on"):
        c["score"], c["tier"], c["score_parts"] = score(c, t)


def advance(c: dict, status: str) -> None:
    """Move a company forward automatically, never backwards."""
    cur = c.get("status")
    if cur in COMPANY_PROGRESS and status in COMPANY_PROGRESS and COMPANY_PROGRESS.index(status) > COMPANY_PROGRESS.index(cur):
        c["status"] = status
        c.setdefault("history", []).append({"date": today().isoformat(), "status": status, "note": "auto"})


# ------------------------------------------------------------- skip list

def skip_names(path: Path) -> list:
    if not path.is_file():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def name_index(doc: dict) -> dict:
    return {norm(c.get("name")): key for key, c in doc["companies"].items() if norm(c.get("name"))}


# ------------------------------------------------------------- commands

def cmd_check(args) -> None:
    t = load_targets(args.targets)
    o = load_outreach(args.outreach)
    emit({
        "ok": True,
        "function": t["function"],
        "home": t["home"],
        "work_modes": t["work_modes"],
        "sectors": [s["label"] for s in t["sectors"]],
        "shards": [s["id"] + (f" (x{s['weight']})" if s["weight"] != 1 else "") for s in build_shards(t)],
        "outreach": {k: o[k] for k in ("send_mode", "copy_to_clipboard", "open_profile", "followup_wait_days", "senior_extra_days", "second_nudge_days")},
    })


def cmd_plan(args) -> None:
    t = load_targets(args.targets)
    doc = load(args.state)
    shards = build_shards(t)
    if args.region:
        shards = [s for s in shards if s["region"] == args.region]
    if args.lens:
        shards = [s for s in shards if s["lens"] == args.lens]
    if not shards:
        raise SystemExit("no shard matches that region/lens (see `check` for the map)")
    order = {s["id"]: i for i, s in enumerate(shards)}

    def priority(s):
        # Never-searched shards first, in map order; then the most overdue, where the
        # region's weight multiplies how overdue it counts.
        last = parse_date(doc["shards"].get(s["id"], {}).get("last_run"))
        if last is None:
            return (0, 0, order[s["id"]])
        return (1, -(today() - last).days * s["weight"], order[s["id"]])

    shards.sort(key=priority)
    skip_extra = skip_names(args.targets.parent / "skip_companies.txt")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    briefs = []
    for s in shards[: args.scouts]:
        last = parse_date(doc["shards"].get(s["id"], {}).get("last_run"))
        since = (last - timedelta(days=OVERLAP_DAYS)) if last else today() - timedelta(days=FIRST_LOOKBACK_DAYS)
        known = {c["name"] for c in doc["companies"].values()
                 if c.get("name") and (s["region"] in (c.get("regions") or []) or not c.get("regions"))}
        briefs.append({
            "shard": s["id"],
            "region": REGIONS[s["region"]],
            "lens": lens_text(t, s["lens"]),
            "sectors": t["sectors"],
            "exclude": t.get("exclude") or [],
            "boosts": [{"id": b["id"], "label": b.get("label", b["id"])} for b in t.get("boosts") or []],
            "stages": t.get("stages") or [],
            "since": since.isoformat(),
            "backfill_to": (today() - timedelta(days=MAX_LOOKBACK_DAYS)).isoformat(),
            "first_search": last is None,
            "max_results": min(MAX_SCOUT_RESULTS_CAP, round(MAX_SCOUT_RESULTS * s["weight"])),
            "skip_companies": sorted(known | set(skip_extra)),
        })
    emit({"run_id": run_id, "today": today().isoformat(), "briefs": briefs})


def cmd_criteria(args) -> None:
    t = load_targets(args.targets)
    emit({
        "candidate_summary": t.get("candidate_summary", ""),
        "function": t["function"],
        "sectors": t["sectors"],
        "exclude": t.get("exclude") or [],
        "boosts": [{"id": b["id"], "label": b.get("label", b["id"])} for b in t.get("boosts") or []],
        "home": t["home"],
        "work_modes": t["work_modes"],
        "work_authorization": t.get("work_authorization") or [],
        "shared_background": t.get("shared_background") or [],
    })


def cmd_ingest(args) -> None:
    t = load_targets(args.targets)
    doc = load(args.state)
    if args.shard not in {s["id"] for s in build_shards(t)}:
        raise SystemExit(f"unknown shard {args.shard!r}")
    region = args.shard.split(":")[0]
    names = name_index(doc)
    added, merged, invalid = [], [], []
    for item in as_list(read_json(args.input)):
        if not isinstance(item, dict):
            invalid.append("not an object")
            continue
        name = clean_text(item.get("name"), 120)
        key = domain_key(item.get("domain") or item.get("website"))
        if not name or not key:
            invalid.append(name or "missing name")
            continue
        if item.get("excluded") is True:
            invalid.append(f"{name}: matches an exclusion")
            continue
        signal = {
            "shard": args.shard,
            "run": args.run,
            "type": clean_text(item.get("signal_type"), 40),
            "summary": clean_text(item.get("signal_summary"), 300),
            "date": iso_date(item.get("signal_date")),
            "sources": clean_urls(item.get("source_urls")),
            "seen": today().isoformat(),
        }
        existing = key if key in doc["companies"] else names.get(norm(name))
        if existing:
            company = doc["companies"][existing]
            known_sources = {u for sig in company.get("signals", []) for u in sig.get("sources", [])}
            if signal["sources"] and not set(signal["sources"]) <= known_sources:
                company.setdefault("signals", []).append(signal)
                company["updated"] = today().isoformat()
            if region not in company.setdefault("regions", []):
                company["regions"].append(region)
            merged.append(company["name"])
            continue
        doc["companies"][key] = {
            "name": name,
            "domain": key,
            "hq_country": clean_text(item.get("hq_country"), 60),
            "regions": [region],
            "why": clean_text(item.get("why_fit") or item.get("why"), 300),
            "status": "discovered",
            "first_seen": today().isoformat(),
            "first_run": args.run,
            "updated": today().isoformat(),
            "signals": [signal],
        }
        names[norm(name)] = key
        added.append(name)

    shard = doc["shards"].setdefault(args.shard, {"runs": 0, "found": 0})
    shard["last_run"] = today().isoformat()
    shard["runs"] = shard.get("runs", 0) + 1
    shard["found"] = shard.get("found", 0) + len(added)
    save(args.state, doc)
    emit({"shard": args.shard, "added": added, "already_known": merged, "invalid": invalid})


def cmd_queue(args) -> None:
    doc = load(args.state)
    waiting = [c for c in doc["companies"].values() if c.get("status") == "discovered"]
    waiting.sort(key=lambda c: max((s.get("date") or s.get("seen") or "" for s in c.get("signals", [])), default=""), reverse=True)
    emit({
        "waiting_total": len(waiting),
        "batch": [{"name": c["name"], "domain": c["domain"], "hq_country": c.get("hq_country", "")} for c in waiting[: args.limit]],
    })


def cmd_record(args) -> None:
    t = load_targets(args.targets)
    doc = load(args.state)
    boost_ids = {b["id"] for b in t.get("boosts") or []}
    results, invalid = [], []
    for item in as_list(read_json(args.input)):
        if not isinstance(item, dict):
            invalid.append("not an object")
            continue
        key = domain_key(item.get("domain"))
        if key not in doc["companies"]:
            invalid.append(f"{item.get('domain')}: not in state (verify only queued companies)")
            continue
        c = doc["companies"][key]
        verdict = pick(item.get("verdict"), VERDICTS, "")
        if not verdict:
            invalid.append(f"{key}: verdict must be qualified or rejected")
            continue
        sig = item.get("signal") or {}
        c.update({
            "hq_country": clean_text(item.get("hq_country") or c.get("hq_country"), 60),
            "markets": [clean_text(m, 40) for m in (item.get("markets") or [])][:8],
            "product": clean_text(item.get("product"), 300),
            "sector": clean_text(item.get("sector"), 60),
            "sector_fit": pick(item.get("sector_fit"), SECTOR_FIT, "none"),
            "signal": {
                "type": clean_text(sig.get("type"), 40),
                "summary": clean_text(sig.get("summary"), 300),
                "amount_usd": sig.get("amount_usd") if isinstance(sig.get("amount_usd"), (int, float)) else None,
                "date": iso_date(sig.get("date")),
                "investors": [clean_text(i, 60) for i in (sig.get("investors") or [])][:6],
                "sources": clean_urls(sig.get("sources")),
                "quote": clean_text(sig.get("quote"), 300),
            },
            "boosts": sorted({str(b) for b in (item.get("boosts") or []) if str(b) in boost_ids}),
            "home_presence": pick(item.get("home_presence"), HOME_PRESENCE, "unknown"),
            "headcount_band": pick(item.get("headcount_band"), HEADCOUNT, "unknown"),
            "function_team": pick(item.get("function_team"), TEAM, "unknown"),
            "function_team_evidence": clean_text(item.get("function_team_evidence"), 300),
            "open_roles": clean_urls(item.get("open_roles")),
            "remote_signal": pick(item.get("remote_signal"), REMOTE, "unknown"),
            "remote_evidence": clean_text(item.get("remote_evidence"), 200),
            "red_flags": [clean_text(f, 150) for f in (item.get("red_flags") or [])][:5],
            "confidence": pick(item.get("confidence"), CONFIDENCE, "low"),
            "summary": clean_text(item.get("summary"), 400),
            "angle": clean_text(item.get("angle"), 300),
            "verified_on": today().isoformat(),
            "verified_run": args.run,
            "updated": today().isoformat(),
        })
        reason = ""
        if item.get("excluded") is True:
            reason = clean_text(item.get("reject_reason"), 200) or "matches an exclusion"
        elif c["sector_fit"] == "none":
            reason = "outside your target sectors"
        elif verdict == "rejected":
            reason = clean_text(item.get("reject_reason"), 200) or "rejected by verifier"
        if reason:
            c.update({"status": "rejected", "reject_reason": reason, "score": 0, "tier": "-"})
            c.pop("score_parts", None)
        else:
            c["status"] = "verified" if c.get("status") in ("discovered", "rejected", None) else c["status"]
            c.pop("reject_reason", None)
            c["score"], c["tier"], c["score_parts"] = score(c, t)
        results.append({"name": c["name"], "status": c["status"], "tier": c["tier"], "score": c["score"], "reason": reason})
    save(args.state, doc)
    emit({"recorded": results, "invalid": invalid})


def cmd_li_queue(args) -> None:
    doc = load(args.state)
    ready = [c for c in doc["companies"].values()
             if c.get("status") in ("verified", "shortlisted") and c.get("tier") in ("A", "B") and not c.get("linkedin")]
    ready.sort(key=lambda c: -c.get("score", 0))
    emit([{"name": c["name"], "domain": c["domain"], "hq_country": c.get("hq_country", ""), "tier": c["tier"]} for c in ready[: args.limit]])


def cmd_li_record(args) -> None:
    t = load_targets(args.targets)
    doc = load(args.state)
    done, invalid = [], []
    for item in as_list(read_json(args.input)):
        key = domain_key((item or {}).get("domain"))
        if key not in doc["companies"]:
            invalid.append(str((item or {}).get("domain")))
            continue
        c = doc["companies"][key]
        people = []
        for p in (item.get("people") or [])[:8]:
            if not isinstance(p, dict) or not clean_text(p.get("name")):
                continue
            people.append({
                "name": clean_text(p.get("name"), 80),
                "title": clean_text(p.get("title"), 120),
                "profile_url": clean_url(p.get("profile_url")),
                "role": pick(p.get("role"), PERSON_ROLES, "other"),
                "notes": clean_text(p.get("notes"), 200),
            })
        c["linkedin"] = {
            "checked": today().isoformat(),
            "company_url": clean_url(item.get("company_url")),
            "headcount": clean_text(item.get("headcount"), 40),
            "people": people,
            "notes": clean_text(item.get("notes"), 300),
            "blocked": bool(item.get("blocked")),
        }
        for field, allowed in (("headcount_band", HEADCOUNT), ("function_team", TEAM), ("home_presence", HOME_PRESENCE)):
            value = pick(item.get(field), allowed, "")
            if value and value != "unknown":
                c[field] = value
        remote = pick(item.get("remote_signal"), REMOTE, "")
        if remote and remote != "unknown":
            c["remote_signal"] = remote
            c["remote_evidence"] = clean_text(item.get("remote_evidence") or "LinkedIn: " + c["linkedin"]["notes"], 200)
        rescore(c, t)
        c["updated"] = today().isoformat()
        done.append({"name": c["name"], "people": len(people), "tier": c.get("tier"), "score": c.get("score")})
    save(args.state, doc)
    emit({"recorded": done, "invalid": invalid})


def company_block(c: dict) -> list:
    s = c.get("signal") or {}
    amount = f"${s['amount_usd'] / 1e6:.1f}M " if s.get("amount_usd") else ""
    lines = [
        f"### {c['name']} ({c['domain']}) - Tier {c.get('tier')} · {c.get('score')}",
        f"- **What:** {c.get('product') or c.get('why')} ({c.get('sector') or '?'}, fit {c.get('sector_fit')}; HQ {c.get('hq_country') or '?'})",
        f"- **Signal:** {amount}{s.get('summary') or s.get('type') or ''} {s.get('date') or ''}".rstrip(),
        f"- **Team:** {c.get('function_team')} - {c.get('function_team_evidence') or 'no evidence noted'}",
        f"- **Size / remote:** {c.get('headcount_band')} people; {c.get('remote_signal')}" + (f" ({c['remote_evidence']})" if c.get("remote_evidence") else "")
        + (f"; near you: {c['home_presence']}" if c.get("home_presence") not in (None, "unknown", "none") else ""),
    ]
    if c.get("angle"):
        lines.append(f"- **Angle:** {c['angle']}")
    if c.get("red_flags"):
        lines.append(f"- **Red flags:** {'; '.join(c['red_flags'])}")
    for p in (c.get("linkedin") or {}).get("people", []):
        lines.append(f"- **{p['role'].replace('_', ' ')}:** {p['name']}, {p['title']}" + (f" - {p['profile_url']}" if p.get("profile_url") else ""))
    sources = (s.get("sources") or []) + (c.get("open_roles") or [])
    if sources:
        lines.append("- **Sources:** " + " · ".join(sources[:4]))
    return lines


def cmd_digest(args) -> None:
    doc = load(args.state)
    comps = list(doc["companies"].values())
    verified = sorted((c for c in comps if c.get("verified_run") == args.run and c.get("status") not in ("discovered", "rejected")),
                      key=lambda c: -c.get("score", 0))
    li_updates = [c for c in comps if (c.get("linkedin") or {}).get("checked") == today().isoformat() and c not in verified]
    rejected = [c for c in comps if c.get("verified_run") == args.run and c.get("status") == "rejected"]
    discovered = [c for c in comps if c.get("first_run") == args.run]
    waiting = sum(1 for c in comps if c.get("status") == "discovered")

    out = [f"# Prospect run {args.run}", "",
           f"New candidates found: {len(discovered)} · verified this run: {len(verified)} · rejected: {len(rejected)} · still waiting for verification: {waiting}"]
    if args.notes:
        out += ["", f"Notes: {clean_text(args.notes, 600)}"]
    for tier in ("A", "B", "C"):
        group = [c for c in verified if c.get("tier") == tier]
        if group:
            out += ["", f"## Tier {tier}", ""]
            for c in group:
                out += company_block(c) + [""]
    if li_updates:
        out += ["", "## LinkedIn updates on earlier companies", ""]
        for c in li_updates:
            out += company_block(c) + [""]
    if rejected:
        out += ["", "## Rejected", ""] + [f"- {c['name']} ({c['domain']}): {c.get('reject_reason')}" for c in rejected]
    text = "\n".join(out).rstrip() + "\n"

    runs_dir = args.state.parent / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    target = runs_dir / f"{re.sub(r'[^0-9A-Za-z_-]', '', args.run)}.md"
    target.write_text(text, encoding="utf-8")
    doc["runs"].append({"run": args.run, "date": today().isoformat(), "found": len(discovered),
                        "verified": len(verified), "rejected": len(rejected), "waiting": waiting})
    doc["runs"] = doc["runs"][-MAX_RUN_LOG:]
    save(args.state, doc)
    print(f"digest: {target}\n")
    print(text)


def cmd_list(args) -> None:
    doc = load(args.state)
    rows = [c for c in doc["companies"].values()
            if (not args.tier or c.get("tier") == args.tier) and (not args.status or c.get("status") == args.status)]
    rows.sort(key=lambda c: (-c.get("score", 0), c.get("name", "")))
    for c in rows[: args.limit]:
        s = c.get("signal") or {}
        print(" | ".join([f"{c.get('tier', '-'):1}", f"{c.get('score', 0):>3}", c.get("status", ""), c["name"], c["domain"],
                          c.get("hq_country", ""), f"{s.get('type', '')} {s.get('date', '')}".strip(), c.get("remote_signal", "")]))
    print(f"({min(len(rows), args.limit)} of {len(rows)})")


def cmd_status(args) -> None:
    doc = load(args.state)
    key = domain_key(args.domain)
    if key not in doc["companies"]:
        raise SystemExit(f"{args.domain}: not in state")
    c = doc["companies"][key]
    c["status"] = args.status
    c.setdefault("history", []).append({"date": today().isoformat(), "status": args.status, "note": clean_text(args.note, 300)})
    c["updated"] = today().isoformat()
    save(args.state, doc)
    emit({"name": c["name"], "status": c["status"]})


def cmd_adjust(args) -> None:
    t = load_targets(args.targets)
    doc = load(args.state)
    key = domain_key(args.domain)
    if key not in doc["companies"]:
        raise SystemExit(f"{args.domain}: not in state")
    c = doc["companies"][key]
    changed = []
    for field, value in (("remote_signal", args.remote), ("home_presence", args.home_presence),
                         ("sector_fit", args.sector_fit), ("function_team", args.team)):
        if value:
            c[field] = value
            changed.append(f"{field}={value}")
    boost_ids = {b["id"] for b in t.get("boosts") or []}
    for bid in args.add_boost or []:
        if bid not in boost_ids:
            raise SystemExit(f"unknown boost {bid!r}; defined: {', '.join(sorted(boost_ids)) or 'none'}")
        c["boosts"] = sorted(set(c.get("boosts") or []) | {bid})
        changed.append(f"+boost {bid}")
    for bid in args.drop_boost or []:
        c["boosts"] = sorted(set(c.get("boosts") or []) - {bid})
        changed.append(f"-boost {bid}")
    if not changed:
        raise SystemExit("nothing to adjust: pass --remote, --home-presence, --sector-fit, --team, --add-boost or --drop-boost")
    c.setdefault("history", []).append({"date": today().isoformat(), "status": c.get("status"),
                                        "note": clean_text("adjusted " + ", ".join(changed) + (f" ({args.note})" if args.note else ""), 300)})
    rescore(c, t)
    c["updated"] = today().isoformat()
    save(args.state, doc)
    emit({"name": c["name"], "changed": changed, "score": c.get("score"), "tier": c.get("tier")})


# ------------------------------------------------------------- contacts

def company_threads(doc: dict, key: str) -> list:
    """Contacts at this company that aren't closed (drafted ones count: a draft may already be sent)."""
    if not key:
        return []
    return [c for c in doc["contacts"].values() if c.get("domain") == key and c.get("status") != "closed"]


def cmd_next(args) -> None:
    """Ranked companies ready for first contact: best tier, then score; nobody contacted yet."""
    doc = load(args.state)
    tiers = ("A", "B", "C") if args.include_c else ("A", "B")
    ready = [c for c in doc["companies"].values()
             if c.get("status") in ("verified", "shortlisted") and c.get("tier") in tiers
             and not any(p.get("domain") == c["domain"] for p in doc["contacts"].values())]
    ready.sort(key=lambda c: (c.get("status") != "shortlisted", c.get("tier"), -c.get("score", 0), c.get("name", "")))
    emit([{"rank": i + 1, "name": c["name"], "domain": c["domain"], "tier": c["tier"], "score": c.get("score"),
           "status": c["status"], "angle": c.get("angle", ""),
           "decision_maker": next((p for p in (c.get("linkedin") or {}).get("people", []) if p["role"] == "decision_maker"), None)}
          for i, c in enumerate(ready[: args.limit])])


def find_contact(doc: dict, ref: str) -> dict:
    if ref in doc["contacts"]:
        return doc["contacts"][ref]
    url = clean_url(ref).rstrip("/")
    hits = [c for c in doc["contacts"].values()
            if (url and c.get("profile_url", "").rstrip("/") == url) or norm(c.get("name")) == norm(ref)]
    if len(hits) == 1:
        return hits[0]
    raise SystemExit(f"{ref}: {'several contacts match; use the id' if hits else 'no such contact'}")


def cmd_contact(args) -> None:
    doc = load(args.state)
    when = iso_date(args.date) or today().isoformat()
    if args.action == "add":
        if not args.name:
            raise SystemExit("contact add needs --name")
        key = domain_key(args.domain) if args.domain else ""
        company = doc["companies"].get(key, {}).get("name") if key else ""
        url = clean_url(args.url).rstrip("/")
        same_person = [c for c in doc["contacts"].values() if url and c.get("profile_url", "").rstrip("/") == url]
        if same_person:
            raise SystemExit(f"already in contacts: {same_person[0]['id']} ({same_person[0]['status']}); never contact the same person twice")
        if not args.force:
            open_threads = company_threads(doc, key)
            status = doc["companies"].get(key, {}).get("status")
            if open_threads or status in ("contacted", "replied", "call", "parked", "closed", "rejected"):
                who = ", ".join(f"{c['name']} ({c['status']})" for c in open_threads) or "no contact on record"
                raise SystemExit(f"{company or key} is already {status or 'in progress'}: {who}. "
                                 "Pass --force with --note '<why>' only for a deliberate second person (e.g. a stale invite).")
        cid = slug(args.name) + (f"-{slug(key.split('.')[0])}" if key else "")
        if cid in doc["contacts"]:
            raise SystemExit(f"{cid} already exists; use `contact <action> {cid}`")
        doc["contacts"][cid] = {
            "id": cid, "name": clean_text(args.name, 80), "title": clean_text(args.title, 120),
            "profile_url": clean_url(args.url), "domain": key, "company": clean_text(args.company or company, 120),
            "senior": bool(args.senior), "status": "drafted", "dates": {"drafted": when},
            "drafts": {}, "notes": [clean_text(args.note, 300)] if args.note else [],
        }
        save(args.state, doc)
        emit(doc["contacts"][cid])
        return

    if not args.ref:
        raise SystemExit(f"contact {args.action} needs a contact id, name or profile URL")
    c = find_contact(doc, args.ref)
    if args.action == "draft":
        if not args.kind or not args.file:
            raise SystemExit("contact draft needs --kind (note|followup|nudge|reply) and --file")
        c.setdefault("drafts", {})[args.kind] = Path(args.file).read_text(encoding="utf-8").strip()
    elif args.action == "show":
        emit(c)
        return
    elif args.action in ("requested", "accepted", "followed_up", "nudged", "replied", "closed"):
        c["status"] = args.action
        c.setdefault("dates", {})[args.action] = when
        company = doc["companies"].get(c.get("domain") or "")
        if company:
            advance(company, "replied" if args.action == "replied" else "contacted")
    if args.senior is not None and args.action != "add":
        c["senior"] = bool(args.senior)
    if args.note:
        c.setdefault("notes", []).append(f"{when}: {clean_text(args.note, 300)}")
    save(args.state, doc)
    emit({"id": c["id"], "name": c["name"], "status": c["status"], "dates": c.get("dates", {})})


def cmd_contacts(args) -> None:
    doc = load(args.state)
    rows = [c for c in doc["contacts"].values() if not args.status or c.get("status") == args.status]
    rows.sort(key=lambda c: max((c.get("dates") or {}).values(), default=""), reverse=True)
    for c in rows[: args.limit]:
        last = max((c.get("dates") or {}).items(), key=lambda kv: kv[1], default=("", ""))
        print(" | ".join([c["id"], c["status"], f"{last[0]} {last[1]}".strip(), c["name"], c.get("title", ""), c.get("company", "")]))
    print(f"({min(len(rows), args.limit)} of {len(rows)})")


def cmd_due(args) -> None:
    doc = load(args.state)
    cfg = load_outreach(args.outreach)
    wait = args.wait if args.wait is not None else int(cfg["followup_wait_days"])
    extra = int(cfg["senior_extra_days"])
    nudge = int(cfg["second_nudge_days"])
    stale = int(cfg["stale_invite_days"])
    now = parse_date(args.date) or today()
    due_now, due_later, stale_invites = [], [], []
    for c in doc["contacts"].values():
        dates = c.get("dates") or {}
        status = c.get("status")
        row = {"id": c["id"], "name": c["name"], "title": c.get("title", ""), "company": c.get("company", ""),
               "profile_url": c.get("profile_url", ""), "has_draft": "followup" in (c.get("drafts") or {})}
        if status == "accepted" and parse_date(dates.get("accepted")):
            when = parse_date(dates["accepted"]) + timedelta(days=wait + (extra if c.get("senior") else 0))
            row.update({"kind": "followup", "accepted": dates["accepted"], "due": when.isoformat()})
        elif status == "followed_up" and nudge and parse_date(dates.get("followed_up")):
            when = parse_date(dates["followed_up"]) + timedelta(days=nudge)
            row.update({"kind": "nudge", "followed_up": dates["followed_up"], "due": when.isoformat()})
        elif status == "requested" and parse_date(dates.get("requested")):
            age = (now - parse_date(dates["requested"])).days
            if age >= stale:
                stale_invites.append({**row, "requested": dates["requested"], "days_waiting": age})
            continue
        else:
            continue
        (due_now if parse_date(row["due"]) <= now else due_later).append(row)
    due_now.sort(key=lambda r: r["due"])
    due_later.sort(key=lambda r: r["due"])
    emit({"today": now.isoformat(), "wait_days": wait, "senior_extra_days": extra,
          "due_now": due_now, "due_later": due_later, "stale_invites": stale_invites})


# ------------------------------------------------------------- helpers

def clipboard_command():
    if sys.platform == "darwin":
        return ["pbcopy"]
    if os.name == "nt":
        return ["clip"]
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
        if shutil.which(cmd[0]):
            return cmd
    return None


def cmd_copy(args) -> None:
    text = Path(args.file).read_text(encoding="utf-8").strip() if args.file else sys.stdin.read().strip()
    cmd = clipboard_command()
    if not cmd:
        raise SystemExit("no clipboard tool found (install wl-clipboard, xclip or xsel); copy the text by hand")
    subprocess.run(cmd, input=text.encode("utf-16le" if cmd == ["clip"] else "utf-8"), check=True)
    emit({"copied_chars": len(text)})


def cmd_open(args) -> None:
    url = clean_url(args.url)
    if not url:
        raise SystemExit("only http(s) URLs can be opened")
    emit({"opened": url, "ok": bool(webbrowser.open(url, new=2))})


def cmd_stats(args) -> None:
    doc = load(args.state)
    by_status, by_tier, by_contact = {}, {}, {}
    for c in doc["companies"].values():
        by_status[c.get("status")] = by_status.get(c.get("status"), 0) + 1
        if c.get("status") not in ("discovered", "rejected"):
            by_tier[c.get("tier")] = by_tier.get(c.get("tier"), 0) + 1
    for p in doc["contacts"].values():
        by_contact[p.get("status")] = by_contact.get(p.get("status"), 0) + 1
    coverage = {}
    if args.targets.is_file():
        coverage = {s["id"]: doc["shards"].get(s["id"], {}).get("last_run", "never") for s in build_shards(load_targets(args.targets))}
    emit({"companies": len(doc["companies"]), "by_status": by_status, "by_tier": by_tier,
          "contacts": by_contact, "shards": coverage, "last_runs": doc["runs"][-5:]})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--state", type=Path, default=STATE)
    p.add_argument("--targets", type=Path, default=TARGETS)
    p.add_argument("--outreach", type=Path, default=OUTREACH)
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("check").set_defaults(func=cmd_check)

    s = sub.add_parser("plan")
    s.add_argument("--scouts", type=int, default=4)
    s.add_argument("--region", choices=sorted(REGIONS))
    s.add_argument("--lens", choices=sorted(LENSES))
    s.set_defaults(func=cmd_plan)

    sub.add_parser("criteria").set_defaults(func=cmd_criteria)

    s = sub.add_parser("ingest")
    s.add_argument("--shard", required=True)
    s.add_argument("--run", required=True)
    s.add_argument("--in", dest="input", type=Path, required=True)
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("queue")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_queue)

    s = sub.add_parser("record")
    s.add_argument("--run", required=True)
    s.add_argument("--in", dest="input", type=Path, required=True)
    s.set_defaults(func=cmd_record)

    s = sub.add_parser("li-queue")
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(func=cmd_li_queue)

    s = sub.add_parser("li-record")
    s.add_argument("--in", dest="input", type=Path, required=True)
    s.set_defaults(func=cmd_li_record)

    s = sub.add_parser("digest")
    s.add_argument("--run", required=True)
    s.add_argument("--notes", default="")
    s.set_defaults(func=cmd_digest)

    s = sub.add_parser("list")
    s.add_argument("--tier", choices=["A", "B", "C"])
    s.add_argument("--status", choices=sorted(STATUSES))
    s.add_argument("--limit", type=int, default=50)
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("status")
    s.add_argument("domain")
    s.add_argument("status", choices=sorted(USER_STATUSES))
    s.add_argument("--note", default="")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("adjust")
    s.add_argument("domain")
    s.add_argument("--remote", choices=sorted(REMOTE))
    s.add_argument("--home-presence", dest="home_presence", choices=sorted(HOME_PRESENCE))
    s.add_argument("--sector-fit", dest="sector_fit", choices=sorted(SECTOR_FIT))
    s.add_argument("--team", choices=sorted(TEAM))
    s.add_argument("--add-boost", dest="add_boost", action="append")
    s.add_argument("--drop-boost", dest="drop_boost", action="append")
    s.add_argument("--note", default="")
    s.set_defaults(func=cmd_adjust)

    s = sub.add_parser("contact")
    s.add_argument("action", choices=["add", "draft", "show", "requested", "accepted", "followed_up", "nudged", "replied", "closed"])
    s.add_argument("ref", nargs="?", help="contact id, name or profile URL (not for add)")
    s.add_argument("--name")
    s.add_argument("--title", default="")
    s.add_argument("--url", default="")
    s.add_argument("--domain", default="")
    s.add_argument("--company", default="")
    s.add_argument("--senior", type=lambda v: v.lower() in ("1", "yes", "true"), default=None)
    s.add_argument("--kind", choices=["note", "followup", "nudge", "reply"])
    s.add_argument("--file")
    s.add_argument("--date", help="YYYY-MM-DD, default today")
    s.add_argument("--note", default="")
    s.add_argument("--force", action="store_true", help="add a second person at a company already in progress")
    s.set_defaults(func=cmd_contact)

    s = sub.add_parser("next")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--include-c", dest="include_c", action="store_true")
    s.set_defaults(func=cmd_next)

    s = sub.add_parser("contacts")
    s.add_argument("--status", choices=CONTACT_STATES)
    s.add_argument("--limit", type=int, default=100)
    s.set_defaults(func=cmd_contacts)

    s = sub.add_parser("due")
    s.add_argument("--wait", type=int, help="override followup_wait_days for this check")
    s.add_argument("--date", help="pretend today is YYYY-MM-DD")
    s.set_defaults(func=cmd_due)

    s = sub.add_parser("copy")
    s.add_argument("--file", help="text file to copy (default: stdin)")
    s.set_defaults(func=cmd_copy)

    s = sub.add_parser("open")
    s.add_argument("url")
    s.set_defaults(func=cmd_open)

    sub.add_parser("stats").set_defaults(func=cmd_stats)
    return p


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
