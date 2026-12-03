import logging
import os
from html import escape

import requests

from config.feeds import FEEDS

logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

_warned_unrouted: set[str] = set()


def feed_destination(feed: str) -> tuple[str, str | None] | None:
    """(chat_id, thread_id) for a feed, or None (logged once per run) if its chat env var is unset."""
    cfg = FEEDS[feed]
    chat_id = os.environ.get(cfg["chat_env"])
    if not chat_id:
        if feed not in _warned_unrouted:
            _warned_unrouted.add(feed)
            logger.warning("%s unset: feed %r stores jobs but sends no notifications", cfg["chat_env"], feed)
        return None
    thread_id = os.environ.get(cfg["thread_env"]) if cfg["thread_env"] else None
    return chat_id, thread_id or None


def _send(text: str, chat_id: str | None = None, thread_id: str | None = None) -> None:
    chat_id = chat_id or CHAT_ID
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if thread_id:
        payload["message_thread_id"] = int(thread_id)
    resp = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload, timeout=10)
    resp.raise_for_status()
    message_id = resp.json()["result"]["message_id"]

    # local import: avoids a DB/session dependency for callers that only send
    from db.models import SentTelegramMessage
    from db.session import SessionLocal
    session = SessionLocal()
    try:
        session.add(SentTelegramMessage(chat_id=str(chat_id), thread_id=thread_id, message_id=message_id))
        session.commit()
    except Exception:
        logger.exception("failed to persist SentTelegramMessage (alert was sent)")
    finally:
        session.close()


def notify_new_job(posting, feed: str = "munich") -> bool:
    """True if a message was sent (False = feed has no chat configured)."""
    dest = feed_destination(feed)
    if dest is None:
        return False
    # HTML parse mode: an unescaped '&' or '<' in a title makes Telegram 400 the whole message
    lines = [f"🆕 <b>New job — {escape(posting.company, quote=False)}</b>", escape(posting.title, quote=False)]
    if posting.location:
        lines.append(f"📍 {escape(posting.location, quote=False)}")
    if posting.url:
        lines.append(escape(posting.url, quote=False))
    _send("\n".join(lines), *dest)
    return True


def notify_scraper_health(company: str, consecutive_failures: int, last_error: str) -> None:
    # admin chat if configured, else the Munich chat (pre-feed behaviour)
    _send(
        f"⚠️ <b>SCRAPER HEALTH ALERT</b>\n"
        f"{escape(company, quote=False)} has failed {consecutive_failures} times in a row — may be broken.\n"
        f"Last error: {escape(last_error, quote=False)}",
        os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or CHAT_ID,
    )
