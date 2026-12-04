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
from db.models import JobPostingRow, ScraperHealth
from db.session import SessionLocal, init_db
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
        {"slug": "tt", "ats": "teamtailor", "ids": {"x": 1}, "status": "verified"},  # no adapter (yet)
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
    assert session.get(ScraperHealth, "europe_tech:acme").last_job_count == 1, "count after the policy filter"

    later = backlog + [(3, "Quant Trading Intern 2027", "London, UK"), (4, "Head of Trading", "London"),
                       (5, "Operations Analyst", "Dublin"), (6, "Graduate Software Engineer", "Austin, TX"),
                       (7, "Junior Developer", "Paris, France")]
    with _serve(_gh(*later)), notify as m:
        se.run_scraper(session, acme, feed="europe_tech")
    assert [c.args[0].external_id for c in m.call_args_list] == ["3", "7"]
    rows = _rows(session, "europe_tech", "acme")
    assert {k: (r.notify_status, r.seniority, r.priority) for k, r in rows.items()} == {
        "1": ("seeded", "intern", 1), "3": ("sent", "intern", 1),
        "5": ("suppressed", "unknown", 1), "7": ("sent", "junior", 2)}, rows
    assert session.get(ScraperHealth, "europe_tech:acme").last_job_count == 4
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


def demo() -> None:
    acme, _ = loader()
    policy()
    end_to_end(acme)
    munich_unchanged()
    dry_run(acme)
    print("ok")


if __name__ == "__main__":
    demo()
