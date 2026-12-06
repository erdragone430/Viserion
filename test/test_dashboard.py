"""ponytail check: run with `python -m test.test_dashboard` from the repo root (no network).

Runs dashboard/dashboard.py headless (streamlit AppTest) on a temp SQLite DB with both feeds:
Munich stays the default view with only its rows, europe_tech gets its filters and health row
(seeded_at, incomplete last run).
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime

TMP = tempfile.mkdtemp(prefix="viserion-dash-")
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"

from streamlit.testing.v1 import AppTest

from db.models import JobPostingRow, PageWatch, RunHostStats, ScraperHealth
from db.session import SessionLocal, init_db

NOW = datetime(2026, 12, 1, 10, 0)


def _seed() -> None:
    init_db()
    with SessionLocal() as s:
        s.add_all([
            JobPostingRow(feed="munich", company="acme", external_id="m1", title="Werkstudent Software",
                          location="Munich", notify_status="sent", first_seen_at=NOW),
            JobPostingRow(feed="europe_tech", company="bank", external_id="e1", title="Summer Analyst",
                          notify_status="pending", seniority="intern", role_family="finance_business", country="GB", category="banking",
                          tier=1, first_seen_at=NOW),
            JobPostingRow(feed="europe_tech", company="chips", external_id="e2", title="Graduate Engineer",
                          notify_status="pending", seniority="graduate", role_family="engineering", country="DE,NL", category="semis",
                          tier=2, first_seen_at=NOW),
            ScraperHealth(company="acme", feed="munich", consecutive_failures=0, last_success_at=NOW),
            ScraperHealth(company="europe_tech:bank", feed="europe_tech", ats="workday", consecutive_failures=0,
                          seeded_at=NOW, last_job_count=1, last_incomplete="page cap hit, listing incomplete"),
            ScraperHealth(company="europe_tech:chips", feed="europe_tech", ats="greenhouse", consecutive_failures=3,
                          last_error="boom"),
            RunHostStats(started_at=datetime.now(), feed="europe_tech", host="myworkdayjobs.com", companies="bank",
                         requests=10, http_429=6, http_5xx=1, retry_after_s=0),
            RunHostStats(started_at=datetime.now(), feed="europe_tech", host="myworkdayjobs.com", companies="bank",
                         cooled_down=1),
            PageWatch(company="cedar", url="https://c.test/about", content_hash="h", content="x", checked_at=NOW,
                      changed_at=NOW, pending_lines="Internship"),
        ])
        s.commit()


def _shown(at) -> set[str]:
    return set(at.dataframe[0].value["title"])


def demo() -> None:
    _seed()
    at = AppTest.from_file("../dashboard/dashboard.py", default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    # Munich: default, only its rows, its health row only, no europe filters
    assert at.segmented_control(key="feed").value == "munich"
    assert at.checkbox(key="show_all_dates").set_value(True).run() and not at.exception
    assert _shown(at) == {"Werkstudent Software"}, _shown(at)
    assert [m.label for m in at.multiselect] == ["Company"]
    assert list(at.dataframe[1].value["company"]) == ["acme"]
    assert len(at.dataframe) == 2, "no host stats for munich -> no table"

    at.segmented_control(key="feed").set_value("europe_tech").run()
    assert not at.exception, at.exception
    assert _shown(at) == {"Summer Analyst", "Graduate Engineer"}, _shown(at)
    labels = [m.label for m in at.multiselect]
    assert labels == ["Company", "Seniority", "Role family", "Country", "Category", "Tier"], labels
    family = at.multiselect[2]
    assert family.options == ["engineering", "finance_business"], family.options
    family.set_value(["engineering"]).run()
    assert _shown(at) == {"Graduate Engineer"}, _shown(at)
    family.set_value([]).run()
    country = at.multiselect[3]
    assert set(country.options) == {"DE", "GB", "NL"}, country.options
    country.set_value(["NL"]).run()  # multi-country posting matches on any of its countries
    assert _shown(at) == {"Graduate Engineer"}, _shown(at)
    country.set_value([]).run()
    at.multiselect[5].set_value([1]).run()
    assert _shown(at) == {"Summer Analyst"}, _shown(at)

    health = at.dataframe[1].value
    assert list(health["company"]) == ["europe_tech:chips", "europe_tech:bank"], list(health["company"])
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Failing"] == "1" and metrics["Incomplete last run"] == "1" and metrics["Not seeded yet"] == "1", metrics
    watchers = at.dataframe[2].value
    assert watchers[["company", "url", "queued"]].values.tolist() == [["cedar", "https://c.test/about", 1]], watchers
    hosts = at.dataframe[3].value
    assert hosts[["host", "runs", "requests", "http_429", "cool_downs"]].values.tolist() == [["myworkdayjobs.com", 2, 10, 6, 1]], hosts
    print("ok")


if __name__ == "__main__":
    demo()
