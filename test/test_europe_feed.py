"""ponytail check: run with `python -m test.test_europe_feed` from the repo root (no network).

europe_tech wiring: registry loader, notify policy end to end on a Greenhouse payload + temp
SQLite file, --company/--dry-run, and Munich unchanged by all of it.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp(prefix="viserion-europe-")
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["EUROPE_REGISTRY_PATH"] = f"{TMP}/missing.json"  # import-time FEED_SCRAPERS: no-op feed
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
os.environ["TELEGRAM_CHAT_ID"] = "111"
os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"

import scheduler_entrypoint as se
from datetime import datetime, timedelta, timezone

from db.models import JobPostingRow, RunHostStats, RunLog, ScraperHealth
from db.session import SessionLocal, init_db
from notifier import telegram
from scrapers import ats, http
from scrapers.base import JobPosting
from targets.europe_registry import load_scrapers

REGISTRY = {
    "host_limits": {"example-ats.test": [2, 0.5]},
    "companies": [
        {"slug": "acme", "category": "quant_trading", "tier": 1, "clearance": False,
         "ats": "greenhouse", "ids": {"board_token": "acme"}, "status": "verified"},
        {"slug": "wd", "category": "bank", "tier": 2, "ats": "workday", "status": "verified",
         "ids": {"host": "wd.wd3.myworkdayjobs.com", "tenant": "wd", "site": "Ext",
                 "applied_facets": {"locationCountry": ["x"]}}},
        {"slug": "custom", "ats": "custom", "status": "custom_needed"},
        {"slug": "tt", "ats": "nosuchats", "ids": {"x": 1}, "status": "verified"},  # no adapter
        {"slug": "unv", "ats": "workday", "ids": {}, "status": "unverified"},
        {"slug": "noats", "status": "failed"},
    ],
}


def _gh(*jobs):
    """Greenhouse /jobs payload: (id, title, location)."""
    return {"jobs": [{"id": i, "title": t, "location": {"name": loc}, "absolute_url": f"https://acme.test/{i}",
                      "first_published": "2026-12-01T10:00:00Z"} for i, t, loc in jobs]}


class Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _serve(payload):
    return patch.object(ats, "session", lambda: type("S", (), {"request": lambda self, *a, **k: Resp(payload)})())


def _rows(session, feed, company):
    session.expire_all()
    return {r.external_id: r for r in session.query(JobPostingRow).filter_by(feed=feed, company=company)}


def loader() -> list:
    assert load_scrapers(f"{TMP}/missing.json") == [], "missing registry = no-op feed"
    path = Path(TMP, "europe_tech.json")
    path.write_text(json.dumps(REGISTRY))
    scrapers = load_scrapers(path)
    assert [(s.company, s.ats) for s in scrapers] == [("acme", "greenhouse"), ("wd", "workday")]
    assert scrapers[0].entry["tier"] == 1 and scrapers[0].ids == {"board_token": "acme"}
    assert scrapers[1].region_prefiltered
    assert http.HOST_LIMITS["example-ats.test"] == (2, 0.5), "registry host_limits reach the HTTP gate"
    with patch.dict(os.environ, {"EUROPE_REGISTRY_PATH": str(path)}):
        assert len(load_scrapers()) == 2, "path from EUROPE_REGISTRY_PATH"
    return scrapers


def policy() -> None:
    """apply_policy on its own: drop experienced + non-Europe, keep region-prefiltered ambiguous ones."""
    ps = [JobPosting("c", "1", "Software Engineering Intern", "London, UK", None),
          JobPosting("c", "2", "Senior Software Engineer", "London, UK", None),
          JobPosting("c", "3", "Quant Intern", "New York, NY", None),
          JobPosting("c", "4", "Graduate Analyst", "3 Locations", None),
          JobPosting("c", "5", "Junior Developer", None, None, locations=["Berlin", "Austin, TX"])]
    plain = type("P", (), {"region_prefiltered": False})()
    facets = type("F", (), {"region_prefiltered": True, "entry": {"tier": 2, "clearance": True}})()
    got = {p.external_id: (c["seniority"], c["priority"], n) for p, c, n in se.apply_policy("europe_tech", plain, ps)}
    assert got == {"1": ("intern", 1, True), "5": ("junior", 2, True)}, got
    got = {p.external_id: c for p, c, _ in se.apply_policy("europe_tech", facets, ps)}
    assert set(got) == {"1", "3", "4", "5"} and got["4"]["tier"] == 2 and got["4"]["requires_clearance"]
    # role_family_policy: the stricter of the two wins; non-tech is stored (not notified), never dropped
    ps = [JobPosting("c", "a", "Finance Intern", "Paris, France", None),            # notify x store -> store
          JobPosting("c", "b", "Data Science Intern", "Paris, France", None),       # notify x notify -> notify
          JobPosting("c", "c", "Senior Marketing Manager", "Paris, France", None),  # drop x store -> drop
          JobPosting("c", "d", "Software Engineer", "Paris, France", None),         # store x notify -> store
          JobPosting("c", "e", "Graduate Systems Engineer", "Paris, France", None),  # engineering -> store
          JobPosting("c", "f", "Praktikum Regelungstechnik", "Munich, Germany", None)]  # controls_robotics -> notify
    got = {p.external_id: (c["role_family"], n) for p, c, n in se.apply_policy("europe_tech", plain, ps)}
    assert got == {"a": ("finance_business", False), "b": ("data_ml", True), "d": ("software", False),
                   "e": ("engineering", False), "f": ("controls_robotics", True)}, got
    with patch.dict(se.FEEDS["europe_tech"]["role_family_policy"], {"finance_business": "drop"}):
        assert "a" not in {p.external_id for p, _, _ in se.apply_policy("europe_tech", plain, ps)}
    # munich: everything, unclassified
    assert [(p.external_id, c, n) for p, c, n in se.apply_policy("munich", plain, ps)] == \
        [(p.external_id, {}, True) for p in ps]


def end_to_end(acme) -> None:
    init_db()
    session = SessionLocal()
    notify = patch.object(se, "notify_new_job", return_value=True)
    backlog = [(1, "Software Engineering Intern", "Amsterdam"), (2, "Senior Quant Researcher", "London")]

    with _serve(_gh(*backlog)), notify as m:
        se.run_scraper(session, acme, feed="europe_tech")  # first fetch: auto-seed, silent
    assert m.call_count == 0
    rows = _rows(session, "europe_tech", "acme")
    assert {k: r.notify_status for k, r in rows.items()} == {"1": "seeded"}, "senior never stored"
    r1 = rows["1"]
    assert (r1.seniority, r1.role_family, r1.country, r1.city, r1.category, r1.tier, r1.priority, r1.ats) == \
        ("intern", "software", "NL", "Amsterdam", "quant_trading", 1, 1, "greenhouse")
    h = session.get(ScraperHealth, "europe_tech:acme")
    assert h.last_job_count == 1, "count after the policy filter"
    assert h.last_incomplete is None, "first run counts"

    later = backlog + [(3, "Quant Trading Intern 2027", "London, UK"), (4, "Head of Trading", "London"),
                       (5, "Operations Analyst", "Dublin"), (6, "Graduate Software Engineer", "Austin, TX"),
                       (7, "Junior Developer", "Paris, France")]
    with _serve(_gh(*later)), notify as m:
        se.run_scraper(session, acme, feed="europe_tech")
        assert m.call_count == 0, "europe_tech delivers once per run (main), not per scraper"
        se.deliver_pending(session, "europe_tech")
    assert [c.args[0].external_id for c in m.call_args_list] == ["3", "7"], "junior (priority 2) last"
    rows = _rows(session, "europe_tech", "acme")
    assert {k: (r.notify_status, r.seniority, r.priority) for k, r in rows.items()} == {
        "1": ("seeded", "intern", 1), "3": ("sent", "intern", 1),
        "5": ("suppressed", "unknown", 1), "7": ("sent", "junior", 2)}, rows
    assert session.get(ScraperHealth, "europe_tech:acme").last_job_count == 4
    real_run = type(acme).run

    def capped_run(self):
        out = real_run(self)
        self.page_cap_hit = True
        return out
    with _serve(_gh(*later)), notify, patch.object(type(acme), "run", capped_run):  # guard reason kept for the dashboard
        se.run_scraper(session, acme, feed="europe_tech")
    assert session.get(ScraperHealth, "europe_tech:acme").last_incomplete == "page cap hit, listing incomplete"
    session.close()


def munich_unchanged() -> None:
    """Munich stores every posting its scraper returns (senior, non-Europe, unknown), unclassified."""
    session = SessionLocal()
    jobs = [JobPosting("mu", "1", "Senior Engineer", "Munich", None), JobPosting("mu", "2", "Job", "Austin, TX", None)]
    scraper = type("S", (), {"company": "mu", "run": lambda self: jobs})()
    with patch.object(se, "notify_new_job", return_value=True) as m:
        se.run_scraper(session, scraper)
    assert m.call_count == 2
    rows = _rows(session, "munich", "mu")
    assert {k: r.notify_status for k, r in rows.items()} == {"1": "sent", "2": "sent"}
    assert all(r.seniority is None and r.priority is None and r.country is None for r in rows.values())
    session.close()


def dry_run(acme) -> None:
    """--feed europe_tech --company X --dry-run: fetch + policy + print, no DB, no Telegram."""
    out = io.StringIO()
    argv = ["x", "--feed", "europe_tech", "--company", "acme", "--dry-run"]
    with _serve(_gh((10, "Data Science Intern", "Zurich"), (11, "Staff Engineer", "Zurich"))), \
            patch.dict(se.FEED_SCRAPERS, {"europe_tech": [acme]}), patch.object(sys, "argv", argv), \
            patch.object(se, "init_db", side_effect=AssertionError("dry run touched the DB")), \
            contextlib.redirect_stdout(out):
        se.main()
    assert out.getvalue() == "europe_tech\tacme\t10\tData Science Intern\tZurich\thttps://acme.test/10\tintern\tCH\tnotify\n", out.getvalue()

    # munich dry-run line format unchanged (T07 compares it against main)
    out = io.StringIO()
    mu = type("S", (), {"company": "mu", "run": lambda self: [JobPosting("mu", "1", "Senior X", "Munich", "u")]})()
    with patch.dict(se.FEED_SCRAPERS, {"munich": [mu]}), patch.object(sys, "argv", ["x", "--feed", "munich", "--dry-run"]), \
            contextlib.redirect_stdout(out):
        se.main()
    assert out.getvalue() == "munich\tmu\t1\tSenior X\tMunich\tu\n", out.getvalue()


def _row(**kw):
    base = dict(company="A&B <Capital>", title="Quant Intern <2027> & more", location="London, UK", url="https://x.test/1?a=1&b=2",
                tier=1, category="quant_trading", seniority="intern", city="London", country="GB", remote=False,
                requires_clearance=False)
    return type("Row", (), {**base, **kw})()


def message_format() -> None:
    sent = []
    with patch.object(telegram, "send_to_feed", lambda text, feed: sent.append((feed, text)) or True):
        telegram.notify_new_job(_row(), "europe_tech")
        telegram.notify_new_job(_row(seniority="junior", remote=True, requires_clearance=True, tier=None,
                                     category=None, city=None, country=None), "europe_tech")
        telegram.notify_new_job(JobPosting("A&B", "1", "Dev <x>", "München", "https://m.test/?a&b"), "munich")
    assert sent[0] == ("europe_tech", "🆕 <b>A&amp;B &lt;Capital&gt;</b> [T1 · quant_trading]\nQuant Intern &lt;2027&gt; &amp; more\n"
                       "🎓 Internship\n📍 London (GB)\nhttps://x.test/1?a=1&amp;b=2"), sent[0]
    assert sent[1][1].split("\n")[2:5] == ["▫️ Junior (lower priority)", "📍 London, UK · 🏠 Remote",
                                           "🔒 Security clearance required"], sent[1]
    assert sent[1][1].startswith("🆕 <b>A&amp;B &lt;Capital&gt;</b>\n"), "no empty tag"
    # Munich format is byte-for-byte the old one
    assert sent[2] == ("munich", "🆕 <b>New job — A&amp;B</b>\nDev &lt;x&gt;\n📍 München\nhttps://m.test/?a&amp;b"), sent[2]

    # europe digest: split under the limit, grouped, escaped, junior marked
    rows = [_row(company=f"co{i % 4}", title=f"Intern {i} " + "y" * 100, seniority="junior" if i % 2 else "intern")
            for i in range(150)]
    chunks = telegram.digest_chunks(rows, "🆕 <b>150 new postings</b>", "europe_tech")
    assert len(chunks) > 1 and all(len(t) <= telegram.MAX_MESSAGE_CHARS for t, _ in chunks)
    assert sorted(id(r) for _, m in chunks for r in m) == sorted(id(r) for r in rows)
    assert "<b>co0</b>" in chunks[0][0] and "• ▫️ Intern 1 " in chunks[0][0] + chunks[1][0] and "&amp;b=2" in chunks[0][0]


def flood_digest() -> None:
    """> flood_digest_over new jobs in one run -> grouped digest; rows sent only per confirmed message."""
    limit = se.FEEDS["europe_tech"]["flood_digest_over"]
    session = SessionLocal()

    def add(company, n):
        for i in range(n):
            session.add(JobPostingRow(feed="europe_tech", company=company, external_id=str(i), title=f"Intern {i} " + "z" * 300,
                                      url=f"https://f.test/{i}", notify_status="pending", seniority="intern", priority=1))
        session.commit()

    add("fl1", limit)  # exactly the limit: one message each
    with patch.object(se, "notify_new_job", return_value=True) as single, patch.object(se, "send_to_feed") as digest:
        assert se.deliver_pending(session, "europe_tech") == limit
    assert single.call_count == limit and digest.call_count == 0

    add("fl2", 30)  # over it: digest; Telegram confirms the 1st message only, then a 5xx
    texts = []

    def flaky(text, feed):
        texts.append(text)
        if len(texts) > 1:
            raise RuntimeError("HTTP 502")
        return True
    with patch.object(se, "notify_new_job") as single, patch.object(se, "send_to_feed", flaky):
        sent = se.deliver_pending(session, "europe_tech")
    assert single.call_count == 0 and texts[0].startswith("🆕 <b>30 new postings</b>") and len(texts) == 2
    status = [r.notify_status for r in _rows(session, "europe_tech", "fl2").values()]
    assert 0 < sent == status.count("sent") < 30 and status.count("pending") == 30 - sent, (sent, status)
    session.close()

    # main(): munich delivers per scraper (inside run_scraper), europe_tech once after all its scrapers
    calls = []
    mu = type("S", (), {"company": "mu", "run": lambda self: []})()
    eu = type("S", (), {"company": "eu", "run": lambda self: []})()
    with patch.dict(se.FEED_SCRAPERS, {"munich": [mu], "europe_tech": [eu]}), patch.object(sys, "argv", ["x"]), \
            patch.object(se, "deliver_pending", lambda s, feed, company=None, report=None: calls.append((feed, company))), \
            patch.object(se, "notify_health_summary", lambda r: False):
        se.main()
    assert calls == [("munich", None), ("europe_tech", None), ("munich", "mu"), ("europe_tech", None)], calls


def schedule() -> None:
    """min_interval_hours gates europe_tech (munich runs every time); every full run is logged per feed."""
    session = SessionLocal()
    session.query(RunLog).delete()
    session.query(JobPostingRow).filter_by(notify_status="pending").update({"notify_status": "sent"})  # flood_digest leftovers
    session.add(RunLog(feed="europe_tech", started_at=datetime.now(timezone.utc) - timedelta(days=31)))  # pruned
    session.commit()
    calls = []

    def scraper(company, postings):
        def run(self):
            calls.append(company)
            if postings is None:
                raise RuntimeError("down")
            return postings
        return type("S", (), {"company": company, "run": run})()
    mu = scraper("mu-log", [JobPosting("mu-log", "1", "Dev", "Munich", "u1"), JobPosting("mu-log", "2", "Dev 2", "Munich", "u2")])
    eu = [scraper("eu-log", [JobPosting("eu-log", "1", "Software Intern", "London, UK", "e1"),
                             JobPosting("eu-log", "2", "Senior Engineer", "London, UK", "e2")]), scraper("eu-down", None)]

    def main(*argv):
        calls.clear()
        with patch.dict(se.FEED_SCRAPERS, {"munich": [mu], "europe_tech": eu}), patch.object(sys, "argv", ["x", *argv]), \
                patch.object(se, "notify_new_job", return_value=True), \
                patch.object(se, "send_to_feed", side_effect=AssertionError("unexpected digest")), \
                patch.object(se, "notify_health_summary", lambda r: False):
            se.main()
        session.expire_all()
        return [(r.feed, r.scrapers_ok, r.scrapers_failed, r.fetched, r.kept, r.new, r.sent)
                for r in session.query(RunLog).order_by(RunLog.id)]

    # 1st run: both feeds; munich sends its 2 new jobs, europe auto-seeds (silent); the 31-day-old row is gone
    log = main()
    assert calls == ["mu-log", "eu-log", "eu-down"], calls
    assert log == [("munich", 1, 0, 2, 2, 2, 2), ("europe_tech", 1, 1, 3 - 1, 1, 1, 0)], log
    # 2nd run right after: europe_tech is inside its 3h interval -> not scraped, not logged
    log = main()
    assert calls == ["mu-log"] and [r[0] for r in log] == ["munich", "europe_tech", "munich"], (calls, log)
    assert log[-1] == ("munich", 1, 0, 2, 2, 0, 0), log
    # --force ignores it; so does a 3h-old last run (minus the cron slack)
    main("--force")
    assert calls == ["mu-log", "eu-log", "eu-down"], calls
    session.query(RunLog).filter_by(feed="europe_tech").update(
        {"started_at": datetime.now(timezone.utc) - timedelta(hours=3) + timedelta(minutes=2)})
    session.commit()
    log = main("--feed", "europe_tech")
    assert calls == ["eu-log", "eu-down"] and log[-1][0] == "europe_tech", (calls, log)
    # --company: debugging run, never gated nor logged
    n = len(log)
    assert len(main("--feed", "europe_tech", "--company", "eu-log")) == n and calls == ["eu-log"]
    session.close()


def incremental() -> None:
    """T23: early stop at a page of known ids; never counts as missed; full pass when due; munich untouched."""
    init_db()
    session = SessionLocal()
    wd = ats.Workday("wdi", host="wdi.wd3.myworkdayjobs.com", tenant="wdi", site="Ext",
                     applied_facets={"locationCountry": ["x"]}, search_texts=[""])
    listing, calls = [], []

    def request(_self, method, url, json=None, **kw):
        calls.append(json["offset"])
        return Resp({"jobPostings": listing[json["offset"]:json["offset"] + json["limit"]]})
    serve = patch.object(ats, "session", lambda: type("S", (), {"request": request})())

    def run(ids):
        listing[:] = [{"title": f"Graduate Software Engineer {i}", "externalPath": f"/job/{i}", "locationsText": "London",
                       "bulletFields": [f"R{i}"]} for i in ids]  # newest first
        calls.clear()
        with serve, patch.object(se, "notify_new_job", return_value=True):
            se.run_scraper(session, wd, feed="europe_tech")
        session.expire_all()
        return session.get(ScraperHealth, "europe_tech:wdi"), _rows(session, "europe_tech", "wdi")

    h, rows = run(range(50, 0, -1))  # first run: full (seed), 3 pages
    assert calls == [0, 20, 40] and len(rows) == 50 and h.last_full_pass_at and h.last_job_count == 50
    first_full = h.last_full_pass_at
    h, rows = run(range(51, 1, -1))  # 51 new on top, 1 gone: page 2 (31..12) is all known -> stop
    assert calls == [0, 20] and wd.early_stopped and not wd.incomplete, calls
    assert rows["R51"].notify_status == "pending"
    assert all(r.missed_runs == 0 and r.is_active for r in rows.values()), "unfetched pages are not missed"
    assert h.last_job_count == 50 and h.last_incomplete is None and h.last_full_pass_at == first_full
    h, rows = run(range(51, 1, -1))  # nothing new: one request; 20 kept is no ">50% drop"
    assert calls == [0] and h.last_incomplete is None and h.last_job_count == 50
    assert all(r.missed_runs == 0 for r in rows.values())
    h.last_full_attempt_at = datetime.now(timezone.utc) - timedelta(hours=25)  # full pass due
    session.commit()
    h, rows = run(range(51, 1, -1))
    assert calls == [0, 20, 40] and not wd.early_stopped and h.last_full_pass_at > first_full
    assert rows["R1"].missed_runs == 1 and rows["R2"].missed_runs == 0, "only a full pass counts as missed"
    # munich has no full_pass_hours: the same adapter always pages everything
    wd.known_ids = frozenset()
    calls.clear()
    with serve, patch.object(se, "notify_new_job", return_value=True):
        se.run_scraper(session, wd, feed="munich", seed_mode=True)
    assert calls == [0, 20, 40] and not wd.known_ids
    session.close()


def incremental_seen() -> None:
    """T27: known_ids = ids SEEN (dropped ones too); full pass due on the last full ATTEMPT (capped tenants)."""
    init_db()
    session = SessionLocal()
    wd = ats.Workday("wds", host="wds.wd3.myworkdayjobs.com", tenant="wds", site="Ext",
                     applied_facets={"locationCountry": ["x"]}, search_texts=[""], request_budget=2)
    # listing of 60 never fits the budget: every full attempt is incomplete, like jpmorgan/leonardo
    listing, calls = [], []

    def request(_self, method, url, json=None, **kw):
        calls.append(json["offset"])
        return Resp({"jobPostings": listing[json["offset"]:json["offset"] + json["limit"]]})

    def run(ids):
        # every other posting is senior -> dropped by the policy, so no page is all STORED ids
        listing[:] = [{"title": f"{'Senior' if i % 2 else 'Graduate'} Software Engineer {i}", "externalPath": f"/job/{i}",
                       "locationsText": "London", "bulletFields": [f"S{i}"]} for i in ids]
        calls.clear()
        with patch.object(ats, "session", lambda: type("S", (), {"request": request})()), \
                patch.object(se, "notify_new_job", return_value=True):
            se.run_scraper(session, wd, feed="europe_tech")
        session.expire_all()
        return session.get(ScraperHealth, "europe_tech:wds"), _rows(session, "europe_tech", "wds")

    h, rows = run(range(60, 0, -1))  # full attempt: budget used up, so not a counted full pass
    assert calls == [0, 20] and wd.incomplete and len(rows) == 20, (calls, len(rows))
    assert h.last_full_attempt_at and h.last_full_pass_at is None and len(json.loads(h.seen_ids)) == 40
    first_attempt = h.last_full_attempt_at
    h, rows = run(range(61, 1, -1))  # one new on top: page 2 (41..22) is all seen -> stop within budget
    assert calls == [0, 20] and wd.early_stopped and not wd.incomplete, calls
    h, rows = run(range(62, 2, -1))  # 62 new: page 1 has it, page 2 (42..23) all seen
    assert calls == [0, 20] and wd.early_stopped and rows["S62"].notify_status == "pending"
    assert h.last_full_attempt_at == first_attempt and {"S61", "S62", "S21"} <= set(json.loads(h.seen_ids))
    h, rows = run(range(62, 2, -1))  # nothing new: one request
    assert calls == [0] and wd.early_stopped
    assert all(r.missed_runs == 0 for r in rows.values())
    h.last_full_attempt_at = datetime.now(timezone.utc) - timedelta(hours=25)
    session.commit()
    h, rows = run(range(62, 2, -1))  # full attempt again: seen ids reset to this run's pages
    assert calls == [0, 20] and not wd.early_stopped and h.last_full_attempt_at > first_attempt.replace(tzinfo=None)
    assert sorted(json.loads(h.seen_ids)) == sorted(f"S{i}" for i in range(23, 63)), "reset, old ids gone"
    assert all(r.missed_runs == 0 and r.is_active for r in rows.values()), "capped run never counts as missed"
    session.close()


def rotation() -> None:
    """T24: europe_tech Workday tenants rotate in 3 groups (run_log); tier-1 override; skipped = untouched health."""
    assert [se.workday_group(c, 3) for c in ("leonardo", "airbus_ds", "salesforce")] == [0, 1, 2]  # crc32, stable
    session = SessionLocal()
    session.query(RunLog).delete()
    session.commit()
    calls = []

    def scraper(company, ats_name, tier=2):
        def run(self):
            calls.append(company)
            return [JobPosting(company, "1", "Software Intern", "London, UK", None)]
        return type("S", (), {"company": company, "ats": ats_name, "entry": {"tier": tier}, "run": run})()
    eu = [scraper("leonardo", "workday"), scraper("airbus_ds", "workday"), scraper("salesforce", "workday"),
          scraper("gh", "greenhouse")]

    def main(*argv, cfg=None):
        calls.clear()
        with patch.dict(se.FEED_SCRAPERS, {"munich": [], "europe_tech": eu}), patch.object(sys, "argv", ["x", *argv]), \
                patch.dict(se.FEEDS["europe_tech"], cfg or {}), patch.object(se, "deliver_pending", lambda *a, **k: 0), \
                patch.object(se, "notify_health_summary", lambda r: False):
            se.main()
        session.expire_all()
        return calls[:]

    assert main("--force") == ["leonardo", "gh"]  # nothing logged yet: group 0
    assert main("--force") == ["airbus_ds", "gh"]
    h = session.get(ScraperHealth, "europe_tech:salesforce")
    assert h is None, "a tenant not yet due has no health row (not a failed or empty run)"
    leo = session.get(ScraperHealth, "europe_tech:leonardo")
    leo_run, leo_row = leo.last_run_at, _rows(session, "europe_tech", "leonardo")["1"]
    assert (leo.consecutive_failures, leo.last_incomplete, leo_row.missed_runs, leo_row.is_active) == (0, None, 0, True)
    assert main("--force") == ["salesforce", "gh"]
    leo = session.get(ScraperHealth, "europe_tech:leonardo")
    assert leo.last_run_at == leo_run and _rows(session, "europe_tech", "leonardo")["1"].missed_runs == 0
    assert main("--force") == ["leonardo", "gh"], "wraps around"
    assert [r.workday_group for r in session.query(RunLog).filter_by(feed="europe_tech").order_by(RunLog.id)] == [0, 1, 2, 0]
    assert {r.workday_group for r in session.query(RunLog).filter_by(feed="munich")} == {None}
    # --company: that tenant now, whatever is due, and not logged (rotation state unchanged)
    assert main("--company", "salesforce") == ["salesforce"]
    # tier-1 override: fetched every run, outside the rotation
    eu[2].entry = {"tier": 1}
    assert main("--force", cfg={"workday_tier1_every_run": True}) == ["airbus_ds", "salesforce", "gh"]
    assert main("--force") == ["salesforce", "gh"]  # flag off: back in its own group (2)
    # no workday_groups key (munich): no rotation at all
    with patch.dict(se.FEEDS["europe_tech"]):
        del se.FEEDS["europe_tech"]["workday_groups"]
        assert main("--force") == ["leonardo", "airbus_ds", "salesforce", "gh"]
    # --dry-run fetches only the due group and names it; reads run_log, writes nothing
    out = io.StringIO()
    n = session.query(RunLog).count()
    with self_log() as log, contextlib.redirect_stdout(out):
        due = main("--feed", "europe_tech", "--dry-run")
    assert due == ["leonardo", "gh"] and "Workday group 0/3 due: leonardo" in log.getvalue(), (due, log.getvalue())
    assert session.query(RunLog).count() == n
    session.close()


def cooldown() -> None:
    """T25: per-host request/429 counters per run; a host with > half 429s in 2 runs in a row is skipped once."""
    session = SessionLocal()
    session.query(RunLog).delete()
    session.query(RunHostStats).delete()
    session.commit()
    calls, fail, reports = [], set(), []

    def scraper(company, host=None, traffic=None):
        def run(self):
            calls.append(company)
            if traffic:  # what scrapers.http records for one request + its retries
                http._local.host = traffic[0]
                http._count(requests=traffic[1], http_429=traffic[2], retry_after_s=traffic[3])
            if company in fail:
                raise RuntimeError("429 Too Many Requests")
            return [JobPosting(company, "1", "Software Intern", "London, UK", None)]
        return type("S", (), {"company": company, "ats": "x", "ids": {"host": host} if host else {}, "run": run})()
    eu = [scraper("a", traffic=("bad.test", 4, 3, 7)), scraper("b", traffic=("ok.test", 2, 0, 0)),
          scraper("c", host="jobs.bad.test")]  # c has no traffic logged yet, but its host is bad.test
    munich_a = scraper("a")

    def main():
        calls.clear()
        with patch.dict(se.FEED_SCRAPERS, {"munich": [munich_a], "europe_tech": eu}), \
                patch.object(sys, "argv", ["x", "--force"]), patch.object(se, "deliver_pending", lambda *a, **k: 0), \
                patch.object(se, "notify_health_summary", reports.append):
            se.main()
        session.expire_all()
        return calls[:]

    assert main() == ["a", "a", "b", "c"]
    stats = {(r.host, r.companies): (r.requests, r.http_429, r.http_5xx, r.retry_after_s, r.cooled_down)
             for r in session.query(RunHostStats).filter_by(feed="europe_tech")}
    assert stats == {("bad.test", "a"): (4, 3, 0, 7, 0), ("ok.test", "b"): (2, 0, 0, 0, 0)}, stats
    assert not session.query(RunHostStats).filter_by(feed="munich").count()
    fail.add("a")  # a failing run still counts its requests
    assert main() == ["a", "a", "b", "c"] and not reports[-1].cooled
    a = session.get(ScraperHealth, "europe_tech:a")
    assert a.consecutive_failures == 1
    # 2 runs in a row with 3/4 429s: bad.test is skipped this run, for a (history) and c (its host)
    assert main() == ["a", "b"], "munich's a still runs"
    assert reports[-1].cooled == [("europe_tech", "bad.test", ["a", "c"])]
    a = session.get(ScraperHealth, "europe_tech:a")
    assert a.consecutive_failures == 1 and a.last_incomplete.startswith("skipped: bad.test cool-down"), a.last_incomplete
    assert session.get(ScraperHealth, "a").last_incomplete is None
    assert _rows(session, "europe_tech", "a")["1"].missed_runs == 0
    row = session.query(RunHostStats).filter_by(host="bad.test").order_by(RunHostStats.id.desc()).first()
    assert (row.requests, row.cooled_down, row.companies) == (0, 1, "a,c")
    with patch.object(telegram, "_send") as send:
        assert telegram.notify_health_summary(reports[-1])
    assert "Host cool-down" in send.call_args[0][0] and "europe_tech/bad.test — a, c" in send.call_args[0][0]
    # released the run after, even though it 429s again
    assert main() == ["a", "a", "b", "c"] and not reports[-1].cooled
    session.close()


@contextlib.contextmanager
def self_log():
    import logging
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    se.logger.addHandler(handler)
    try:
        yield buf
    finally:
        se.logger.removeHandler(handler)


def demo() -> None:
    acme, _ = loader()
    policy()
    end_to_end(acme)
    munich_unchanged()
    dry_run(acme)
    message_format()
    flood_digest()
    schedule()
    incremental()
    incremental_seen()
    rotation()
    cooldown()
    print("ok")


if __name__ == "__main__":
    demo()
