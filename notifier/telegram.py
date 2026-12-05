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


# europe_tech seniority tags; junior is visibly lower priority (config/feeds.py "priority")
SENIORITY_TAGS = {"intern": "🎓 Internship", "working_student": "📚 Working student", "placement": "🏭 Placement",
                  "graduate": "🎓 Graduate", "junior": "▫️ Junior (lower priority)", "unknown": "❔ Unclassified"}


def _place(row) -> str:
    """'Munich, London (DE, GB)' from the classified columns, falling back to the raw location."""
    place = getattr(row, "city", None) or row.location or ""
    country = getattr(row, "country", None)
    return f"{place} ({country})" if place and country else place or country or ""


def format_europe_job(row) -> str:
    """europe_tech message for a JobPostingRow (classified columns may be None or, on a JobPosting, absent)."""
    tier, category, seniority = (getattr(row, k, None) for k in ("tier", "category", "seniority"))
    tag = " · ".join(_e(x) for x in (f"T{tier}" if tier else None, category) if x)
    lines = [f"🆕 <b>{_e(row.company)}</b>" + (f" [{tag}]" if tag else ""), _e(row.title)]
    if seniority in SENIORITY_TAGS:
        lines.append(SENIORITY_TAGS[seniority])
    where = _e(_place(row)) + (" · 🏠 Remote" if getattr(row, "remote", None) else "")
    if where:
        lines.append(f"📍 {where}")
    if getattr(row, "requires_clearance", None):
        lines.append("🔒 Security clearance required")
    if row.url:
        lines.append(_e(row.url))
    return "\n".join(lines)


def notify_new_job(posting, feed: str = "munich") -> bool:
    """posting: a JobPosting or a JobPostingRow (same attribute names); europe_tech needs a JobPostingRow."""
    if feed == "europe_tech":
        return send_to_feed(format_europe_job(posting), feed)
    lines = [f"🆕 <b>New job — {_e(posting.company)}</b>", _e(posting.title)]
    if posting.location:
        lines.append(f"📍 {_e(posting.location)}")
    if posting.url:
        lines.append(_e(posting.url))
    return send_to_feed("\n".join(lines), feed)


MAX_WATCH_LINES = 15


def format_page_change(name: str, url: str, lines: list[str]) -> str:
    """europe_tech message for a watched page (scrapers.watch): the relevant lines it gained."""
    more = len(lines) - MAX_WATCH_LINES
    return "\n".join([f"👀 <b>{_e(name)}</b> — careers page changed",
                      *(f"• {_e(line[:200])}" for line in lines[:MAX_WATCH_LINES]),
                      *([f"… and {more} more"] if more > 0 else []), _e(url)])


def _digest_line(r, feed: str) -> str:
    if feed == "europe_tech":
        tag = "▫️ " if getattr(r, "seniority", None) == "junior" else ""
        place = _place(r)
        return f"• {tag}{_e(r.title)}" + (f" — {_e(place)}" if place else "")
    return f"• {_e(r.title)}" + (f" — {_e(r.location)}" if r.location else "")


def digest_chunks(rows, header: str, feed: str = "munich") -> list[tuple[str, list]]:
    """Group rows by company into messages under MAX_MESSAGE_CHARS: [(text, rows_in_that_message)]."""
    blocks: list[tuple[str, object]] = []
    for company in sorted({r.company for r in rows}):
        blocks.append((f"\n<b>{_e(company)}</b>", None))
        for r in (r for r in rows if r.company == company):
            line = _digest_line(r, feed)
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


# Telegram answers some 4xx for the whole chat, not one message (bot removed, wrong chat/topic,
# bad token). Those must keep the queue pending - counting them per message would fail every job.
_CHAT_LEVEL_ERRORS = ("chat not found", "thread not found", "bot was kicked", "bot was blocked",
                      "not enough rights", "have no rights", "need administrator rights", "unauthorized",
                      "chat_write_forbidden", "group chat was upgraded")


def message_error(exc: Exception) -> str | None:
    """Telegram's reason if THIS message was rejected (non-retryable 4xx), else None (retry next run).

    None for 429 (retries already exhausted), 5xx, network errors and chat-level 4xx.
    """
    resp = getattr(exc, "response", None)
    if resp is None or not (400 <= resp.status_code < 500) or resp.status_code in (401, 404, 429):
        return None
    try:
        description = resp.json().get("description") or ""
    except Exception:
        description = getattr(resp, "text", "") or ""
    if any(marker in description.lower() for marker in _CHAT_LEVEL_ERRORS):
        return None
    return f"{resp.status_code}: {description or 'rejected'}"


def notify_health_summary(report) -> bool:
    """One consolidated message per run (admin chat, else the Munich chat); False if nothing to say."""
    lines = []
    if report.broken:
        lines.append(f"❌ <b>Failing</b> ({report.threshold}+ runs in a row):")
        lines += [f"• {_e(key)}{f' [{_e(ats)}]' if ats else ''} — {_e(err[:200])} ({n}×)" for key, ats, err, n in report.broken]
    if report.recovered:
        lines.append("✅ <b>Recovered</b>:")
        lines += [f"• {_e(key)}" for key in report.recovered]
    if report.failed_notifications:
        lines.append("📭 <b>Undeliverable notifications</b> (gave up after repeated rejections):")
        lines += [f"• {_e(feed)}/{_e(company)} — {_e(title[:80])}: {_e(err[:150])}"
                  for feed, company, title, err in report.failed_notifications]
    if report.cooled:
        lines.append("🧊 <b>Host cool-down</b> (429 on most requests in recent runs, skipped this run):")
        lines += [f"• {_e(feed)}/{_e(host)} — {_e(', '.join(names) or '-')}" for feed, host, names in report.cooled]
    if not lines:
        return False
    text = "\n".join(["⚠️ <b>SCRAPER HEALTH</b>"] + lines)
    if len(text) > MAX_MESSAGE_CHARS:
        text = text[:MAX_MESSAGE_CHARS - 20].rsplit("\n", 1)[0] + "\n… (truncated)"
    _send(text, os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or CHAT_ID)
    return True


def notify_scraper_health(company: str, consecutive_failures: int, last_error: str) -> None:
    """Immediate alert for run-level failures (DB unreachable, migration aborted); scrapers use the summary."""
    # admin chat if configured, else the Munich chat (pre-feed behaviour)
    _send(
        f"⚠️ <b>SCRAPER HEALTH ALERT</b>\n"
        f"{_e(company)} has failed {consecutive_failures} times in a row — may be broken.\n"
        f"Last error: {_e(last_error)}",
        os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or CHAT_ID,
    )
