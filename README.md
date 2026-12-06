<p align="center">
  <img src="assets/job_dragon.png" alt="JobDragon logo" width="220">
</p>

<h1 align="center">Viserion, the job scraper</h1>

Scrapes company career pages on a schedule, dedups against SQLite, and
sends a Telegram notification for every genuinely new posting. A Streamlit
dashboard gives a browsable view of everything collected plus per-scraper
health.

## Companies tracked

Munich feed: Amazon, Microsoft, Infineon, MAN, Isar Aerospace, Celonis, Personio, Siemens,
Rohde & Schwarz, FlixBus, SAP, Google, Apple, Meta, Airbus DS, Continental,
IBM, MongoDB, Uncountable, Scalable Capital — see `scrapers/companies/`.
Europe Tech feed: ~156 companies from a registry, see [Europe Tech feed](#europe-tech-feed).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cp .env.example .env   # fill in DATABASE_URL/SQLITE_DATA_DIR, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
```

## Bring your own selectors

This project follows a **"Bring Your Own Selectors"** approach. The scraper
code contains the parsing logic and framework, but **all company-specific
targets** (API endpoints, CSS selectors, JSON field mappings, location
parameters, facet IDs) live in external config files under `targets/` that
are **not committed** to the repository.

To make the scrapers work you need to provide your own targets:

```bash
# Copy the example templates for all companies
for f in targets/*.example.json; do
  cp "$f" "targets/$(basename "$f" .example.json).json"
done

# Then fill in the actual values for each company you want to scrape:
#   vim targets/amazon.json
#   vim targets/apple.json
#   ...
```

Each `targets/<company>.json` file contains the endpoint URL, request
parameters, response field names, and (for HTML scrapers) CSS selectors
that the scraper needs. The example files (`targets/*.example.json`)
document the required schema with placeholder values — fill them with
real data from the company's career site.

See [`PLAN.md`](PLAN.md) for a detailed breakdown of what was
externalised and why.

## Running

```bash
python3 scheduler_entrypoint.py                      # one pass over every feed
python3 scheduler_entrypoint.py --feed munich        # one feed: munich | europe_tech
python3 scheduler_entrypoint.py --company mongodb    # one company (debugging)
python3 scheduler_entrypoint.py --feed munich --dry-run   # fetch + filter + print; no DB, no Telegram
```

### Feeds

Each feed notifies its own Telegram chat (`config/feeds.py`):

| Feed | Chat env var | Notes |
|---|---|---|
| `munich` | `TELEGRAM_CHAT_ID` | the original Munich feed |
| `europe_tech` | `TELEGRAM_CHAT_ID_EUROPE` | optional `TELEGRAM_THREAD_ID_EUROPE` for a forum topic; unset chat = store only, no notifications |

Health alerts go to `TELEGRAM_ADMIN_CHAT_ID` if set, else `TELEGRAM_CHAT_ID`: one
consolidated message per run (only if there's something to say) listing
scrapers that just reached 3 consecutive failures, scrapers that recovered,
and undeliverable notifications. DB-unreachable / migration-aborted alerts are
still sent immediately.

Feeds run in a fixed order, **Munich first**. Munich's scrapers use plain
`requests` and bypass the per-platform gate in `scrapers/http.py`; Workday in
particular rate-limits per client IP across all its tenants, so letting
Munich's Workday calls (Continental, Airbus) interleave with Europe's would
trip 429s for both.
`python -m notifier.clear_chat --feed <feed>` clears only that feed's chat (default `munich`).

Run it on a schedule (cron, systemd timer, etc.) for continuous polling.

## Europe Tech feed

A second feed, `europe_tech`, watches ~156 tech, quant, bank and defence
companies across Europe/UK for early-career roles. It runs after Munich and
shares the DB, health table and queue, but has its own chat
(`TELEGRAM_CHAT_ID_EUROPE`), policy and scrapers. Final coverage and open
issues: [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md).

### Setup

```bash
cp targets/europe_tech.example.json targets/europe_tech.json   # gitignored; fill in or run discovery
python3 scripts/discover_ats.py                                 # finds each company's ATS + ids
python3 scheduler_entrypoint.py --feed europe_tech --dry-run    # fetch + classify + print, no DB / Telegram
```

Set `TELEGRAM_CHAT_ID_EUROPE` (and optionally `TELEGRAM_THREAD_ID_EUROPE`) in
`.env`. `EUROPE_REGISTRY_PATH` overrides the registry location. A missing
registry makes the feed a no-op.

### Registry format (`targets/europe_tech.json`)

```json
{
  "host_limits": {"myworkdayjobs.com": [1, 6.0]},
  "companies": [
    {"slug": "acme_trading", "name": "Acme Trading", "category": "quant_trading", "tier": 1,
     "munich": false, "clearance": false, "careers_url": "https://…/careers",
     "ats": "greenhouse", "ids": {"board_token": "acmetrading"},
     "status": "verified", "verified_at": "…", "notes": "…", "locked": true}
  ]
}
```

- `host_limits`: per-host gate for `scrapers/http.py` (`[concurrency, seconds between requests]`).
- `ats` + `ids`: the adapter in `scrapers/ats.py` (`ADAPTERS`) and its constructor
  arguments (Workday: `host/tenant/site`, `applied_facets` for Europe countries,
  `request_budget`). See `targets/europe_tech.example.json` for more shapes.
- `status`: only `verified` entries with a known `ats` become scrapers
  (`targets/europe_registry.py`); `unverified`, `custom_needed`, `failed`,
  `covered`, `blocked` (set by hand: robots/ToS or bot protection, see docs/tier1_recheck.md)
  are skipped and logged.
- `category` / `tier` / `clearance` go into the classified posting.
- Page watchers (`scrapers/watch.py`, for companies without a listing API): `"ats": "watch"`
  (status `verified`, `ids: {"urls": [...], "selector": "<optional CSS>"}`), or a `"watch"` block with the
  same keys on any non-blocked entry (e.g. a programmes page next to a working ATS). Each page is fetched at
  most every `watch_interval_hours` (24, robots.txt checked); the first fetch seeds, a change sends one
  message with the added lines that carry early-career or tech keywords, other changes are only stored
  (`page_watch` table, health rows `europe_tech:watch:<slug>`, dashboard table under Scraper health).
- `locked: true` stops discovery from rewriting the entry (set it on anything fixed by hand).

### Discovery workflow

`scripts/discover_ats.py` fetches each company's careers pages (robots.txt
respected, Chromium fallback with a hard timeout), detects the ATS, probes its
public API once and writes `ats/ids/status/notes` back to the registry, plus a
report to `scripts/out/ats_report.md` (committed copy: `docs/ats_report.md`).

```bash
python3 scripts/discover_ats.py --only stripe revolut   # (re)discover some slugs
python3 scripts/discover_ats.py --skip-verified --no-browser
```

Workday rate-limits per client IP across all tenants: probes are spaced 6 s,
one per tenant, and a 429 leaves the company `unverified` instead of retrying.
Back up the registry before a full re-run; review the diff and lock good entries.

### Notify policy

Every posting is classified (`scrapers/classify.py`: seniority, role family,
country/city via `scrapers/geo.py`, remote, clearance) and filtered by
`FEEDS["europe_tech"]` in `config/feeds.py`:

| Seniority | Result |
|---|---|
| intern, working_student, placement, graduate | stored + notified |
| junior | stored + notified, `priority=2` (tagged lower priority) |
| unknown | stored, `notify_status='suppressed'` |
| experienced | not stored |

The role family then applies on top (`role_family_policy`, the stricter result wins):
software, data_ml, quant, hardware_embedded, security, it_infra, research and
controls_robotics (control engineering, automation, robotics, GNC) are notified;
engineering (mechanical, systems, test, production), product, finance_business and other are only stored
(`notify_status='suppressed'`), never dropped.

Postings with no Europe/UK location are dropped unless the adapter's request is
already region-filtered. Jobs already announced in the Munich chat are stored but
not re-sent. A company's first successful fetch is stored silently (auto-seed).
More than 15 new jobs in one run go out as one grouped digest. The feed runs at
most every 3 hours (`min_interval_hours`).

## Dashboard

```bash
docker compose up -d --build dashboard   # depends on the db service, see below
```

Streamlit UI at `http://localhost:8501`. A "Feed" switch picks `munich` (default,
unchanged view) or `europe_tech` (extra seniority / role family / country / category /
tier filters); the "Scraper health" section shows each feed's scrapers incl.
`seeded_at` and whether the last run was incomplete.

## Database

SQLite (`DATABASE_URL`, WAL mode). The scheduler runs on the host; the
dashboard container bind-mounts the same file (`SQLITE_DATA_DIR`).

### Schema migrations

`init_db()` runs `db/migrate.py` on every start, keyed on `PRAGMA user_version`.
Schema v1 (feeds) rebuilds `job_postings` so dedup is per feed —
`UNIQUE(feed, company, external_id)` — and keeps every existing row as
`feed='munich'`. Before touching anything it writes a verified copy to
`<db>.bak-<UTC timestamp>`; if the backup fails, the run aborts with the DB
untouched (and a SYSTEM health alert). The step runs in one transaction, so a
failure mid-way rolls back completely. Later runs are no-ops.

Schema v2 adds the nullable `scraper_health.last_incomplete` (why the last run
didn't count for deactivation; NULL = counted). Same backup + transaction; a
v0 DB goes through v1 then v2 in one start.

Schema v3 adds the nullable `scraper_health.last_full_pass_at` (incremental
fetch, below). Same backup + transaction.

Incremental fetch (europe_tech only): adapters whose listing is newest first
(Workday, Oracle, IBM) stop paging at a page whose postings were all already
returned since the last full attempt (kept or dropped by the policy). Such a run
never counts toward deactivation; a full attempt (every page, up to the page
cap / request budget) is made at least every `full_pass_hours` (24) per company,
and only complete full passes count as "missed". Munich is not affected.

Schema v4 adds `run_log.workday_group`: europe_tech's Workday tenants are split
into `workday_groups` (3) groups by `crc32(slug) % 3` and each run fetches only
the group after the last logged one, so a tenant is visited every 3rd run
(~9 h). Skipped tenants aren't run at all (health untouched). `--company` runs
its tenant immediately; `--dry-run` logs which group is due and fetches only it.

Schema v5 adds the `run_host_stats` table: requests, 429s, 5xx and Retry-After
seconds per run, feed and platform host (Europe adapters only; Munich uses plain
`requests`), shown in the dashboard ("HTTP load per host"). If a host answered
429 to more than half of its requests in the last 2 europe_tech runs
(`host_cooldown_after_runs`), the next run skips its scrapers (marked
incomplete, no deactivation) and the health summary says so once.

Schema v6 adds `scraper_health.last_full_attempt_at` and `seen_ids` (JSON list
of external ids returned since that attempt), which drive the incremental
fetch above. Before v6 it compared pages with stored postings only and timed
full passes on completed ones, so it saved nothing (T26).

### Notification queue

Every new posting row gets a `notify_status`: `pending` (to send), `sent`
(Telegram confirmed it; `notified_at` set), `seeded` (stored by a seed run)
or `suppressed` (already announced in another feed via `skip_if_notified_in`,
or outside the feed's notify policy). Rows are committed as `pending` before
any send, and each run first retries the feed's `pending` rows, so an unset
chat, a Telegram outage or exhausted 429 retries delay notifications instead
of losing them. Rows pending for more than 7 days go out as one digest.

A message Telegram rejects *for itself* (non-retryable 4xx such as unparseable
HTML) is skipped so it can't block the queue; after 3 rejections it becomes
`failed` (reason in `send_error`) and is listed in the health summary.
Chat-wide 4xx errors (bot removed from the chat, chat/topic not found, bad
token) are treated like outages: everything stays `pending`.

### Job lifecycle

`last_seen_at` / `missed_runs` / `is_active`: a posting absent from N (3)
consecutive successful runs is marked inactive (it reactivates silently if it
returns). A run doesn't count when it returned 0 jobs, dropped more than 50%
vs the scraper's previous run, or hit a page cap — it's logged instead.

### Feed seeding

`--seed` / `SEED_MODE=true` apply to the selected feed(s): `--seed --feed europe_tech`.
The Europe feed also auto-seeds per company: a company's first successful
fetch (`scraper_health.seeded_at` is NULL) is stored silently, so a fresh
deploy or a newly added company never floods the chat. Munich keeps its
explicit-seed-only behaviour.

### Resetting the database

After recreating the DB (e.g. `docker compose down -v && docker compose up -d`,
or a password/port change), the first run has no prior rows to dedup against,
so every job scraped looks "new" and would normally flood Telegram with one
notification per posting.

Run once in seed mode first to populate the DB silently, then switch back to
normal runs:

```bash
SEED_MODE=true python3 scheduler_entrypoint.py
# or: python3 scheduler_entrypoint.py --seed

python3 scheduler_entrypoint.py   # normal hourly run from here on
```

Seed mode still fetches, dedups, and inserts postings, and still updates
`scraper_health` normally — it only suppresses the per-job Telegram
notification. Scraper-health failure alerts are never suppressed.

## Deploy & rollback

The first scheduler run after deploying the feeds branch migrates the DB to
schema v6 (see above) and leaves `jobs.db.bak-<timestamp>` next to it (the 5
newest backups are kept).

**The migration is one-way for older code**: pre-feeds code (`main` before
this branch) inserts with `ON CONFLICT (company, external_id)`, a constraint
that no longer exists, so every scraper would fail. To roll back:

```bash
# stop the cron/timer first so nothing writes during the restore
cd /opt/job_scraper/viserion
git checkout <previous commit>
cp data/jobs.db data/jobs.db.v1-aside            # keep what the new code collected
cp data/jobs.db.bak-<timestamp> data/jobs.db     # pre-migration copy
rm -f data/jobs.db-wal data/jobs.db-shm          # stale WAL files belong to the v1 DB
```

Postings collected between the migration and the rollback are only in the
`v1-aside` copy.

Rolling back only the Europe feed is simpler: unset `TELEGRAM_CHAT_ID_EUROPE`
(store only) or move `targets/europe_tech.json` away (feed becomes a no-op).
Munich is unaffected either way. Older feeds code (schema v1–v5) runs fine on a v6
DB; it just doesn't write the newer columns.

### Scheduling

One hourly entry drives both feeds. Munich runs every time; `europe_tech`
runs only when its last logged run started at least `min_interval_hours`
(config/feeds.py, default 3) ago, so it runs about every 3 hours. Pending
notifications of every feed are retried on every run either way. `--force`
ignores the interval; `--company` runs are neither gated nor logged.

Both feeds share one SQLite file, so wrap runs in a `flock` (`-w` waits for
a running pass instead of skipping):

```cron
0 * * * *  cd /opt/job_scraper/viserion && flock -w 1800 /tmp/viserion.lock .venv/bin/python scheduler_entrypoint.py >> logs/scheduler.log 2>&1
```

Alternative: a systemd timer (same command, same lock). Use one or the other, not both.

```ini
# /etc/systemd/system/viserion.service
[Unit]
Description=Viserion job scraper (all feeds)

[Service]
Type=oneshot
WorkingDirectory=/opt/job_scraper/viserion
ExecStart=/usr/bin/flock -w 1800 /tmp/viserion.lock /opt/job_scraper/viserion/.venv/bin/python scheduler_entrypoint.py

# /etc/systemd/system/viserion.timer
[Unit]
Description=Run Viserion hourly

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
```

Enable with `systemctl daemon-reload && systemctl enable --now viserion.timer`;
logs: `journalctl -u viserion`.

Every full run writes one `run_log` row per feed it scraped (start/end,
scrapers ok/failed, postings fetched/kept/new, messages sent); rows older than
30 days are pruned at the end of each run:

```bash
sqlite3 data/jobs.db "SELECT * FROM run_log ORDER BY id DESC LIMIT 10"
```

## CI / CD

Two GitHub Actions workflows:

| Workflow | Trigger | What it does |
|---|---|---|
| **Test** (`.github/workflows/test.yml`) | Push to `main` | Runs every `test/test_*.py` (temp/in-memory SQLite, fixtures, mocked Telegram; no network) |
| **Deploy** (`.github/workflows/deploy.yml`) | Manual (`workflow_dispatch`) | SSHes into the production server, pulls the latest code, and runs `deploy/deploy.sh` to rebuild the dashboard container |

Testing is automatic on every push. Deployment is manual — use the
GitHub Actions UI to trigger a deploy when you want to ship changes.
