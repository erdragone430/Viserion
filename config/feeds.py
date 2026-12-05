"""Feed definitions: which Telegram destination each feed notifies.

Secrets (chat ids) stay in .env; this only names the env vars to read.
Scraper lists live in scheduler_entrypoint.FEED_SCRAPERS (importing scrapers
here would create an import cycle via scrapers.base -> config).

# ponytail: only the keys something reads today. A feed without "seniority_policy"
# (munich) stores every posting its scrapers return, unclassified, exactly as before.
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
        # scrapers.classify seniority -> notify (store + notify) | store (store, notify_status
        # "suppressed") | drop (not stored). Applied before dedup, the deactivation guard and
        # scraper_health.last_job_count, which all see only the kept postings.
        "seniority_policy": {
            "intern": "notify", "working_student": "notify", "placement": "notify", "graduate": "notify",
            "junior": "notify", "experienced": "drop", "unknown": "store",
        },
        # scrapers.classify role_family -> same actions; the stricter of the two policies wins
        # (drop > store > notify), so a tech-only chat never drops a non-tech posting, it only stores it
        "role_family_policy": {
            "software": "notify", "data_ml": "notify", "quant": "notify", "hardware_embedded": "notify",
            "security": "notify", "it_infra": "notify", "research": "notify", "controls_robotics": "notify",
            # engineering = mechanical / systems / test / production titles: stored, not notified (owner, 2026-12-05)
            "engineering": "store", "product": "store", "finance_business": "store", "other": "store",
        },
        # stored in job_postings.priority; 1 = top, higher = less important (default 1)
        "priority": {"junior": 2},
        # no Europe/UK country found in any location -> dropped, unless the adapter is region_prefiltered
        "europe_only": True,
        # more new jobs than this in one run -> one grouped digest instead of one message each.
        # Setting it also defers delivery to the end of the feed's run (munich: per scraper, unset).
        "flood_digest_over": 15,
        # the hourly cron runs this feed only if its last logged run (run_log) started >= this long ago;
        # munich has no key = every run. --force / --company bypass it.
        "min_interval_hours": 3,
        # adapters with a newest-first listing (scrapers.ats `incremental`) stop paging at a page of
        # already-stored active postings; at least this often per company they page everything,
        # which is the only kind of run that counts toward deactivate_after_missed_runs
        "full_pass_hours": 24,
        # Workday rate-limits per client IP across all tenants: each run fetches only one of this many
        # groups of Workday tenants (stable hash of the slug), in rotation (run_log.workday_group), so
        # every tenant is still visited at least once every N runs. --company bypasses the rotation.
        "workday_groups": 3,
        # True: tier-1 Workday tenants (registry "tier") are fetched every run, outside the rotation
        "workday_tier1_every_run": False,
        # a host (scrapers.http gate key) that answered 429 to more than half of its requests in this many
        # consecutive logged runs is skipped for one run (scrapers marked incomplete, health alert);
        # unset = never (munich, whose scrapers don't use scrapers.http anyway)
        "host_cooldown_after_runs": 2,
        # page watchers (registry "ats": "watch" / "watch" blocks, scrapers.watch): each is fetched at most
        # this often, checked only when the feed itself runs. --force / --company bypass it.
        "watch_interval_hours": 24,
    },
}
