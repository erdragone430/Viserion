"""Feed definitions: which Telegram destination each feed notifies.

Secrets (chat ids) stay in .env; this only names the env vars to read.
Scraper lists live in scheduler_entrypoint.FEED_SCRAPERS (importing scrapers
here would create an import cycle via scrapers.base -> config).

# ponytail: only the keys something reads today. Filter/notify-policy keys
# for europe_tech land with the phases that consume them.
"""

FEEDS = {
    "munich": {
        "chat_env": "TELEGRAM_CHAT_ID",
        "thread_env": None,
        "auto_seed": False,  # unchanged Munich behaviour: only --seed / SEED_MODE suppress
        "skip_if_notified_in": [],
        "deactivate_after_missed_runs": 3,
    },
    "europe_tech": {
        "chat_env": "TELEGRAM_CHAT_ID_EUROPE",
        # set to post into a forum topic instead of a separate chat
        "thread_env": "TELEGRAM_THREAD_ID_EUROPE",
        # a company's first successful fetch (scraper_health.seeded_at IS NULL) stores silently,
        # so a fresh deploy / newly added company never floods the chat with its backlog
        "auto_seed": True,
        # stored for this feed too, but not re-notified if that feed's chat already announced it
        "skip_if_notified_in": ["munich"],
        # is_active=false after this many consecutive *successful* runs without the posting
        "deactivate_after_missed_runs": 3,
    },
}
