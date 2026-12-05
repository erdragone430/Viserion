from dotenv import load_dotenv

load_dotenv()  # must run before db.session reads DATABASE_URL at import time
import zlib

import argparse
import json
import logging
import os
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import sqlalchemy.exc
from sqlalchemy import exists, func, or_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from config.feeds import FEEDS
from db.migrate import MigrationError
from db.models import JobPostingRow, PageWatch, RunHostStats, RunLog, ScraperHealth
from db.session import SessionLocal, init_db
from notifier.telegram import (
    digest_chunks,
    feed_destination,
    format_page_change,
    message_error,
    notify_health_summary,
    notify_new_job,
    notify_scraper_health,
    send_to_feed,
)
from scrapers import http, watch
from scrapers.classify import classify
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

from targets.europe_registry import load_scrapers, load_watchers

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

# europe_tech: verified registry entries (targets/europe_tech.json); missing registry = no-op feed
FEED_SCRAPERS = {"munich": SCRAPERS, "europe_tech": load_scrapers()}
WATCHERS = load_watchers()  # europe_tech page watchers (scrapers.watch), run after the feed's scrapers
assert FEED_SCRAPERS.keys() == FEEDS.keys()

FAILURE_ALERT_THRESHOLD = 3


def health_key(feed: str, company: str) -> str:
    # munich keeps its pre-feed keys so existing scraper_health rows/alerts carry on unchanged
    return company if feed == "munich" else f"{feed}:{company}"


PENDING_DIGEST_AFTER = timedelta(days=7)
DROP_GUARD_RATIO = 0.5
MAX_SEND_ATTEMPTS = 3
RUN_LOG_KEEP = timedelta(days=30)
# ponytail: cron fires at :00 but runs start a few seconds late; without slack a 3h interval becomes 4h
INTERVAL_SLACK = timedelta(minutes=5)


@dataclass
class RunReport:
    """Collected during a run, sent once at the end as the consolidated health summary."""
    threshold: int = FAILURE_ALERT_THRESHOLD
    broken: list[tuple[str, str | None, str, int]] = field(default_factory=list)  # key, ats, error, failures
    recovered: list[str] = field(default_factory=list)
    failed_notifications: list[tuple[str, str, str, str]] = field(default_factory=list)  # feed, company, title, error
    # feed -> scrapers_ok/scrapers_failed/fetched/kept/new/sent, written to run_log at the end of main()
    stats: defaultdict = field(default_factory=lambda: defaultdict(Counter))
    # (feed, http gate key) -> requests/http_429/http_5xx/retry_after_s/cooled_down, and the companies behind
    # it; written to run_host_stats at the end of main()
    host_stats: defaultdict = field(default_factory=lambda: defaultdict(Counter))
    host_companies: defaultdict = field(default_factory=lambda: defaultdict(set))
    cooled: list[tuple[str, str, list[str]]] = field(default_factory=list)  # feed, host, companies skipped


def _notified_elsewhere(session, feeds: list[str], posting) -> bool:
    """True if another feed already sent (or has queued) this job - same company + same id or URL."""
    if not feeds:
        return False
    same_job = JobPostingRow.external_id == posting.external_id
    if posting.url:
        same_job = or_(same_job, JobPostingRow.url == posting.url)
    return session.query(
        exists().where(
            JobPostingRow.feed.in_(feeds),
            JobPostingRow.company == posting.company,
            JobPostingRow.notify_status.in_(("sent", "pending")),  # pending there = it will be sent there
            same_job,
        )
    ).scalar()


def deliver_pending(session, feed: str, company: str | None = None, report: RunReport | None = None) -> int:
    """Send this feed's queued (pending) jobs; each is marked sent only after Telegram confirms.

    * no chat configured, 429 after retries, 5xx, network or chat-level errors: stop, the rest
      stays pending for the next run;
    * Telegram rejecting THIS message (non-retryable 4xx, e.g. unparseable HTML): count a send
      attempt on the row, mark it failed after MAX_SEND_ATTEMPTS (reported), and carry on with
      the next one - a poison message never blocks the queue.
    Rows pending > PENDING_DIGEST_AFTER go out as one digest instead of one message each.
    """
    report = report if report is not None else RunReport()
    q = session.query(JobPostingRow).filter_by(feed=feed, notify_status="pending")
    if company:
        q = q.filter_by(company=company)
    rows = q.order_by(JobPostingRow.priority, JobPostingRow.id).all()  # munich: priority NULL, id order
    if not rows:
        return 0
    if feed_destination(feed) is None:
        logger.warning("%s: %d notifications pending, no chat configured", feed, len(rows))
        return 0

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - PENDING_DIGEST_AFTER
    stale = [r for r in rows if r.first_seen_at and r.first_seen_at < cutoff]
    stale_set = set(stale)
    batches = []
    if stale:
        logger.warning("%s: %d pending notifications older than %s, sending as a digest",
                       feed, len(stale), PENDING_DIGEST_AFTER)
        header = f"🗂 <b>{len(stale)} older postings</b> (queued > {PENDING_DIGEST_AFTER.days} days, not delivered earlier)"
        batches += [(lambda text=text: send_to_feed(text, feed), members)
                    for text, members in digest_chunks(stale, header, feed)]
    fresh = [r for r in rows if r not in stale_set]
    flood = FEEDS[feed].get("flood_digest_over")
    if flood is not None and len(fresh) > flood:
        logger.info("%s: %d new notifications (> %d), sending a grouped digest", feed, len(fresh), flood)
        header = f"🆕 <b>{len(fresh)} new postings</b>"
        batches += [(lambda text=text: send_to_feed(text, feed), members)
                    for text, members in digest_chunks(fresh, header, feed)]
    else:
        batches += [(lambda r=r: notify_new_job(r, feed), [r]) for r in fresh]

    sent = 0
    for send, members in batches:
        try:
            delivered = send()
        except sqlalchemy.exc.OperationalError:
            raise
        except Exception as exc:
            reason = message_error(exc)
            if reason is None:
                logger.exception("%s: telegram send failed, %d notifications stay pending", feed, len(rows) - sent)
                break
            for r in members:
                r.send_attempts = (r.send_attempts or 0) + 1
                r.send_error = reason
                if r.send_attempts >= MAX_SEND_ATTEMPTS:
                    r.notify_status = "failed"
                    report.failed_notifications.append((feed, r.company, r.title, reason))
            logger.warning("%s: telegram rejected a message (%s), skipping it (%d row(s))", feed, reason, len(members))
            session.commit()
            continue
        if not delivered:
            break
        now = datetime.now(timezone.utc)
        for r in members:
            r.notify_status, r.notified_at = "sent", now
        session.commit()  # per message: a crash mid-batch must not resend what already went out
        sent += len(members)
        report.stats[feed]["sent"] += len(members)
    return sent


_STRICTNESS = ["notify", "store", "drop"]


def apply_policy(feed: str, scraper, postings) -> list[tuple]:
    """(posting, extra columns, notify?) for every posting the feed stores.

    Feeds without a seniority_policy (munich) keep everything, unclassified, as before. Otherwise
    each posting is classified; seniority_policy and role_family_policy each give an action and the
    stricter wins; "drop" postings and (europe_only) postings with no Europe/UK
    country are discarded, unless the adapter scoped the region server-side.
    """
    cfg = FEEDS[feed]
    policy = cfg.get("seniority_policy")
    if not policy:
        return [(p, {}, True) for p in postings]
    entry = getattr(scraper, "entry", None)
    prefiltered = getattr(scraper, "region_prefiltered", False)
    kept = []
    for p in postings:
        cols = classify(p, entry)
        action = max(policy[cols["seniority"]], cfg.get("role_family_policy", {}).get(cols["role_family"], "notify"),
                     key=_STRICTNESS.index)
        if action == "drop" or (cfg.get("europe_only") and not cols["country"] and not prefiltered):
            continue
        cols["priority"] = cfg.get("priority", {}).get(cols["seniority"], 1)
        kept.append((p, cols, action == "notify"))
    return kept


def _deactivation_guard(health, scraper, kept: int) -> str | None:
    """Reason to NOT count this run toward missed_runs, or None. A suspicious run must not retire jobs.

    An incremental early stop is not suspicious (few or 0 kept is expected) and is no reason here;
    run_scraper skips deactivation for it separately.
    """
    early = getattr(scraper, "early_stopped", False)
    if kept == 0 and not early:
        return "0 jobs returned"
    if not early and health.last_job_count and kept < health.last_job_count * DROP_GUARD_RATIO:
        return f"job count dropped {health.last_job_count} -> {kept} (>{DROP_GUARD_RATIO:.0%})"
    if getattr(scraper, "page_cap_hit", False):
        return "page cap hit, listing incomplete"
    if getattr(scraper, "incomplete", False):
        return "a page failed after retries, listing incomplete"
    return None


def run_scraper(session, scraper, seed_mode: bool = False, feed: str = "munich",
                report: RunReport | None = None) -> None:
    cfg = FEEDS[feed]
    report = report if report is not None else RunReport()
    try:
        key = health_key(feed, scraper.company)
        health = session.get(ScraperHealth, key)
        if health is None:
            health = ScraperHealth(company=key, consecutive_failures=0, feed=feed)
            session.add(health)
        ats = getattr(scraper, "ats", None)
        health.ats = ats if isinstance(ats, str) else None  # Munich scrapers have none

        run_ts = datetime.now(timezone.utc)
        health.last_run_at = run_ts

        # incremental fetch (feeds with full_pass_hours, adapters with `incremental`): stop paging at a
        # page of ids already SEEN (kept or dropped) since the last full attempt, except on the periodic
        # full attempt that deactivation relies on. Based on the attempt, not on a counted full pass:
        # tenants that always hit the page cap / request budget would otherwise never go incremental.
        incremental = bool(cfg.get("full_pass_hours") and getattr(scraper, "incremental", False))
        if incremental:
            last = health.last_full_attempt_at and health.last_full_attempt_at.replace(tzinfo=timezone.utc)
            full_due = not last or run_ts - last >= timedelta(hours=cfg["full_pass_hours"]) - INTERVAL_SLACK
            scraper.known_ids = frozenset() if full_due else frozenset(json.loads(health.seen_ids or "[]"))

        http.take_stats()  # count only this scraper's requests below
        try:
            postings = scraper.run()
        except sqlalchemy.exc.OperationalError:
            raise
        except Exception as exc:
            _collect_host_stats(report, feed, scraper.company)
            health.consecutive_failures += 1
            health.last_error = str(exc)
            logger.exception("scraper failed: %s", key)
            report.stats[feed]["scrapers_failed"] += 1
            # reported once, when it crosses the threshold; the recovery is reported too
            if health.consecutive_failures == FAILURE_ALERT_THRESHOLD:
                report.broken.append((key, health.ats, f"{type(exc).__name__}: {exc}", health.consecutive_failures))
            session.commit()
            return

        _collect_host_stats(report, feed, scraper.company)
        if incremental:
            # ponytail: ids that vanished stay "seen" until the next full attempt resets the set (<= 24 h)
            seen = {p.external_id for p in postings} | (set() if full_due else scraper.known_ids)
            health.seen_ids = json.dumps(sorted(seen))
            if full_due:
                health.last_full_attempt_at = run_ts
        if (health.consecutive_failures or 0) >= FAILURE_ALERT_THRESHOLD:
            report.recovered.append(key)

        silent = seed_mode or (cfg["auto_seed"] and health.seeded_at is None)
        if silent and not seed_mode:
            logger.info("%s: first successful fetch, auto-seeding silently", key)

        health.last_success_at = run_ts
        health.consecutive_failures = 0
        health.last_error = None
        if health.seeded_at is None:
            health.seeded_at = run_ts  # set even if 0 postings were kept: the marker is "fetched once"

        kept = apply_policy(feed, scraper, postings)
        stats = report.stats[feed]
        stats.update(scrapers_ok=1, fetched=len(postings), kept=len(kept))
        for posting, cols, notify in kept:
            row_key = dict(feed=feed, company=posting.company, external_id=posting.external_id)
            exists_row = session.query(exists().where(*(getattr(JobPostingRow, k) == v for k, v in row_key.items()))).scalar()
            if exists_row:
                session.query(JobPostingRow).filter_by(**row_key).update(
                    {"last_seen_at": run_ts, "missed_runs": 0, "is_active": True})
                continue
            if silent:
                status = "seeded"
            elif not notify:
                status = "suppressed"
            elif _notified_elsewhere(session, cfg["skip_if_notified_in"], posting):
                status = "suppressed"
            else:
                status = "pending"
            stats["new"] += session.execute(sqlite_insert(JobPostingRow).values(
                **row_key,
                title=posting.title,
                location=posting.location,
                url=posting.url,
                department=posting.department,
                posted_at=posting.posted_at,
                last_seen_at=run_ts,
                notify_status=status,
                **{"ats": posting.ats, "remote": posting.remote, **cols},
            ).on_conflict_do_nothing(index_elements=["feed", "company", "external_id"])).rowcount  # same id twice in one listing

        # only reached on a successful fetch, so a failed run never deactivates anything
        guard = _deactivation_guard(health, scraper, len(kept))
        early = getattr(scraper, "early_stopped", False)
        # baseline moves even when the drop guard trips (a real drop only delays deactivation one run),
        # but never to 0: an empty run would otherwise disarm the drop check for the run after it.
        # An early-stopped run only saw the newest pages, so it's no baseline either.
        if kept and not early:
            health.last_job_count = len(kept)
        health.last_incomplete = guard  # dashboard only
        if guard:
            logger.warning("%s: not counting this run toward deactivation: %s", key, guard)
        elif early:
            # postings on the pages not fetched were not seen, so they must not count as missed
            logger.info("%s: incremental fetch stopped at known postings, not counting toward deactivation", key)
        else:
            if incremental:
                health.last_full_pass_at = run_ts
            missing = session.query(JobPostingRow).filter(
                JobPostingRow.feed == feed,
                JobPostingRow.company == scraper.company,
                or_(JobPostingRow.last_seen_at.is_(None), JobPostingRow.last_seen_at < run_ts),
            )
            missing.update({"missed_runs": JobPostingRow.missed_runs + 1}, synchronize_session=False)
            missing.filter(JobPostingRow.missed_runs >= cfg["deactivate_after_missed_runs"]).update(
                {"is_active": False}, synchronize_session=False)

        session.commit()  # rows are durable (pending) before any send is attempted
        logger.info("%s: %d matching postings (%d fetched)", key, len(kept), len(postings))
        if cfg.get("flood_digest_over") is None:
            deliver_pending(session, feed, scraper.company, report)
        # else: main() delivers the whole feed once, after all its scrapers, so the flood check sees the run
    except sqlalchemy.exc.OperationalError:
        logger.exception("DB error in %s, aborting scraper run", scraper.company)
        raise


def run_watchers(session, report: RunReport, seed_mode: bool = False, force: bool = False,
                 company: str | None = None) -> None:
    """Fetch the europe_tech page watchers that are due (watch_interval_hours since their last success,
    unless forced), queue the relevant added lines of changed pages, then deliver the queue.

    A URL's first fetch only stores it (seed). Health rows "europe_tech:watch:<slug>" (ats "watch") follow
    the scrapers' failure/recovery alerts; a watcher with any failed URL counts as failed and is retried
    on the feed's next run."""
    feed = "europe_tech"
    interval = timedelta(hours=FEEDS[feed]["watch_interval_hours"]) - INTERVAL_SLACK
    for w in WATCHERS:
        if company and w["company"] != company:
            continue
        key = health_key(feed, f"watch:{w['company']}")
        health = session.get(ScraperHealth, key)
        if health is None:
            health = ScraperHealth(company=key, consecutive_failures=0, feed=feed, ats="watch")
            session.add(health)
        now = datetime.now(timezone.utc)
        if not force and health.last_success_at and now - health.last_success_at.replace(tzinfo=timezone.utc) < interval:
            continue
        health.last_run_at = now
        http.take_stats()
        errors = []
        for url in w["urls"]:
            try:
                lines = watch.fetch_lines(url, w["selector"])
            except Exception as exc:
                errors.append(f"{url}: {type(exc).__name__}: {exc}")
                logger.warning("watch %s: %s failed: %s", w["company"], url, exc)
                continue
            h, content = watch.digest(lines), "\n".join(lines)
            state = session.get(PageWatch, (w["company"], url))
            if state is None:
                logger.info("watch %s: seeded %s (%d lines)", w["company"], url, len(lines))
                session.add(PageWatch(company=w["company"], url=url, content_hash=h, content=content, checked_at=now))
                continue
            state.checked_at = now
            if state.content_hash == h:
                continue
            hits = [line for line in watch.added_lines(state.content.split("\n"), lines) if watch.relevant(line)]
            logger.info("watch %s: %s changed, %d relevant added lines", w["company"], url, len(hits))
            state.content_hash, state.content, state.changed_at = h, content, now
            if hits and not seed_mode:
                queued = state.pending_lines.split("\n") if state.pending_lines else []
                state.pending_lines = "\n".join(dict.fromkeys(queued + hits))
        _collect_host_stats(report, feed, f"watch:{w['company']}")
        if errors:
            health.consecutive_failures = (health.consecutive_failures or 0) + 1
            health.last_error = "; ".join(errors)[:1000]
            report.stats[feed]["scrapers_failed"] += 1
            if health.consecutive_failures == FAILURE_ALERT_THRESHOLD:
                report.broken.append((key, "watch", health.last_error, health.consecutive_failures))
        else:
            if (health.consecutive_failures or 0) >= FAILURE_ALERT_THRESHOLD:
                report.recovered.append(key)
            health.consecutive_failures, health.last_error, health.last_success_at = 0, None, now
            health.seeded_at = health.seeded_at or now
            health.last_job_count = len(w["urls"])
            report.stats[feed]["scrapers_ok"] += 1
        session.commit()
    deliver_watch_changes(session, report, company)


def deliver_watch_changes(session, report: RunReport, company: str | None = None) -> int:
    """Send queued page changes, one message per URL; the queue is cleared only after Telegram confirms.
    Same rules as deliver_pending: chat-wide/transient errors stop, message-specific rejections give up
    after MAX_SEND_ATTEMPTS (reported)."""
    feed = "europe_tech"
    q = session.query(PageWatch).filter(PageWatch.pending_lines.isnot(None))
    if company:
        q = q.filter_by(company=company)
    names = {w["company"]: w["name"] for w in WATCHERS}
    sent = 0
    for r in q.order_by(PageWatch.company, PageWatch.url).all():
        name = names.get(r.company, r.company)
        try:
            delivered = send_to_feed(format_page_change(name, r.url, r.pending_lines.split("\n")), feed)
        except sqlalchemy.exc.OperationalError:
            raise
        except Exception as exc:
            reason = message_error(exc)
            if reason is None:
                logger.exception("%s: telegram send failed, page changes stay queued", feed)
                break
            r.send_attempts = (r.send_attempts or 0) + 1
            if r.send_attempts >= MAX_SEND_ATTEMPTS:
                report.failed_notifications.append((feed, r.company, f"page change {r.url}", reason))
                r.pending_lines, r.send_attempts = None, 0
            session.commit()
            continue
        if not delivered:
            break
        r.pending_lines, r.send_attempts = None, 0
        session.commit()
        sent += 1
    return sent


def _collect_host_stats(report: RunReport, feed: str, company: str) -> None:
    for host, counts in http.take_stats().items():
        report.host_stats[(feed, host)].update(counts)
        report.host_companies[(feed, host)].add(company)


def cooled_down_hosts(session, feed: str, runs: int) -> dict[str, set[str]]:
    """Hosts that answered 429 to more than half of their requests in each of their last `runs` logged
    runs -> the companies that used them. The cool-down run logs a cooled_down row with 0 requests,
    which releases the host for the run after it."""
    cooled = {}
    for (host,) in session.query(RunHostStats.host).filter_by(feed=feed).distinct():
        rows = session.query(RunHostStats).filter_by(feed=feed, host=host).order_by(
            RunHostStats.started_at.desc()).limit(runs).all()
        if len(rows) == runs and all(r.http_429 * 2 > r.requests for r in rows):
            cooled[host] = {c for r in rows for c in (r.companies or "").split(",") if c}
    return cooled


def apply_cooldown(session, feed: str, runs: list, report: RunReport) -> list:
    """Drop the feed's scrapers on a cooled-down host from `runs`; they're marked incomplete (dashboard)
    but not run, so no failure, no empty run, no missed_runs."""
    k = FEEDS[feed].get("host_cooldown_after_runs")
    if not k:
        return runs
    for host, companies in cooled_down_hosts(session, feed, k).items():
        skipped = [s for f, s in runs if f == feed and (
            s.company in companies or http.gate_key((getattr(s, "ids", None) or {}).get("host") or "") == host)]
        runs = [(f, s) for f, s in runs if not (f == feed and s in skipped)]
        names = [s.company for s in skipped]
        logger.warning("%s: %s answered 429 to most requests in %d runs, cooling down this run, skipping: %s",
                       feed, host, k, ", ".join(names) or "-")
        report.cooled.append((feed, host, names))
        report.host_stats[(feed, host)]["cooled_down"] = 1
        report.host_companies[(feed, host)].update(names)
        for name in names:
            health = session.get(ScraperHealth, health_key(feed, name))
            if health is not None:
                health.last_incomplete = f"skipped: {host} cool-down (429 on most requests in {k} runs)"
    session.commit()
    return runs


def due_feeds(session, feeds: list[str], now: datetime) -> list[str]:
    """The feeds whose min_interval_hours (if any) has passed since their last logged run."""
    due = []
    for feed in feeds:
        hours = FEEDS[feed].get("min_interval_hours")
        last = hours and session.query(func.max(RunLog.started_at)).filter_by(feed=feed).scalar()
        if last and now - last.replace(tzinfo=timezone.utc) < timedelta(hours=hours) - INTERVAL_SLACK:
            logger.info("%s: last run started %s, under its %sh interval, skipping", feed, last, hours)
            continue
        due.append(feed)
    return due


def workday_group(company: str, groups: int) -> int:
    """Stable across runs and processes (unlike hash())."""
    return zlib.crc32(company.encode()) % groups


def due_workday_group(session, feed: str) -> int:
    """The rotation group after the one the feed's last logged run fetched (0 if none logged yet)."""
    last = session.query(RunLog.workday_group).filter(
        RunLog.feed == feed, RunLog.workday_group.isnot(None)).order_by(RunLog.started_at.desc()).first()
    return 0 if last is None else (last[0] + 1) % FEEDS[feed]["workday_groups"]


def in_rotation(feed: str, scraper, group: int) -> bool:
    """False for a Workday tenant whose group isn't due this run; every other scraper always runs.

    A skipped tenant isn't run at all, so its health row and postings are untouched (no failure,
    no empty run, no missed_runs)."""
    cfg = FEEDS[feed]
    if not cfg.get("workday_groups") or getattr(scraper, "ats", None) != "workday":
        return True
    if cfg.get("workday_tier1_every_run") and (getattr(scraper, "entry", None) or {}).get("tier") == 1:
        return True
    return workday_group(scraper.company, cfg["workday_groups"]) == group


def write_run_log(session, feeds: list[str], started: datetime, report: RunReport) -> None:
    now = datetime.now(timezone.utc)
    for feed in feeds:
        session.add(RunLog(feed=feed, started_at=started, finished_at=now, **report.stats[feed]))
    for (feed, host), counts in report.host_stats.items():
        if feed in feeds:
            session.add(RunHostStats(started_at=started, feed=feed, host=host,
                                     companies=",".join(sorted(report.host_companies[(feed, host)])),
                                     **{k: round(v) for k, v in counts.items()}))
    session.query(RunLog).filter(RunLog.started_at < now - RUN_LOG_KEEP).delete()
    session.query(RunHostStats).filter(RunHostStats.started_at < now - RUN_LOG_KEEP).delete()
    session.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true", help="suppress new-job notifications (for seeding a fresh DB)")
    parser.add_argument("--feed", choices=FEEDS, help="run only this feed (default: all feeds)")
    parser.add_argument("--company", help="run only the scraper with this company slug (debugging)")
    parser.add_argument("--dry-run", action="store_true", help="fetch + filter + print; no DB writes, no Telegram")
    parser.add_argument("--force", action="store_true", help="ignore the feeds' min_interval_hours")
    args = parser.parse_args()

    # FEEDS order = run order, Munich first on purpose: Munich's scrapers use plain `requests` and
    # bypass the platform gate in scrapers/http.py (e.g. Continental/Airbus on Workday, which
    # rate-limits per client IP across all tenants). Running them before Europe means they never
    # interleave with Europe's gated Workday calls from the same IP.
    feeds = [args.feed] if args.feed else list(FEEDS)
    assert feeds[0] == "munich" or args.feed, "munich must run first (see above)"
    runs = [(feed, s) for feed in feeds for s in FEED_SCRAPERS[feed] if not args.company or s.company == args.company]
    watchers = [w for w in WATCHERS if "europe_tech" in feeds and (not args.company or w["company"] == args.company)]
    if args.company and not runs and not watchers:
        parser.error(f"no scraper with company {args.company!r} in feed(s) {', '.join(feeds)}")

    if args.dry_run:
        if not args.company:
            for feed in feeds:
                if not FEEDS[feed].get("workday_groups"):
                    continue
                session = SessionLocal()
                try:  # read-only; a missing or not yet migrated DB just means "first run"
                    group = due_workday_group(session, feed)
                except sqlalchemy.exc.SQLAlchemyError:
                    group = 0
                finally:
                    session.close()
                runs = [(f, s) for f, s in runs if f != feed or in_rotation(feed, s, group)]
                logger.info("dry-run: %s Workday group %d/%d due: %s", feed, group, FEEDS[feed]["workday_groups"],
                            ", ".join(s.company for f, s in runs if f == feed and getattr(s, "ats", None) == "workday"))
        for feed, scraper in runs:
            try:
                postings = scraper.run()
            except Exception:
                logger.exception("dry-run: %s/%s failed", feed, scraper.company)
                continue
            kept = apply_policy(feed, scraper, postings)
            logger.info("dry-run: %s/%s fetched %d, kept %d", feed, scraper.company, len(postings), len(kept))
            for p, cols, notify in kept:
                extra = f"\t{cols['seniority']}\t{cols['country']}\t{'notify' if notify else 'store'}" if cols else ""
                print(f"{feed}\t{p.company}\t{p.external_id}\t{p.title}\t{p.location}\t{p.url}{extra}")
        for w in watchers:
            for url in w["urls"]:
                try:
                    lines = watch.fetch_lines(url, w["selector"])
                except Exception:
                    logger.exception("dry-run: watch %s %s failed", w["company"], url)
                    continue
                hits = [line for line in lines if watch.relevant(line)]
                print(f"watch\t{w['company']}\t{url}\t{len(lines)} lines\t{len(hits)} relevant\t{' | '.join(hits[:5])}")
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
    report = RunReport()
    started = datetime.now(timezone.utc)
    try:
        # --company is a debugging run: neither gated nor logged (it must not delay the next full run)
        scraped = feeds if args.force or args.company else due_feeds(session, feeds, started)
        runs = [(feed, s) for feed, s in runs if feed in scraped]
        if not args.company:  # --company runs its tenant now, whatever group is due
            for feed in scraped:
                if FEEDS[feed].get("workday_groups"):
                    group = report.stats[feed]["workday_group"] = due_workday_group(session, feed)
                    runs = [(f, s) for f, s in runs if f != feed or in_rotation(feed, s, group)]
                    logger.info("%s: Workday rotation group %d of %d", feed, group, FEEDS[feed]["workday_groups"])
                runs = apply_cooldown(session, feed, runs, report)
        # retry last run's undelivered notifications before scraping adds new ones
        for feed in feeds:
            try:
                deliver_pending(session, feed, args.company, report)
            except sqlalchemy.exc.OperationalError:
                logger.critical("DB connection lost, aborting run")
                sys.exit(1)
        for feed, scraper in runs:
            try:
                run_scraper(session, scraper, seed_mode=seed_mode, feed=feed, report=report)
            except sqlalchemy.exc.OperationalError:
                logger.critical("DB connection lost, aborting run")
                session.rollback()
                sys.exit(1)
            except Exception:
                session.rollback()
                logger.exception("unhandled error running %s, skipping", scraper.company)
        if watchers and "europe_tech" in scraped:
            try:
                run_watchers(session, report, seed_mode=seed_mode, force=args.force or bool(args.company),
                             company=args.company)
            except sqlalchemy.exc.OperationalError:
                logger.critical("DB connection lost, aborting run")
                sys.exit(1)
            except Exception:
                session.rollback()
                logger.exception("unhandled error running the page watchers, skipping")
        for feed in scraped:
            if FEEDS[feed].get("flood_digest_over") is not None:
                try:
                    deliver_pending(session, feed, args.company, report)
                except sqlalchemy.exc.OperationalError:
                    logger.critical("DB connection lost, aborting run")
                    sys.exit(1)
        if not args.company:
            write_run_log(session, scraped, started, report)
    finally:
        session.close()
        try:
            notify_health_summary(report)
        except Exception:
            logger.exception("could not send the health summary")


if __name__ == "__main__":
    main()
