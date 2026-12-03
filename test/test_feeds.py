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

from db.models import SentTelegramMessage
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

    # two feeds in one group (topics) -> refuse instead of wiping both
    os.environ["TELEGRAM_CHAT_ID_EUROPE"] = "111"
    try:
        clear_chat.main(["--feed", "munich"])
        raise AssertionError("shared chat must refuse to clear")
    except SystemExit:
        pass
    assert session.query(SentTelegramMessage).count() == 1
    session.close()
    print("ok")


if __name__ == "__main__":
    demo()
