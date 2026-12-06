"""ponytail check: run with `python -m test.test_watch` from the repo root (no network).

Page watchers (scrapers.watch + scheduler_entrypoint.run_watchers): normalisation stability, selector,
robots, registry loading, seed, change with/without relevant lines, queue kept on a failed send,
interval gate, failure health.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp(prefix="viserion-watch-")
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["EUROPE_REGISTRY_PATH"] = f"{TMP}/missing.json"
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"

import scheduler_entrypoint as se
from db.models import PageWatch, ScraperHealth
from db.session import SessionLocal, init_db
from scrapers import watch
from targets.europe_registry import load_scrapers, load_watchers

PAGE = """<html><head><title>Careers</title><style>p{{}}</style></head><body>
<nav>Home   About</nav><script>var t = {ts};</script>
<main id="jobs"><h2>Programmes</h2>
  <p>Our   offices</p>{extra}
</main><footer>© 2026 Cookie settings</footer></body></html>"""


class Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _serve(pages: dict, robots="User-agent: *\nDisallow: /private\n"):
    """watch.session() answering from `pages` (url -> html or status); robots.txt for every host."""
    calls = []

    def get(url, **kw):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return Resp(robots) if isinstance(robots, str) else Resp("", robots)
        page = pages[url]
        return Resp("", page) if isinstance(page, int) else Resp(page)
    watch._robots.clear()
    return patch.object(watch, "session", lambda: type("S", (), {"get": lambda self, url, **kw: get(url)})()), calls


def normalisation() -> None:
    a = watch.normalise(PAGE.format(ts=1, extra=""))
    b = watch.normalise(PAGE.format(ts=2, extra="").replace("\n", "\n\n   "))
    assert a == b == ["Home About", "Programmes", "Our offices", "© 2026 Cookie settings"], a
    assert watch.digest(a) == watch.digest(b), "script/whitespace changes don't change the hash"
    assert watch.normalise(PAGE.format(ts=1, extra=""), "#jobs") == ["Programmes", "Our offices"]
    try:
        watch.normalise(PAGE, "#nope")
        raise AssertionError("a selector matching nothing must raise")
    except ValueError:
        pass
    assert watch.added_lines(["a", "b"], ["b", "c", "a", "c"]) == ["c"]
    assert watch.relevant("Summer Internship 2027 applications open")
    assert watch.relevant("Graduate programme")
    assert watch.relevant("Software Engineer")
    assert not watch.relevant("© 2027 Cookie settings") and not watch.relevant("Updated 3 December")


def robots() -> None:
    srv, calls = _serve({"https://a.test/x": PAGE})
    with srv:
        assert watch.robots_allowed("https://a.test/x") and not watch.robots_allowed("https://a.test/private/y")
        assert calls == ["https://a.test/robots.txt"], "robots.txt fetched once per host"
        try:
            watch.fetch_lines("https://a.test/private/y")
            raise AssertionError("disallowed URL must not be fetched")
        except PermissionError:
            pass
    for status, allowed in ((404, True), (403, False)):
        srv, _ = _serve({}, robots=status)
        with srv:
            assert watch.robots_allowed("https://b.test/x") is allowed, status


def registry() -> None:
    reg = {"companies": [
        {"slug": "cedar", "name": "Cedar", "ats": "watch", "status": "verified", "ids": {"urls": ["https://c.test/about"]}},
        {"slug": "draft", "ats": "watch", "status": "unverified", "ids": {"urls": ["https://d.test/"]}},
        {"slug": "js", "ats": "greenhouse", "status": "verified", "ids": {"board_token": "js"},
         "watch": {"urls": ["https://js.test/programs"], "selector": "main"}},
        {"slug": "blk", "ats": "custom", "status": "blocked", "watch": {"urls": ["https://b.test/"]}},
    ]}
    path = Path(TMP, "europe_tech.json")
    path.write_text(json.dumps(reg))
    assert load_watchers(path) == [
        {"company": "cedar", "name": "Cedar", "urls": ["https://c.test/about"], "selector": None},
        {"company": "js", "name": "js", "urls": ["https://js.test/programs"], "selector": "main"}]
    assert [s.company for s in load_scrapers(path)] == ["js"], "watch is not an ATS adapter"
    assert load_watchers(Path(TMP, "missing.json")) == []


def scheduler() -> None:
    init_db()
    url = "https://c.test/about"
    se.WATCHERS = [{"company": "cedar", "name": "Cedar <DB>", "urls": [url], "selector": "#jobs"}]
    session = SessionLocal()
    sent = []
    send = patch.object(se, "send_to_feed", side_effect=lambda text, feed: sent.append((feed, text)) or True)

    def run(html, **kw):
        srv, _ = _serve({url: html})
        with srv, send:
            se.run_watchers(session, se.RunReport(), **kw)
        session.expire_all()
        return session.get(PageWatch, ("cedar", url))

    # first fetch seeds silently
    state = run(PAGE.format(ts=1, extra=""))
    assert state.content == "Programmes\nOur offices" and state.pending_lines is None and not sent
    h = session.get(ScraperHealth, "europe_tech:watch:cedar")
    assert (h.ats, h.feed, h.consecutive_failures) == ("watch", "europe_tech", 0) and h.seeded_at and h.last_success_at

    # within the interval: not fetched at all (a changed page would otherwise be seen)
    srv, calls = _serve({url: PAGE.format(ts=1, extra="<p>Internship 2027</p>")})
    with srv, send:
        se.run_watchers(session, se.RunReport())
    assert calls == [] and not sent

    # changed, but nothing relevant: stored, no message
    state = run(PAGE.format(ts=2, extra="<p>Updated 3 December</p>"), force=True)
    assert "Updated 3 December" in state.content and state.changed_at and state.pending_lines is None and not sent

    # relevant added lines: one message, queue cleared once Telegram confirms
    state = run(PAGE.format(ts=3, extra="<p>Summer Internship 2027 &amp; more</p><p>Cookie banner v2</p>"), force=True)
    assert state.pending_lines is None and len(sent) == 1, sent
    assert sent[0] == ("europe_tech", "👀 <b>Cedar &lt;DB&gt;</b> — careers page changed\n"
                                      "• Summer Internship 2027 &amp; more\nhttps://c.test/about"), sent[0]

    # a failing send keeps the lines queued; the next run sends old + new hits together
    sent.clear()
    srv, _ = _serve({url: PAGE.format(ts=4, extra="<p>Graduate Programme</p>")})
    with srv, patch.object(se, "send_to_feed", side_effect=ConnectionError("down")):
        se.run_watchers(session, se.RunReport(), force=True)
    session.expire_all()
    assert session.get(PageWatch, ("cedar", url)).pending_lines == "Graduate Programme"
    state = run(PAGE.format(ts=5, extra="<p>Graduate Programme</p><p>Software Engineering Intern</p>"), force=True)
    assert state.pending_lines is None and sent[0][1].split("\n")[1:3] == ["• Graduate Programme",
                                                                         "• Software Engineering Intern"], sent

    # seed mode stores the change, never queues it
    sent.clear()
    state = run(PAGE.format(ts=6, extra="<p>Working Student Data</p>"), force=True, seed_mode=True)
    assert state.pending_lines is None and "Working Student Data" in state.content and not sent

    # a failing page counts toward the health alert and keeps the stored state; the interval doesn't
    # hold back a watcher whose last run failed
    report = se.RunReport()
    for _ in range(se.FAILURE_ALERT_THRESHOLD):
        session.get(ScraperHealth, "europe_tech:watch:cedar").last_success_at = (
            datetime.now(timezone.utc) - timedelta(days=2))
        srv, _ = _serve({url: 503})
        with srv, send:
            se.run_watchers(session, report)
    session.expire_all()
    h = session.get(ScraperHealth, "europe_tech:watch:cedar")
    assert h.consecutive_failures == se.FAILURE_ALERT_THRESHOLD and "HTTP 503" in h.last_error
    assert [b[:2] for b in report.broken] == [("europe_tech:watch:cedar", "watch")], report.broken
    assert "Working Student Data" in session.get(PageWatch, ("cedar", url)).content and not sent
    report = se.RunReport()
    run(PAGE.format(ts=7, extra="<p>Working Student Data</p>"), force=True)
    session.expire_all()
    assert session.get(ScraperHealth, "europe_tech:watch:cedar").consecutive_failures == 0
    session.close()


def dry_run() -> None:
    import contextlib
    import io
    import sys
    url = "https://c.test/about"
    se.WATCHERS = [{"company": "cedar", "name": "Cedar", "urls": [url], "selector": None}]
    srv, _ = _serve({url: PAGE.format(ts=1, extra="<p>Graduate Programme</p>")})
    out = io.StringIO()
    with srv, contextlib.redirect_stdout(out), patch.object(sys, "argv", ["x", "--dry-run", "--company", "cedar"]):
        se.main()  # --company finds the watcher even with no scraper of that slug
    assert out.getvalue() == f"watch\tcedar\t{url}\t5 lines\t1 relevant\tGraduate Programme\n", out.getvalue()


def demo() -> None:
    normalisation()
    robots()
    registry()
    scheduler()
    dry_run()
    print("ok")


if __name__ == "__main__":
    demo()
