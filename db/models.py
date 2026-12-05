from sqlalchemy import Boolean, Column, DateTime, Integer, Text, UniqueConstraint, func, text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class JobPostingRow(Base):
    __tablename__ = "job_postings"

    id = Column(Integer, primary_key=True)
    feed = Column(Text, nullable=False, server_default="munich")
    company = Column(Text, nullable=False)
    external_id = Column(Text, nullable=False)  # the source's most stable job key (ATS id > canonical url > hash)
    title = Column(Text, nullable=False)
    location = Column(Text)
    url = Column(Text)
    department = Column(Text)
    posted_at = Column(DateTime)
    first_seen_at = Column(DateTime, server_default=func.now())
    # --- schema v1 (see db/migrate.py); all nullable/defaulted so pre-v1 rows stay valid
    last_seen_at = Column(DateTime)
    # delivery queue: pending -> sent (only once Telegram confirmed; notified_at = then).
    # seeded = stored by a (auto-)seed run; suppressed = skip_if_notified_in / out of notify policy;
    # failed = Telegram rejected this specific message MAX_SEND_ATTEMPTS times (send_error says why).
    # No server default on purpose: every insert must decide its status explicitly.
    notify_status = Column(Text, nullable=False)
    notified_at = Column(DateTime)
    send_attempts = Column(Integer, nullable=False, server_default=text("0"))  # message-specific rejections only
    send_error = Column(Text)
    is_active = Column(Boolean, nullable=False, server_default=text("1"))
    missed_runs = Column(Integer, nullable=False, server_default=text("0"))  # consecutive successful runs it was absent from
    category = Column(Text)
    tier = Column(Integer)
    seniority = Column(Text)
    role_family = Column(Text)
    country = Column(Text)  # ISO-2, comma-separated for multi-location postings
    city = Column(Text)
    remote = Column(Boolean)
    requires_clearance = Column(Boolean)
    priority = Column(Integer)  # europe_tech notify priority (config/feeds.py "priority"), 1 = top
    ats = Column(Text)

    # dedup is per feed; company stays in the key because external_id is only unique within one source
    __table_args__ = (UniqueConstraint("feed", "company", "external_id"),)


class ScraperHealth(Base):
    __tablename__ = "scraper_health"

    company = Column(Text, primary_key=True)  # "<company>" for munich, "<feed>:<company>" for other feeds
    last_success_at = Column(DateTime)
    last_run_at = Column(DateTime)
    consecutive_failures = Column(Integer, default=0)
    last_error = Column(Text)
    feed = Column(Text)
    ats = Column(Text)
    seeded_at = Column(DateTime)  # first successful fetch; NULL = next run seeds silently (auto_seed feeds)
    last_job_count = Column(Integer)  # postings kept on the last successful run (deactivation guard)
    last_incomplete = Column(Text)  # why the last successful run didn't count toward deactivation (guard), NULL = it did
    last_full_pass_at = Column(DateTime)  # last run that saw the whole listing and counted (incremental adapters)
    # --- schema v6 (incremental adapters): when the last full pass was ATTEMPTED (successful fetch, even if
    # capped/incomplete) and the external_ids the adapter returned since then (JSON list, kept + dropped)
    last_full_attempt_at = Column(DateTime)
    seen_ids = Column(Text)


class SentTelegramMessage(Base):
    __tablename__ = "sent_telegram_messages"

    id = Column(Integer, primary_key=True)
    chat_id = Column(Text, nullable=False)
    thread_id = Column(Text)  # forum topic, lets two feeds share one group without clear_chat crossing over
    message_id = Column(Integer, nullable=False)
    sent_at = Column(DateTime, server_default=func.now())


class RunLog(Base):
    """One row per feed per scheduler run (--company and --dry-run runs aren't logged); 30 days kept."""
    __tablename__ = "run_log"

    id = Column(Integer, primary_key=True)
    feed = Column(Text, nullable=False)
    started_at = Column(DateTime, nullable=False)  # also the min_interval_hours gate's reference point
    finished_at = Column(DateTime)
    scrapers_ok = Column(Integer, nullable=False, server_default=text("0"))
    scrapers_failed = Column(Integer, nullable=False, server_default=text("0"))
    fetched = Column(Integer, nullable=False, server_default=text("0"))  # postings returned by the scrapers
    kept = Column(Integer, nullable=False, server_default=text("0"))  # after the feed's notify policy
    new = Column(Integer, nullable=False, server_default=text("0"))  # rows inserted this run (any notify_status)
    sent = Column(Integer, nullable=False, server_default=text("0"))  # jobs Telegram confirmed this run
    workday_group = Column(Integer)  # Workday rotation group fetched this run (feeds with workday_groups)


class RunHostStats(Base):
    """Per run, feed and HTTP host (scrapers.http gate key): requests and rate limiting. Pruned with run_log.

    A row with cooled_down=1 marks a run that skipped the host (scheduler host cool-down)."""
    __tablename__ = "run_host_stats"

    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime, nullable=False)  # = run_log.started_at of the same run
    feed = Column(Text, nullable=False)
    host = Column(Text, nullable=False)
    companies = Column(Text)  # comma-separated slugs that used (or were skipped for) the host this run
    requests = Column(Integer, nullable=False, server_default=text("0"))  # attempts, retries included
    http_429 = Column(Integer, nullable=False, server_default=text("0"))
    http_5xx = Column(Integer, nullable=False, server_default=text("0"))
    retry_after_s = Column(Integer, nullable=False, server_default=text("0"))  # seconds slept on Retry-After
    cooled_down = Column(Integer, nullable=False, server_default=text("0"))


class PageWatch(Base):
    """europe_tech page watchers (scrapers.watch): last normalised text per watched URL."""
    __tablename__ = "page_watch"

    company = Column(Text, primary_key=True)
    url = Column(Text, primary_key=True)
    content_hash = Column(Text, nullable=False)
    content = Column(Text, nullable=False)  # normalised lines, "\n"-joined (diffed against the next fetch)
    checked_at = Column(DateTime)
    changed_at = Column(DateTime)  # last time the hash changed (NULL = unchanged since the seed)
    # relevant added lines not yet delivered, waiting for Telegram to confirm (same queue rules as postings)
    pending_lines = Column(Text)  # "\n"-joined
    send_attempts = Column(Integer, nullable=False, server_default=text("0"))
