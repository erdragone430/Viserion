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
    },
    "europe_tech": {
        "chat_env": "TELEGRAM_CHAT_ID_EUROPE",
        # set to post into a forum topic instead of a separate chat
        "thread_env": "TELEGRAM_THREAD_ID_EUROPE",
    },
}
