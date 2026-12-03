"""Manual CLI: delete every message this bot has sent to ONE feed's chat.

Run with: python -m notifier.clear_chat [--feed munich|europe_tech]   (default: munich)

Telegram's Bot API has no "clear chat" call - a bot can only delete
messages it sent itself, and only within 48h of sending. Older messages
will fail to delete (400) and are dropped from tracking since there's
nothing more we can do about them.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

from config.feeds import FEEDS
from db.models import SentTelegramMessage
from db.session import SessionLocal, init_db
from notifier.telegram import BOT_TOKEN

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--feed", choices=FEEDS, default="munich")
    args = parser.parse_args(argv)

    chat_id = os.environ.get(FEEDS[args.feed]["chat_env"])
    if not chat_id:
        sys.exit(f"{FEEDS[args.feed]['chat_env']} is unset, nothing to clear for feed {args.feed!r}")
    thread_id = (os.environ.get(FEEDS[args.feed]["thread_env"]) if FEEDS[args.feed]["thread_env"] else None) or None
    # two feeds in one group are told apart by forum topic; same chat AND same topic can't be split safely
    for f, c in FEEDS.items():
        other_thread = (os.environ.get(c["thread_env"]) if c["thread_env"] else None) or None
        if f != args.feed and os.environ.get(c["chat_env"]) == chat_id and other_thread == thread_id:
            sys.exit(f"feed {args.feed!r} shares chat {chat_id} (same topic) with {f!r}; refusing to clear both")

    init_db()
    session = SessionLocal()
    try:
        rows = session.query(SentTelegramMessage).filter_by(chat_id=str(chat_id), thread_id=thread_id).all()
        deleted = failed = 0
        for row in rows:
            resp = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/deleteMessage",
                json={"chat_id": row.chat_id, "message_id": row.message_id},
                timeout=10,
            )
            if resp.ok or resp.status_code == 400:
                # 400 = already gone / too old (>48h) - nothing more we can do, drop it
                session.delete(row)
                deleted += resp.ok
                failed += resp.status_code == 400
            else:
                logger.warning("deleteMessage failed for %s: %s", row.message_id, resp.text)
        session.commit()
        logger.info("cleared %d messages (%d could not be deleted - too old/already gone)", deleted, failed)
    finally:
        session.close()


if __name__ == "__main__":
    main()
