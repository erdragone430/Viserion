from dotenv import load_dotenv

load_dotenv()  # must run before db.session reads DATABASE_URL at import time

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

import sqlalchemy.exc
from sqlalchemy import exists, or_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from config.feeds import FEEDS
from db.migrate import MigrationError
from db.models import JobPostingRow, ScraperHealth
from db.session import SessionLocal, init_db
from notifier.telegram import notify_new_job, notify_scraper_health
from scrapers.companies import (
    #airbus_ds,
    amazon,
    apple,
    celonis,
    continental,
    flixbus,
    google,
    #ibm,
    infineon,
    isar_aerospace,
    man,
    #meta,
    #microsoft,
    mongodb,
    personio,
    rohde_schwarz,
    #sap,
    scalable_capital,
    siemens,
    uncountable,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SCRAPERS = [s for s in [
    amazon.SCRAPER,
    #microsoft.SCRAPER,
    infineon.SCRAPER,
    man.SCRAPER,
    isar_aerospace.SCRAPER,
    celonis.SCRAPER,
    personio.SCRAPER,
    siemens.SCRAPER,
    rohde_schwarz.SCRAPER,
    flixbus.SCRAPER,
    #sap.SCRAPER,
    google.SCRAPER,
    apple.SCRAPER,
    #meta.SCRAPER,
    #airbus_ds.SCRAPER,
    continental.SCRAPER,
    #ibm.SCRAPER,
    mongodb.SCRAPER,  # temp: internship season (~end Sept 2026), comment out after
    uncountable.SCRAPER,
    scalable_capital.SCRAPER,
] if s is not None]

# ponytail: europe_tech adapters arrive in Phase 3; empty list = feed is a no-op.
FEED_SCRAPERS = {"munich": SCRAPERS, "europe_tech": []}
assert FEED_SCRAPERS.keys() == FEEDS.keys()

FAILURE_ALERT_THRESHOLD = 3


def health_key(feed: str, company: str) -> str:
    # munich keeps its pre-feed keys so existing scraper_health rows/alerts carry on unchanged
    return company if feed == "munich" else f"{feed}:{company}"


def _already_notified(session, feeds: list[str], posting) -> bool:
    if not feeds:
        return False
    same_job = JobPostingRow.external_id == posting.external_id
    if posting.url:
        same_job = or_(same_job, JobPostingRow.url == posting.url)
    return session.query(
        exists().where(
            JobPostingRow.feed.in_(feeds),
            JobPostingRow.company == posting.company,
            JobPostingRow.notified_at.is_not(None),
            same_job,
        )
    ).scalar()


def run_scraper(session, scraper, seed_mode: bool = False, feed: str = "munich") -> None:
    cfg = FEEDS[feed]
    try:
        key = health_key(feed, scraper.company)
        health = session.get(ScraperHealth, key)
        if health is None:
            health = ScraperHealth(company=key, consecutive_failures=0, feed=feed)
            session.add(health)

        run_ts = datetime.now(timezone.utc)
        health.last_run_at = run_ts

        try:
            postings = scraper.run()
        except sqlalchemy.exc.OperationalError:
            raise
        except Exception as exc:
            health.consecutive_failures += 1
            health.last_error = str(exc)
            logger.exception("scraper failed: %s", key)
            if health.consecutive_failures >= FAILURE_ALERT_THRESHOLD:
                notify_scraper_health(key, health.consecutive_failures, str(exc))
            session.commit()
            return

        silent = seed_mode or (cfg["auto_seed"] and health.seeded_at is None)
        if silent and not seed_mode:
            logger.info("%s: first successful fetch, auto-seeding silently", key)

        health.last_success_at = run_ts
        health.consecutive_failures = 0
        health.last_error = None
        if health.seeded_at is None:
            health.seeded_at = run_ts  # set even if 0 postings were kept: the marker is "fetched once"

        for posting in postings:
            row_key = dict(feed=feed, company=posting.company, external_id=posting.external_id)
            stmt = sqlite_insert(JobPostingRow).values(
                **row_key,
                title=posting.title,
                location=posting.location,
                url=posting.url,
                department=posting.department,
                posted_at=posting.posted_at,
                last_seen_at=run_ts,
            ).on_conflict_do_nothing(index_elements=["feed", "company", "external_id"])
            if session.execute(stmt).rowcount:
                if not silent and not _already_notified(session, cfg["skip_if_notified_in"], posting):
                    if notify_new_job(posting, feed):
                        session.query(JobPostingRow).filter_by(**row_key).update({"notified_at": run_ts})
            else:
                session.query(JobPostingRow).filter_by(**row_key).update(
                    {"last_seen_at": run_ts, "missed_runs": 0, "is_active": True})

        # only reached on a successful fetch, so a failed run never deactivates anything
        missing = session.query(JobPostingRow).filter(
            JobPostingRow.feed == feed,
            JobPostingRow.company == scraper.company,
            or_(JobPostingRow.last_seen_at.is_(None), JobPostingRow.last_seen_at < run_ts),
        )
        missing.update({"missed_runs": JobPostingRow.missed_runs + 1}, synchronize_session=False)
        missing.filter(JobPostingRow.missed_runs >= cfg["deactivate_after_missed_runs"]).update(
            {"is_active": False}, synchronize_session=False)

        session.commit()
        logger.info("%s: %d matching postings", key, len(postings))
    except sqlalchemy.exc.OperationalError:
        logger.exception("DB error in %s, aborting scraper run", scraper.company)
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true", help="suppress new-job notifications (for seeding a fresh DB)")
    parser.add_argument("--feed", choices=FEEDS, help="run only this feed (default: all feeds)")
    parser.add_argument("--company", help="run only the scraper with this company slug (debugging)")
    parser.add_argument("--dry-run", action="store_true", help="fetch + filter + print; no DB writes, no Telegram")
    args = parser.parse_args()

    feeds = [args.feed] if args.feed else list(FEEDS)
    runs = [(feed, s) for feed in feeds for s in FEED_SCRAPERS[feed] if not args.company or s.company == args.company]
    if args.company and not runs:
        parser.error(f"no scraper with company {args.company!r} in feed(s) {', '.join(feeds)}")

    if args.dry_run:
        for feed, scraper in runs:
            try:
                postings = scraper.run()
            except Exception:
                logger.exception("dry-run: %s/%s failed", feed, scraper.company)
                continue
            for p in postings:
                print(f"{feed}\t{p.company}\t{p.external_id}\t{p.title}\t{p.location}\t{p.url}")
        return

    seed_mode = args.seed or os.environ.get("SEED_MODE", "false").lower() == "true"
    if seed_mode:
        logger.info("Running in SEED MODE — notifications for new jobs are suppressed this run")

    last_err = None
    for attempt in range(3):
        try:
            init_db()
            last_err = None
            break
        except MigrationError as e:
            # never retry/continue on a half-understood schema: the DB is untouched (backup or rollback)
            logger.critical("schema migration aborted: %s", e)
            notify_scraper_health("SYSTEM", 0, f"schema migration aborted, scraper not run: {e}")
            sys.exit(1)
        except sqlalchemy.exc.OperationalError as e:
            last_err = e
            logger.warning("DB not ready (attempt %d/3), retrying…", attempt + 1)
            time.sleep(2 ** attempt)
    if last_err is not None:
        logger.critical("DB unreachable after 3 attempts, exiting")
        notify_scraper_health("SYSTEM", 0, f"DB unreachable after 3 attempts: {last_err}")
        sys.exit(1)

    session = SessionLocal()
    try:
        for feed, scraper in runs:
            try:
                run_scraper(session, scraper, seed_mode=seed_mode, feed=feed)
            except sqlalchemy.exc.OperationalError:
                logger.critical("DB connection lost, aborting run")
                session.rollback()
                sys.exit(1)
            except Exception:
                session.rollback()
                logger.exception("unhandled error running %s, skipping", scraper.company)
    finally:
        session.close()


if __name__ == "__main__":
    main()
