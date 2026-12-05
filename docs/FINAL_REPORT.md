# Europe Tech feed: final report

Branch `feature/europe-feed` (not merged, not deployed). Built by the autonomous
loop, tasks T01–T26 in `.agent/ROADMAP.md`, log in `.agent/JOURNAL.md`.

## What was built

- **Feeds**: `config/feeds.py` defines `munich` (unchanged) and `europe_tech`, each
  with its own Telegram chat. Dedup is per feed (`UNIQUE(feed, company, external_id)`).
  Munich always runs first.
- **DB**: schema migrations v1 (feeds), v2 (`scraper_health.last_incomplete`), v3
  (`last_full_pass_at`), v4 (`run_log.workday_group`), v5 (`run_host_stats`), each
  behind a verified `<db>.bak-<timestamp>` backup (5 kept) and one transaction.
- **Reliable delivery**: notification queue (`pending` → `sent` only after Telegram
  confirms), retries every run, 7-day digest, per-chat throttle (~3.1 s, honors 429),
  HTML escaping (Munich too), consolidated health alerts with recovery messages.
- **Job lifecycle**: inactive after 3 missed successful runs; a run doesn't count if it
  returned 0, dropped > 50 %, hit a page cap or was incomplete.
- **HTTP client** `scrapers/http.py`: per-host gate, backoff, Retry-After, robots.txt.
- **Adapters** `scrapers/ats.py` (20): greenhouse, ashby, lever, workday, smartrecruiters,
  recruitee, oracle, eightfold, personio, workable, teamtailor, icims, talentbrew,
  successfactors, jobshop, beesite, ibm, goldman, bofa, sgcareers.
- **Registry + discovery**: `targets/europe_tech.json` (gitignored),
  `targets/europe_registry.py`, `scripts/discover_ats.py`, report `docs/ats_report.md`.
- **Classifier** `scrapers/classify.py` + `scrapers/geo.py`: seniority in EN/DE/FR/IT/ES/NL/PL,
  role family, country/city, remote, clearance. Notify policy in `config/feeds.py`.
- **Europe messages**: company + tier/category, seniority tag, location, remote,
  clearance, link; > 15 new jobs per run → grouped digest split under 4096 chars.
- **Scheduling**: per-feed `min_interval_hours` (europe_tech 3 h) over one hourly cron
  with `flock`; `run_log` table (30 days).
- **Dashboard**: feed switch, Europe filters, per-feed scraper health.
- **Tests**: 11 files in `test/`, all in CI (`.github/workflows/test.yml`), no network.

## Coverage (docs/ats_report.md, 2026-12-04)

| tier | companies | verified with adapter | custom_needed | failed |
|---|---|---|---|---|
| 1 | 40 | 23 (57 %) | 15 | 2 |
| 2 | 64 | 45 (70 %) | 18 | 1 |
| 3 | 52 | 26 (50 %) | 24 | 2 |
| **1+2** | **104** | **68 (65 %)** | 33 | 3 |

Target was 75 % of tier 1+2 (best effort): **missed by ~10 points**. The registry
loads 94 scrapers. Final live dry run (T22, 2026-12-04): Munich 689 postings, identical set of
(company, external_id) on `main` and on this branch (T07: 639, also identical); europe_tech
94 scrapers, 93 ran, 28 750 fetched, 5 905 kept (1 293 notify / 4 612 store). BlackRock failed
and Salesforce/State Street stopped early, all on Workday 429 (per-IP rate limit late in the run,
not adapter bugs; State Street's 40 partial postings had none in Europe).

## Load on the sites (Stage E, measured 2026-12-05)

Every HTTP request on the wire (incl. retries) counted per host by a harness around
`scheduler_entrypoint.py`, same registry (94 scrapers), same machine, runs ~5 min apart.
"Before" = parent commit of Stage E (aa3e876); "after" = this branch.

| europe_tech run | scrapers run | requests | Workday requests | Workday 429s | kept |
|---|---|---|---|---|---|
| before, dry run | 94 | 751 | 98 (9 tenants) | 12 (State Street 9, BlackRock 3) | 5 901 |
| after, dry run (Workday group 0) | 88 | 682 | 29 (3 tenants) | 0 | 5 376 |
| after, real run 1 on a temp DB (group 0) | 88 | 682 | 29 | 0 | 5 375 stored |
| after, real run 2, `--force` (group 1, incremental on) | 88 | 693 | 39 | 9 (BlackRock 5, MBDA 4) | – |

- **Workday rotation works**: Workday load per run drops from ~98 to ~30–40 requests
  (each tenant every 3rd run, still ≤ 15 requests per visit). Total requests per run
  −8 to −9 %, because Workday was only 13 % of the load.
- **Telemetry is exact**: `run_host_stats` summed to 682 for real run 1, the same as the
  independent wire count. The cool-down didn't trigger (no host had > 50 % 429s in 2 runs).
- **Incremental fetch saved nothing yet**: Oracle 137 = 137 requests, IBM 3 = 3, Leonardo
  (`--company`, Workday) 15 = 15. Two causes: (1) `known_ids` are only *stored* postings, so
  a page that also has dropped rows (senior / non-Europe) never counts as known (Uber,
  JPMorgan); (2) tenants that always hit the page cap or the request budget (JPMorgan Chase,
  Leonardo, Citi, Lockheed) never complete a "full pass", so `last_full_pass_at` stays NULL
  and every run is treated as a full pass. Proposed fix: ROADMAP T27.
- **Biggest remaining consumers per run**: Eightfold 200 (Citi, Lockheed, page cap,
  not incremental), Oracle 137, Deutsche Börse 102, Microsoft 50, Greenhouse 40.
- **Munich**: 55 requests per run, code unchanged (not in `run_host_stats`: Munich
  scrapers use plain `requests`).

Munich identity check (main vs branch, same time): 685 vs 688 (company, external_id); the
only difference is 3 MAN ids. Re-running MAN alone, the *same* branch code returned 49 and
then 52 postings, so the MAN site varies from call to call (it also returned HTTP 500 in T07).
The other 13 Munich companies are identical.

## Known gaps

- **Not covered, tier 1**: Amazon/AWS, Apple, Bloomberg, CedarDB, Citadel, Citadel
  Securities, D. E. Shaw, G-Research, Google DeepMind, Meta, Morgan Stanley, NVIDIA,
  Optiver, Quantum Systems, Two Sigma (custom sites); Google, Qube RT (failed).
- **Not covered, tier 2**: BAE Systems, Confluent, DuckDB Labs, Exasol, HSBC, Hugging
  Face, Klarna, LSEG, Marshall Wace, Millennium, Oracle, Personio, Revolut, Rohde &
  Schwarz, Stark Defence, Trade Republic, UBS, Zalando (custom); Da Vinci (failed).
  Tier 3 list: `docs/ats_report.md`.
- **Failed in discovery**: Qube RT, Da Vinci, BMW (connection errors / timeout),
  BNP Paribas (403), Google (robots, see below).
- **Tiny boards** (< 5 jobs, maybe not the main board): JetBrains, Mako, Quadrature,
  Polars, Thales.
- **State Street** (Workday) has no Europe country facets (the facet probe hit 429); it
  works via keywords + the geo filter, re-capture the facets later.
- **Meta** (T17) blocked: see risks.

## Open risks / owner decisions

1. **Meta ToS**: `metacareers.com/robots.txt` doesn't disallow `/jobs` or `/graphql`, but
   opens with "Collection of data on Facebook through automated means is prohibited unless
   you have express written permission". Not built. The Munich `meta` scraper (disabled)
   is in the same position. Decide whether to accept this; then T17 can be built.
2. **robots.txt vs existing Munich scrapers**: robots.txt disallows the Google careers
   results page and the root of `jobs.infineon.com`, both fetched by the **Munich**
   scrapers. Left unchanged (Munich must not change); your call whether to keep them.
3. **Workday rate limits** are per client IP across all tenants. Europe keeps 6 s spacing
   and 15 requests per tenant per run; if Munich's Workday scrapers grow, both feeds can
   trip 429s (then runs are marked incomplete, nothing is deactivated).
4. **Custom adapters** (goldman, bofa, sgcareers, beesite, jobshop, ibm, talentbrew) use
   undocumented site APIs and can break silently on redesign; the health alerts
   (3 consecutive failures) and the 0-jobs / > 50 % drop guard are the safety net.
5. **The registry is gitignored**: `targets/europe_tech.json` exists only locally and must
   be copied to the server by hand; losing it makes the feed a no-op.
6. **One-way migration**: pre-feeds `main` code fails on a v1/v2 DB. Rollback =
   restore the `.bak-<timestamp>` file (README "Deploy & rollback").

## Deploy steps (for the owner; the loop deployed nothing)

1. Review and merge `feature/europe-feed` into `main` (PR).
2. On the server, stop the scheduler (comment out the cron line / `systemctl stop viserion.timer`).
3. Extra safety copy: `cp data/jobs.db data/jobs.db.pre-europe` (the migration also writes
   its own verified backup).
4. `git pull` in `/opt/job_scraper/viserion`, then `.venv/bin/pip install -r requirements.txt`.
5. Copy the local `targets/europe_tech.json` to the server's `targets/` (scp, not git).
6. Add to `.env`: `TELEGRAM_CHAT_ID_EUROPE` (and optionally `TELEGRAM_THREAD_ID_EUROPE`,
   `TELEGRAM_ADMIN_CHAT_ID`). Leaving the Europe chat unset = store only.
7. Check without side effects: `.venv/bin/python scheduler_entrypoint.py --feed europe_tech --dry-run`.
8. First real run (migrates v0 → v5, Europe companies auto-seed silently):
   `.venv/bin/python scheduler_entrypoint.py`. Check `logs/scheduler.log` and
   `sqlite3 data/jobs.db "SELECT * FROM run_log ORDER BY id DESC LIMIT 4"`.
9. Install the hourly `flock` cron line (or the systemd timer) from README "Scheduling".
10. Redeploy the dashboard (GitHub Actions "Deploy" workflow).

Rollback: README "Deploy & rollback" (restore the backup, check out the previous
commit, remove stale WAL files). To switch only Europe off: unset
`TELEGRAM_CHAT_ID_EUROPE` or move `targets/europe_tech.json` away.
