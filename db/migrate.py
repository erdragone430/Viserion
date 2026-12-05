"""Minimal SQLite schema migrations keyed on PRAGMA user_version.

# ponytail: numbered steps, no Alembic. Add `_vN` to the list in migrate() + bump SCHEMA_VERSION
# when the schema next changes.

v0 -> v1 (Europe feed):
  * job_postings is REBUILT: SQLite can't alter a UNIQUE constraint in place,
    and dedup moves from (company, external_id) to (feed, company, external_id).
    Existing rows become feed='munich', notify_status='sent', notified_at=first_seen_at.
    Pre-v1 we can't tell seeded rows from notified ones, so all count as sent -
    that only matters for europe_tech's skip_if_notified_in=[munich] check.
  * scraper_health gains feed/ats/seeded_at/last_job_count; sent_telegram_messages gains thread_id.

v1 -> v2 (dashboard): scraper_health gains last_incomplete (deactivation guard reason).

v2 -> v3 (incremental fetch): scraper_health gains last_full_pass_at.

v3 -> v4 (Workday rotation): run_log gains workday_group.

v4 -> v5 (rate-limit telemetry): new table run_host_stats.

v5 -> v6 (incremental fetch, T27): scraper_health gains last_full_attempt_at and seen_ids.

v6 -> v7 (page watchers, T33): new table page_watch.

A verified copy of the DB file is written to <db>.bak-<UTC timestamp> before
any change (the KEEP_BACKUPS newest are kept); if that fails nothing is touched. The steps run in one
transaction, so a failure mid-way leaves the DB exactly as it was.
"""
from __future__ import annotations

import glob
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.schema import CreateTable

from .models import JobPostingRow, PageWatch, RunHostStats

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 7
KEEP_BACKUPS = 5


class MigrationError(RuntimeError):
    pass


def backup(con: sqlite3.Connection, db_path: str) -> str:
    dest = f"{db_path}.bak-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    try:
        with closing(sqlite3.connect(dest)) as bak:
            con.backup(bak)
            ok = bak.execute("PRAGMA integrity_check").fetchone()[0]
            src_n = con.execute("SELECT count(*) FROM job_postings").fetchone()[0]
            bak_n = bak.execute("SELECT count(*) FROM job_postings").fetchone()[0]
        if ok != "ok" or src_n != bak_n:
            raise MigrationError(f"backup verification failed (integrity={ok!r}, rows {src_n} vs {bak_n})")
    except MigrationError:
        raise
    except Exception as exc:
        raise MigrationError(f"backup to {dest} failed: {exc}") from exc
    logger.info("pre-migration backup written: %s (%d job_postings rows)", dest, src_n)
    # timestamped names sort chronologically
    for old in sorted(glob.glob(f"{glob.escape(db_path)}.bak-*"))[:-KEEP_BACKUPS]:
        os.remove(old)
        logger.info("removed old backup %s (keeping %d newest)", old, KEEP_BACKUPS)
    return dest


def _v1(con: sqlite3.Connection) -> None:
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    create_new = str(CreateTable(JobPostingRow.__table__).compile(dialect=sqlite_dialect.dialect()))
    con.execute("ALTER TABLE job_postings RENAME TO job_postings_v0")
    con.execute(create_new)
    con.execute(
        "INSERT INTO job_postings (id, feed, company, external_id, title, location, url, department,"
        " posted_at, first_seen_at, last_seen_at, notify_status, notified_at)"
        " SELECT id, 'munich', company, external_id, title, location, url, department,"
        " posted_at, first_seen_at, first_seen_at, 'sent', first_seen_at FROM job_postings_v0"
    )
    con.execute("DROP TABLE job_postings_v0")
    if "scraper_health" in tables:
        con.execute("ALTER TABLE scraper_health ADD COLUMN feed TEXT")
        con.execute("ALTER TABLE scraper_health ADD COLUMN ats TEXT")
        con.execute("ALTER TABLE scraper_health ADD COLUMN seeded_at DATETIME")
        con.execute("ALTER TABLE scraper_health ADD COLUMN last_job_count INTEGER")
        con.execute("UPDATE scraper_health SET feed = 'munich'")
    if "sent_telegram_messages" in tables:
        con.execute("ALTER TABLE sent_telegram_messages ADD COLUMN thread_id TEXT")


def _v2(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scraper_health'").fetchone():
        con.execute("ALTER TABLE scraper_health ADD COLUMN last_incomplete TEXT")


def _v3(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scraper_health'").fetchone():
        con.execute("ALTER TABLE scraper_health ADD COLUMN last_full_pass_at DATETIME")


def _v4(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='run_log'").fetchone():
        con.execute("ALTER TABLE run_log ADD COLUMN workday_group INTEGER")


def _v5(con: sqlite3.Connection) -> None:
    con.execute(str(CreateTable(RunHostStats.__table__, if_not_exists=True).compile(dialect=sqlite_dialect.dialect())))


def _v6(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scraper_health'").fetchone():
        con.execute("ALTER TABLE scraper_health ADD COLUMN last_full_attempt_at DATETIME")
        con.execute("ALTER TABLE scraper_health ADD COLUMN seen_ids TEXT")


def _v7(con: sqlite3.Connection) -> None:
    con.execute(str(CreateTable(PageWatch.__table__, if_not_exists=True).compile(dialect=sqlite_dialect.dialect())))


def migrate(engine) -> None:
    """Bring an existing DB up to SCHEMA_VERSION. Fresh DBs are just stamped (create_all builds the current schema)."""
    raw = engine.raw_connection()
    try:
        con: sqlite3.Connection = raw.driver_connection
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version >= SCHEMA_VERSION:
            return
        has_postings = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='job_postings'").fetchone()
        if has_postings:
            db_path = engine.url.database
            if db_path and db_path != ":memory:":
                backup(con, db_path)
            logger.warning("migrating schema v%d -> v%d", version, SCHEMA_VERSION)
            old_isolation = con.isolation_level
            con.isolation_level = None  # manual BEGIN/COMMIT so the DDL is transactional too
            try:
                con.execute("BEGIN IMMEDIATE")
                # looked up at call time so tests can patch a step
                for step in [_v1, _v2, _v3, _v4, _v5, _v6, _v7][version:]:
                    step(con)
                con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                con.execute("COMMIT")
            except Exception as exc:
                con.execute("ROLLBACK")
                raise MigrationError(f"schema v{version} -> v{SCHEMA_VERSION} migration failed, rolled back: {exc}") from exc
            finally:
                con.isolation_level = old_isolation
        else:
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            con.commit()
    finally:
        raw.close()
