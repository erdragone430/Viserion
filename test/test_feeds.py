"""ponytail check: run with `python -m test.test_feeds` from the repo root.

Feed routing: each feed posts only to its own chat, an unset Europe chat
means store-but-don't-notify, health alerts prefer the admin chat, HTML is
escaped, and clear_chat only ever touches the selected feed's chat.
"""
from __future__ import annotations

import os
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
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
    return JobPosting(company=company, external_id=str(i), title=f"Job {i}", location="Munich", url=url)


def pipeline() -> None:
    """run_scraper per feed: dedup, auto-seed marker, skip_if_notified_in, deactivation."""
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "222"
    session = SessionLocal()
    notify = patch.object(se, "notify_new_job", return_value=True)

    def notified_ids(mock):
        return [(c.args[0].external_id, c.args[1]) for c in mock.call_args_list]

    # Munich: no auto-seed, notifies on first sight exactly as before
    with notify as m:
        se.run_scraper(session, FakeScraper("acme", [_job(1), _job(2, url="https://acme/2")]))
    assert notified_ids(m) == [("1", "munich"), ("2", "munich")]

    # Europe first successful fetch with 0 kept jobs: still marks seeded_at, sends nothing
    with notify as m:
        se.run_scraper(session, FakeScraper("acme", []), feed="europe_tech")
    assert m.call_count == 0
    health = session.get(ScraperHealth, "europe_tech:acme")
    assert health.seeded_at is not None and health.feed == "europe_tech"
    assert session.get(ScraperHealth, "acme").feed == "munich", "munich health key unchanged"

    # ...so its first real posting afterwards IS notified (zero-rows heuristic would have swallowed it)
    # job 1 is already in Munich -> stored for Europe (own row) but not re-notified; job 2 matches by URL
    jobs = [_job(1), _job("2b", url="https://acme/2"), _job(3)]
    with notify as m:
        se.run_scraper(session, FakeScraper("acme", jobs), feed="europe_tech")
    assert notified_ids(m) == [("3", "europe_tech")], notified_ids(m)
    rows = session.query(JobPostingRow).filter_by(feed="europe_tech").all()
    assert sorted(r.external_id for r in rows) == ["1", "2b", "3"], "per-feed dedup: Europe keeps its own rows"
    assert [r.external_id for r in rows if r.notified_at] == ["3"]

    # a company never fetched before (seeded_at NULL) auto-seeds silently, even with jobs
    with notify as m:
        se.run_scraper(session, FakeScraper("newco", [_job(1, "newco")]), feed="europe_tech")
    assert m.call_count == 0

    # deactivation: only successful runs count; a failed run changes nothing
    def row3():
        session.expire_all()
        return session.query(JobPostingRow).filter_by(feed="europe_tech", company="acme", external_id="3").one()
    with notify, patch.object(se, "notify_scraper_health") as alert:
        se.run_scraper(session, FakeScraper("acme", [_job(1)]), feed="europe_tech")
        se.run_scraper(session, FakeScraper("acme", [_job(1)]), feed="europe_tech")
        for _ in range(5):
            se.run_scraper(session, FakeScraper("acme", error=RuntimeError("down")), feed="europe_tech")
    assert alert.call_args_list[0].args[:2] == ("europe_tech:acme", 3)
    assert (row3().missed_runs, row3().is_active) == (2, True), (row3().missed_runs, row3().is_active)
    with notify:
        se.run_scraper(session, FakeScraper("acme", [_job(1)]), feed="europe_tech")
    assert (row3().missed_runs, row3().is_active) == (3, False)
    with notify as m:
        se.run_scraper(session, FakeScraper("acme", [_job(1), _job(3)]), feed="europe_tech")
    assert (row3().missed_runs, row3().is_active) == (0, True) and m.call_count == 0, "reappearing job: reactivated, not re-notified"
    munich_1 = session.query(JobPostingRow).filter_by(feed="munich", external_id="1").one()
    assert munich_1.is_active, "Europe runs never touch Munich rows"
    session.close()


if __name__ == "__main__":
    demo()
