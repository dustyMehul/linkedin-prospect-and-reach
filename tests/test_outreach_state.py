"""outreach_state keeps the workflow's memory: shards, dedupe, scoring, contacts, follow-up dates."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import outreach_state as st  # noqa: E402

EXAMPLE = ROOT / "examples" / "targets.remote-data-engineer.json"


class OutreachStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "profile").mkdir()
        self.targets = self.root / "profile" / "targets.json"
        shutil.copy(EXAMPLE, self.targets)
        self.outreach = self.root / "profile" / "outreach.json"
        self.outreach.write_text(json.dumps({"followup_wait_days": 3, "senior_extra_days": 2, "second_nudge_days": 5}), encoding="utf-8")
        self.state = self.root / "data" / "companies.json"
        self.base = ["--state", str(self.state), "--targets", str(self.targets), "--outreach", str(self.outreach)]
        self.n = 0

    def run_cmd(self, *argv, payload=None):
        args = list(argv)
        if payload is not None:
            self.n += 1
            path = self.root / f"in{self.n}.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            args += ["--in", str(path)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            st.main(self.base + args)
        text = out.getvalue()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def doc(self):
        return json.loads(self.state.read_text(encoding="utf-8"))

    def hit(self, name="Gridly", domain="https://www.gridly.io/about", **extra):
        item = {"name": name, "domain": domain, "hq_country": "UK", "signal_type": "funding",
                "signal_summary": "Raised a Series A", "signal_date": st.today().isoformat(),
                "source_urls": ["https://news.example.com/gridly"]}
        item.update(extra)
        return item

    def verified(self, domain="gridly.io", **extra):
        item = {"domain": domain, "verdict": "qualified", "sector": "Climate tech", "sector_fit": "core",
                "signal": {"type": "funding", "date": (st.today() - timedelta(days=30)).isoformat(), "sources": ["https://x.example.com"]},
                "function_team": "hiring", "remote_signal": "remote_first", "headcount_band": "11-50",
                "home_presence": "none", "confidence": "high", "boosts": ["first_data_hire", "made_up"]}
        item.update(extra)
        return item

    # ---- profile and map

    def test_check_validates_and_shows_map(self):
        out = self.run_cmd("check")
        self.assertTrue(out["ok"])
        self.assertEqual(out["shards"][0], "uk_ie:funding (x2)")

    def test_check_rejects_bad_profile(self):
        bad = json.loads(EXAMPLE.read_text())
        bad["regions"] = {"mars": {"weight": 1}}
        bad["work_modes"] = ["teleport"]
        self.targets.write_text(json.dumps(bad))
        with self.assertRaises(SystemExit) as ctx:
            self.run_cmd("check")
        self.assertIn("unknown region", str(ctx.exception))
        self.assertIn("work_modes", str(ctx.exception))

    def test_plan_starts_with_heavy_regions_and_rotates(self):
        plan = self.run_cmd("plan", "--scouts", "2")
        self.assertEqual([b["shard"] for b in plan["briefs"]], ["uk_ie:funding", "europe:funding"])
        self.assertIn("data engineering", self.run_cmd("plan", "--lens", "hiring")["briefs"][0]["lens"])
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[])
        nxt = self.run_cmd("plan", "--scouts", "1")
        self.assertEqual(nxt["briefs"][0]["shard"], "europe:funding")

    def test_plan_includes_skip_file(self):
        (self.root / "profile" / "skip_companies.txt").write_text("# talking already\nAcme Data\n")
        self.assertIn("Acme Data", self.run_cmd("plan")["briefs"][0]["skip_companies"])

    # ---- ingest / record

    def test_ingest_dedupes_by_domain_and_name(self):
        out = self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1",
                           payload=[self.hit(), self.hit(name="Gridly Ltd", domain="gridly.io"), self.hit(name="Other", domain="", )])
        self.assertEqual(out["added"], ["Gridly"])
        self.assertEqual(out["already_known"], ["Gridly"])
        self.assertEqual(out["invalid"], ["Other"])
        self.assertIn("gridly.io", self.doc()["companies"])

    def test_record_scores_and_ignores_unknown_boosts(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        out = self.run_cmd("record", "--run", "r1", payload=[self.verified()])
        rec = out["recorded"][0]
        # 30 sector + 25 fresh + 25 hiring + 15 remote + 10 size + 10 boost = 115 -> capped 100
        self.assertEqual((rec["tier"], rec["score"]), ("A", 100))
        self.assertEqual(self.doc()["companies"]["gridly.io"]["boosts"], ["first_data_hire"])

    def test_out_of_sector_or_excluded_is_rejected(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1",
                     payload=[self.hit(), self.hit(name="Coin", domain="coin.xyz")])
        out = self.run_cmd("record", "--run", "r1", payload=[
            self.verified(sector_fit="none"),
            self.verified(domain="coin.xyz", excluded=True, reject_reason="crypto"),
        ])
        self.assertEqual([r["status"] for r in out["recorded"]], ["rejected", "rejected"])
        self.assertEqual(out["recorded"][1]["reason"], "crypto")

    def test_onsite_only_scores_zero_for_remote_seeker_but_office_counts_for_hybrid(self):
        c = {"sector_fit": "core", "remote_signal": "onsite_only", "home_presence": "office_in_city",
             "headcount_band": "11-50", "confidence": "high", "function_team": "unknown", "signal": {}}
        remote_only = {"work_modes": ["remote"], "home": {"country": "PT"}, "home_presence_bonus": 0}
        hybrid = {"work_modes": ["hybrid"], "home": {"country": "PT"}, "home_presence_bonus": 0}
        self.assertEqual(st.work_mode_points(c, remote_only)[0], 0)
        self.assertEqual(st.work_mode_points(c, hybrid)[0], 15)

    def test_adjust_rescores(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        self.run_cmd("record", "--run", "r1", payload=[self.verified(remote_signal="unknown", boosts=[], function_team="has_leader")])
        before = self.doc()["companies"]["gridly.io"]["score"]
        out = self.run_cmd("adjust", "gridly.io", "--remote", "remote_first", "--add-boost", "streaming")
        self.assertEqual(out["score"], before + 9 + 5)

    def test_li_record_updates_people_and_remote(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        self.run_cmd("record", "--run", "r1", payload=[self.verified(remote_signal="unknown")])
        self.assertEqual(len(self.run_cmd("li-queue")), 1)
        self.run_cmd("li-record", payload=[{"domain": "gridly.io", "remote_signal": "remote_some",
                                            "people": [{"name": "Ana Silva", "title": "CTO", "role": "decision_maker",
                                                        "profile_url": "https://www.linkedin.com/in/ana"}]}])
        c = self.doc()["companies"]["gridly.io"]
        self.assertEqual(c["remote_signal"], "remote_some")
        self.assertEqual(c["linkedin"]["people"][0]["role"], "decision_maker")
        self.assertEqual(self.run_cmd("li-queue"), [])

    def test_digest_writes_file(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        self.run_cmd("record", "--run", "r1", payload=[self.verified()])
        text = self.run_cmd("digest", "--run", "r1")
        self.assertIn("## Tier A", text)
        self.assertTrue((self.root / "data" / "runs" / "r1.md").is_file())

    # ---- contacts and follow-ups

    def add_contact(self, name="Ana Silva", senior=False):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        args = ["contact", "add", "--name", name, "--domain", "gridly.io", "--url", "https://www.linkedin.com/in/ana"]
        if senior:
            args += ["--senior", "yes"]
        return self.run_cmd(*args)["id"]

    def test_contact_flow_moves_company_forward(self):
        cid = self.add_contact()
        self.assertEqual(cid, "ana-silva-gridly")
        self.run_cmd("contact", "requested", cid)
        self.assertEqual(self.doc()["companies"]["gridly.io"]["status"], "contacted")
        self.run_cmd("contact", "replied", "Ana Silva")
        self.assertEqual(self.doc()["companies"]["gridly.io"]["status"], "replied")

    def test_due_waits_and_gives_seniors_longer(self):
        cid = self.add_contact()
        senior = self.run_cmd("contact", "add", "--name", "Bo CEO", "--senior", "yes")["id"]
        accepted = (st.today() - timedelta(days=3)).isoformat()
        self.run_cmd("contact", "accepted", cid, "--date", accepted)
        self.run_cmd("contact", "accepted", senior, "--date", accepted)
        due = self.run_cmd("due")
        self.assertEqual([r["id"] for r in due["due_now"]], [cid])
        self.assertEqual([r["id"] for r in due["due_later"]], [senior])
        self.assertEqual(due["due_later"][0]["due"], (st.today() + timedelta(days=2)).isoformat())
        # a sooner window, if the user wants it
        self.assertEqual(len(self.run_cmd("due", "--wait", "1")["due_now"]), 2)

    def test_second_nudge_and_stale_invites(self):
        cid = self.add_contact()
        self.run_cmd("contact", "followed_up", cid, "--date", (st.today() - timedelta(days=5)).isoformat())
        other = self.run_cmd("contact", "add", "--name", "Cy Lee")["id"]
        self.run_cmd("contact", "requested", other, "--date", (st.today() - timedelta(days=30)).isoformat())
        due = self.run_cmd("due")
        self.assertEqual(due["due_now"][0]["kind"], "nudge")
        self.assertEqual(due["stale_invites"][0]["id"], other)

    def test_same_company_or_person_is_never_contacted_twice(self):
        cid = self.add_contact()
        with self.assertRaises(SystemExit) as ctx:
            self.run_cmd("contact", "add", "--name", "Ben Two", "--domain", "gridly.io")
        self.assertIn("ana-silva-gridly", str(ctx.exception).replace("Ana Silva", "ana-silva-gridly"))
        with self.assertRaises(SystemExit):  # same profile, even without a company
            self.run_cmd("contact", "add", "--name", "Ana S", "--url", "https://www.linkedin.com/in/ana/")
        # a deliberate second person is allowed with --force
        self.run_cmd("contact", "add", "--name", "Ben Two", "--domain", "gridly.io", "--force", "--note", "Ana's invite went stale")
        # once every thread is closed and the company is not marked, a fresh contact needs no force
        self.assertEqual(self.run_cmd("contact", "closed", cid)["status"], "closed")

    def test_company_marked_contacted_by_hand_is_blocked(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1", payload=[self.hit()])
        self.run_cmd("status", "gridly.io", "contacted", "--note", "emailed outside the tool")
        with self.assertRaises(SystemExit):
            self.run_cmd("contact", "add", "--name", "Ana Silva", "--domain", "gridly.io")

    def test_next_is_ranked_and_skips_contacted(self):
        self.run_cmd("ingest", "--shard", "uk_ie:funding", "--run", "r1",
                     payload=[self.hit(), self.hit(name="Beta", domain="beta.io"), self.hit(name="Gamma", domain="gamma.io")])
        self.run_cmd("record", "--run", "r1", payload=[
            self.verified(),                                                    # A, 100
            self.verified(domain="beta.io", boosts=[], remote_signal="unknown", function_team="has_leader"),  # A, 81
            self.verified(domain="gamma.io", sector_fit="weak", function_team="has_leader", boosts=[], remote_signal="onsite_only"),  # C, 53
        ])
        self.assertEqual([r["domain"] for r in self.run_cmd("next")], ["gridly.io", "beta.io"])
        self.assertEqual(len(self.run_cmd("next", "--include-c")), 3)
        self.run_cmd("contact", "add", "--name", "Ana Silva", "--domain", "gridly.io")
        self.assertEqual([r["domain"] for r in self.run_cmd("next")], ["beta.io"])

    def test_draft_is_stored(self):
        cid = self.add_contact()
        draft = self.root / "d.txt"
        draft.write_text("Hi Ana,\nThanks for connecting.")
        self.run_cmd("contact", "draft", cid, "--kind", "followup", "--file", str(draft))
        self.assertIn("Thanks", self.doc()["contacts"][cid]["drafts"]["followup"])

    def test_open_refuses_non_http(self):
        with self.assertRaises(SystemExit):
            self.run_cmd("open", "file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
