import logging
import os
import time
from html import escape

import requests

from config.feeds import FEEDS

logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Telegram allows ~20 msgs/min into one group (1/s in a private chat), and the
# limit is per chat, so the gate is per chat_id: two feeds never slow each other.
# ponytail: single-threaded sends (fetching is what runs concurrently), so a dict
# of last-send times is the whole throttle; add a lock if sends ever go parallel.
MIN_INTERVAL_S = 3.1
MAX_429_RETRIES = 5
MAX_MESSAGE_CHARS = 4000  # Telegram hard limit is 4096; headroom for the chunk header
_last_sent: dict[str, float] = {}

_warned_unrouted: set[str] = set()


def feed_destination(feed: str) -> tuple[str, str | None] | None:
    """(chat_id, thread_id) for a feed, or None (logged once per run) if its chat env var is unset."""
    cfg = FEEDS[feed]
    chat_id = os.environ.get(cfg["chat_env"])
    if not chat_id:
        if feed not in _warned_unrouted:
            _warned_unrouted.add(feed)
            logger.warning("%s unset: feed %r queues notifications as pending, sends nothing", cfg["chat_env"], feed)
        return None
    thread_id = os.environ.get(cfg["thread_env"]) if cfg["thread_env"] else None
    return chat_id, thread_id or None


def _send(text: str, chat_id: str | None = None, thread_id: str | None = None) -> None:
    """Send one message; raises if Telegram doesn't confirm it (incl. 429 after MAX_429_RETRIES)."""
    chat_id = str(chat_id or CHAT_ID)
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if thread_id:
        payload["message_thread_id"] = int(thread_id)
    for attempt in range(MAX_429_RETRIES + 1):
        wait = _last_sent.get(chat_id, float("-inf")) + MIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        resp = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload, timeout=10)
        _last_sent[chat_id] = time.monotonic()
        if resp.status_code != 429 or attempt == MAX_429_RETRIES:
            break
        retry_after = (resp.json().get("parameters") or {}).get("retry_after", 5)
        logger.warning("telegram 429 for chat %s, retrying in %ss (%d/%d)", chat_id, retry_after, attempt + 1, MAX_429_RETRIES)
        time.sleep(retry_after)
    resp.raise_for_status()
    message_id = resp.json()["result"]["message_id"]

    # local import: avoids a DB/session dependency for callers that only send
    from db.models import SentTelegramMessage
    from db.session import SessionLocal
    session = SessionLocal()
    try:
        session.add(SentTelegramMessage(chat_id=chat_id, thread_id=thread_id, message_id=message_id))
        session.commit()
    except Exception:
        logger.exception("failed to persist SentTelegramMessage (alert was sent)")
    finally:
        session.close()


def send_to_feed(text: str, feed: str) -> bool:
    """True once Telegram confirmed delivery; False if the feed has no chat configured. Raises on send errors."""
    dest = feed_destination(feed)
    if dest is None:
        return False
    _send(text, *dest)
    return True


def _e(value) -> str:
    # HTML parse mode: an unescaped '&' or '<' makes Telegram 400 the whole message
    return escape(str(value), quote=False)


def notify_new_job(posting, feed: str = "munich") -> bool:
    """posting: a JobPosting or a JobPostingRow (same attribute names)."""
    lines = [f"🆕 <b>New job — {_e(posting.company)}</b>", _e(posting.title)]
    if posting.location:
        lines.append(f"📍 {_e(posting.location)}")
    if posting.url:
        lines.append(_e(posting.url))
    return send_to_feed("\n".join(lines), feed)


def digest_chunks(rows, header: str) -> list[tuple[str, list]]:
    """Group rows by company into messages under MAX_MESSAGE_CHARS: [(text, rows_in_that_message)]."""
    blocks: list[tuple[str, object]] = []
    for company in sorted({r.company for r in rows}):
        blocks.append((f"\n<b>{_e(company)}</b>", None))
        for r in (r for r in rows if r.company == company):
            line = f"• {_e(r.title)}" + (f" — {_e(r.location)}" if r.location else "")
            blocks.append((line + (f"\n  {_e(r.url)}" if r.url else ""), r))
    chunks, text, members = [], header, []
    for line, row in blocks:
        if len(text) + len(line) + 1 > MAX_MESSAGE_CHARS and members:
            chunks.append((text, members))
            text, members = f"{header} (cont.)", []
        text += "\n" + line[:MAX_MESSAGE_CHARS - len(header) - 20]
        if row is not None:
            members.append(row)
    if members:
        chunks.append((text, members))
    return chunks


def notify_scraper_health(company: str, consecutive_failures: int, last_error: str) -> None:
    # admin chat if configured, else the Munich chat (pre-feed behaviour)
    _send(
        f"⚠️ <b>SCRAPER HEALTH ALERT</b>\n"
        f"{_e(company)} has failed {consecutive_failures} times in a row — may be broken.\n"
        f"Last error: {_e(last_error)}",
        os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or CHAT_ID,
    )
