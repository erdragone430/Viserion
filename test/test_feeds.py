"""ponytail check: run with `python -m test.test_feeds` from the repo root.

Feed routing: each feed posts only to its own chat, an unset Europe chat
means store-but-don't-notify, health alerts prefer the admin chat, HTML is
escaped, and clear_chat only ever touches the selected feed's chat.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
os.environ["TELEGRAM_CHAT_ID"] = "111"
os.environ.pop("TELEGRAM_CHAT_ID_EUROPE", None)
os.environ.pop("TELEGRAM_THREAD_ID_EUROPE", None)
os.environ.pop("TELEGRAM_ADMIN_CHAT_ID", None)

import scheduler_entrypoint as se
from db.models import JobPostingRow, ScraperHealth, SentTelegramMessage
from db.session import SessionLocal, init_db
from notifier import clear_chat, telegram
from scrapers.base import JobPosting


class FakeResp:
    def __init__(self, status_code=200, message_id=1):
        self.status_code = status_code
        self.ok = status_code < 300
        self.text = "x"
        self._mid = message_id

    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True, "result": {"message_id": self._mid}}


def _capture():
    sent = []
    return sent, patch("notifier.telegram.requests.post",
                       side_effect=lambda url, json, timeout: sent.append(json) or FakeResp(message_id=len(sent)))


JOB = JobPosting(company="acme", external_id="1", title="R&D <Intern>", location="Munich", url="https://x/?a=1&b=2")


def demo() -> None:
    init_db()

    # Munich -> TELEGRAM_CHAT_ID, escaped, same layout as before
    sent, p = _capture()
    with p:
        telegram.notify_new_job(JOB)
    assert [m["chat_id"] for m in sent] == ["111"]
    assert sent[0]["text"] == ("🆕 <b>New job — acme</b>\nR&amp;D &lt;Intern&gt;\n📍 Munich\nhttps://x/?a=1&amp;b=2"), sent[0]["text"]
    assert "message_thread_id" not in sent[0]

    # Europe with no chat configured -> no send at all
    sent, p = _capture()
    with p:
        telegram.notify_new_job(JOB, "europe_tech")
    assert sent == [], "unset TELEGRAM_CHAT_ID_EUROPE must not notify"

    # Europe configured (+ forum topic) -> only the Europe chat
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"
    os.environ["TELEGRAM_THREAD_ID_EUROPE"] = "7"
    sent, p = _capture()
    with p:
        telegram.notify_new_job(JOB, "europe_tech")
    assert [(m["chat_id"], m["message_thread_id"]) for m in sent] == [("222", 7)]

    # health alert: Munich chat by default, admin chat when set
    sent, p = _capture()
    with p:
        telegram.notify_scraper_health("acme", 3, "<Response [500]>")
        os.environ["TELEGRAM_ADMIN_CHAT_ID"] = "999"
        telegram.notify_scraper_health("acme", 3, "boom")
    assert [m["chat_id"] for m in sent] == ["111", "999"]
    assert "&lt;Response [500]&gt;" in sent[0]["text"]

    # clear_chat only deletes the selected feed's chat
    os.environ.pop("TELEGRAM_THREAD_ID_EUROPE")
    session = SessionLocal()
    session.query(SentTelegramMessage).delete()
    session.add_all([SentTelegramMessage(chat_id="111", message_id=1), SentTelegramMessage(chat_id="222", message_id=2)])
    session.commit()
    deleted = []
    with patch("notifier.clear_chat.requests.post",
               side_effect=lambda url, json, timeout: deleted.append(json["chat_id"]) or FakeResp()):
        clear_chat.main(["--feed", "europe_tech"])
    assert deleted == ["222"]
    assert [r.chat_id for r in session.query(SentTelegramMessage).all()] == ["111"]

    # two feeds in one group: separated by forum topic, refused when indistinguishable
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "111"
    os.environ["TELEGRAM_THREAD_ID_EUROPE"] = "7"
    session.add(SentTelegramMessage(chat_id="111", thread_id="7", message_id=3))
    session.commit()
    deleted.clear()
    with patch("notifier.clear_chat.requests.post",
               side_effect=lambda url, json, timeout: deleted.append(json["message_id"]) or FakeResp()):
        clear_chat.main(["--feed", "europe_tech"])
    assert deleted == [3], "only the Europe topic's message may be deleted"
    os.environ.pop("TELEGRAM_THREAD_ID_EUROPE")
    try:
        clear_chat.main(["--feed", "munich"])
        raise AssertionError("same chat + same topic must refuse to clear")
    except SystemExit:
        pass
    assert session.query(SentTelegramMessage).count() == 1
    session.close()

    pipeline()
    print("ok")


class FakeScraper:
    def __init__(self, company, postings=None, error=None):
        self.company, self.postings, self.error = company, postings or [], error

    def run(self):
        if self.error:
            raise self.error
        return self.postings


def _job(i, company="acme", url=None):
    return JobPosting(company=company, external_id=str(i), title=f"Software Intern {i}", location="Munich", url=url)


def _rows(session, feed, company="acme"):
    session.expire_all()
    return {r.external_id: r for r in session.query(JobPostingRow).filter_by(feed=feed, company=company)}


def pipeline() -> None:
    """run_scraper per feed: dedup, auto-seed marker, delivery queue, skip_if_notified_in."""
    telegram.MIN_INTERVAL_S = 0
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"
    session = SessionLocal()
    notify = patch.object(se, "notify_new_job", return_value=True)

    def run_eu(scraper):
        # what main() does for europe_tech: scrape, then deliver the feed once (flood_digest_over)
        se.run_scraper(session, scraper, feed="europe_tech")
        se.deliver_pending(session, "europe_tech")

    def notified_ids(mock):
        return [(c.args[0].external_id, c.args[1]) for c in mock.call_args_list]

    # Munich: no auto-seed, notifies on first sight exactly as before -> sent
    with notify as m:
        se.run_scraper(session, FakeScraper("acme", [_job(1), _job(2, url="https://acme/2")]))
    assert notified_ids(m) == [("1", "munich"), ("2", "munich")]
    assert {k: r.notify_status for k, r in _rows(session, "munich").items()} == {"1": "sent", "2": "sent"}
    assert all(r.notified_at for r in _rows(session, "munich").values())

    # Europe first successful fetch with 0 kept jobs: still marks seeded_at, sends nothing
    with notify as m:
        run_eu(FakeScraper("acme", []))
    assert m.call_count == 0
    health = session.get(ScraperHealth, "europe_tech:acme")
    assert health.seeded_at is not None and health.feed == "europe_tech"
    assert session.get(ScraperHealth, "acme").feed == "munich", "munich health key unchanged"

    # ...so its first real posting afterwards IS notified (zero-rows heuristic would have swallowed it).
    # job 1 is already sent in Munich -> own Europe row, suppressed; "2b" matches Munich's job 2 by URL
    jobs = [_job(1), _job("2b", url="https://acme/2"), _job(3)]
    with notify as m:
        run_eu(FakeScraper("acme", jobs))
    assert notified_ids(m) == [("3", "europe_tech")], notified_ids(m)
    assert {k: r.notify_status for k, r in _rows(session, "europe_tech").items()} == \
        {"1": "suppressed", "2b": "suppressed", "3": "sent"}

    # a company never fetched before (seeded_at NULL) auto-seeds silently, even with jobs
    with notify as m:
        run_eu(FakeScraper("newco", [_job(1, "newco")]))
    assert m.call_count == 0 and _rows(session, "europe_tech", "newco")["1"].notify_status == "seeded"

    # --- delivery queue -------------------------------------------------------------
    # chat unset: stored as pending, nothing sent, nothing lost
    os.environ.pop("TELEGRAM_CHAT_ID_EUROPE")
    with notify as m:
        run_eu(FakeScraper("acme", jobs + [_job(4)]))
    assert m.call_count == 0 and _rows(session, "europe_tech")["4"].notify_status == "pending"

    # Telegram failing (e.g. 429s exhausted): stays pending, no notified_at
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"
    with patch.object(se, "notify_new_job", side_effect=RuntimeError("429 retries exhausted")):
        se.deliver_pending(session, "europe_tech")
    assert (_rows(session, "europe_tech")["4"].notify_status, _rows(session, "europe_tech")["4"].notified_at) == ("pending", None)

    # next run retries the queue (main: before scraping and after the feed's scrapers)
    with notify as m:
        run_eu(FakeScraper("acme", jobs + [_job(4)]))
    assert notified_ids(m) == [("4", "europe_tech")]
    assert _rows(session, "europe_tech")["4"].notify_status == "sent" and _rows(session, "europe_tech")["4"].notified_at

    # pending > 7 days -> one digest (marked sent only after it went out), fresh ones individually
    for i in (5, 6):
        session.add(JobPostingRow(feed="europe_tech", company="acme", external_id=str(i), title=f"Old & {i}",
                                  url=f"https://acme/{i}", notify_status="pending",
                                  first_seen_at=datetime(2026, 1, 1)))
    session.add(JobPostingRow(feed="europe_tech", company="acme", external_id="7", title="Fresh",
                              notify_status="pending", first_seen_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    session.commit()
    sent, p = _capture()
    with p:
        assert se.deliver_pending(session, "europe_tech") == 3
    assert len(sent) == 2, [m["text"] for m in sent]
    assert sent[0]["text"].startswith("🗂 <b>2 older postings</b>") and "Old &amp; 5" in sent[0]["text"] and "Old &amp; 6" in sent[0]["text"]
    assert "Fresh" in sent[1]["text"]
    assert {r.notify_status for k, r in _rows(session, "europe_tech").items() if k in "567"} == {"sent"}

    deactivation(session, notify)
    poison(session)
    session.close()


class TgError(Exception):
    """Shaped like requests.HTTPError: .response with status_code + Telegram's JSON description."""
    def __init__(self, status, description):
        super().__init__(f"{status} {description}")
        self.response = type("R", (), {"status_code": status, "json": lambda _self: {"description": description}})()


def poison(session) -> None:
    """A message Telegram rejects for itself must not block the ones behind it."""
    for i in ("p", "g1", "g2"):
        session.add(JobPostingRow(feed="europe_tech", company="tg", external_id=i, title=f"T {i}",
                                  notify_status="pending", first_seen_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    session.commit()

    def fake_notify(row, feed):
        if row.external_id == "p":
            raise TgError(400, "Bad Request: can't parse entities: Unsupported start tag")
        return True

    report = se.RunReport()
    for _ in range(3):  # three runs
        with patch.object(se, "notify_new_job", side_effect=fake_notify):
            se.deliver_pending(session, "europe_tech", "tg", report)
    rows = _rows(session, "europe_tech", "tg")
    assert (rows["g1"].notify_status, rows["g2"].notify_status) == ("sent", "sent"), "good rows behind the poison row go out"
    assert (rows["p"].notify_status, rows["p"].send_attempts) == ("failed", 3)
    assert "can't parse entities" in rows["p"].send_error
    assert report.failed_notifications == [("europe_tech", "tg", "T p", rows["p"].send_error)]

    # chat-level 4xx (bot kicked / chat not found) and 429/5xx: stop + stay pending, never count as poison
    session.add(JobPostingRow(feed="europe_tech", company="tg", external_id="k", title="T k", notify_status="pending"))
    session.commit()
    for exc in (TgError(403, "Forbidden: bot was kicked from the group chat"), TgError(400, "Bad Request: chat not found"),
                TgError(429, "Too Many Requests: retry after 5"), TgError(502, "Bad Gateway"), ConnectionError("reset")):
        with patch.object(se, "notify_new_job", side_effect=exc):
            se.deliver_pending(session, "europe_tech", "tg")
    k = _rows(session, "europe_tech", "tg")["k"]
    assert (k.notify_status, k.send_attempts) == ("pending", 0)

    # the summary message itself
    sent, p = _capture()
    with p:
        assert telegram.notify_health_summary(report)
        assert not telegram.notify_health_summary(se.RunReport()), "nothing to report -> no message"
    assert len(sent) == 1 and "Undeliverable" in sent[0]["text"] and "T p" in sent[0]["text"]


def deactivation(session, notify) -> None:
    """Only successful, plausible runs count toward missed_runs; munich rows untouched by Europe."""
    ten = [_job(i, "gd") for i in range(10)]
    s = lambda postings: se.run_scraper(session, FakeScraper("gd", postings), feed="europe_tech")
    missed = lambda: {k: (r.missed_runs, r.is_active) for k, r in _rows(session, "europe_tech", "gd").items()}
    report = se.RunReport()
    with notify:
        s(ten)                      # auto-seed
        s(ten[:9])                  # job 9 missing: 1
        for _ in range(5):          # failures never count
            se.run_scraper(session, FakeScraper("gd", error=RuntimeError("down")), feed="europe_tech", report=report)
        assert [(k, n) for k, _, _, n in report.broken] == [("europe_tech:gd", 3)], "reported once, at the threshold"
        se.run_scraper(session, FakeScraper("gd", []), feed="europe_tech", report=report)  # 0 jobs: guard
        assert report.recovered == ["europe_tech:gd"]
        s(ten[:2])                  # 9 -> 2 is a >50% drop: guard (job 2..9 untouched)
        s(ten[:2])                  # 2 -> 2: counts again -> job 9: 2, jobs 2..8: 1
    assert missed()["9"] == (2, True) and missed()["5"] == (1, True), missed()

    capped = FakeScraper("gd", ten[:2])
    capped.page_cap_hit = True
    with notify:
        se.run_scraper(session, capped, feed="europe_tech")  # page cap: guard
    assert missed()["9"] == (2, True)
    with notify:
        s(ten[:2])                  # job 9 hits 3 -> inactive
    assert missed()["9"] == (3, False) and missed()["1"] == (0, True)
    with notify as m:
        s(ten)                      # reappears: reactivated, not re-notified
    assert missed()["9"] == (0, True) and m.call_count == 0
    assert all(r.is_active for r in _rows(session, "munich").values()), "Europe runs never touch Munich rows"


if __name__ == "__main__":
    demo()
