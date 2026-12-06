# Europe Tech feed: final report

Branch `feature/europe-feed` (not merged, not deployed). Built by the autonomous
loop, tasks T01–T34 in `.agent/ROADMAP.md`, log in `.agent/JOURNAL.md`.

## What was built

- **Feeds**: `config/feeds.py` defines `munich` (unchanged) and `europe_tech`, each
  with its own Telegram chat. Dedup is per feed (`UNIQUE(feed, company, external_id)`).
  Munich always runs first.
- **DB**: schema migrations v1 (feeds), v2 (`scraper_health.last_incomplete`), v3
  (`last_full_pass_at`), v4 (`run_log.workday_group`), v5 (`run_host_stats`), v6
  (`scraper_health.seen_ids`, `last_full_attempt_at`), v7 (`page_watch`), each
  behind a verified `<db>.bak-<timestamp>` backup (5 kept) and one transaction.
- **Reliable delivery**: notification queue (`pending` → `sent` only after Telegram
  confirms), retries every run, 7-day digest, per-chat throttle (~3.1 s, honors 429),
  HTML escaping (Munich too), consolidated health alerts with recovery messages.
- **Job lifecycle**: inactive after 3 missed successful runs; a run doesn't count if it
  returned 0, dropped > 50 %, hit a page cap or was incomplete.
- **HTTP client** `scrapers/http.py`: per-host gate, backoff, Retry-After, robots.txt.
- **Adapters** `scrapers/ats.py` (24): greenhouse, ashby, lever, workday, smartrecruiters,
  recruitee, oracle, eightfold, personio, workable, teamtailor, icims, talentbrew,
  successfactors, jobshop, beesite, ibm, goldman, bofa, sgcareers, amazon, rheinmetall,
  saab, bae.
- **Page watchers** `scrapers/watch.py` (T33): daily, robots-checked fetch of programme
  pages without a listing API; normalised text diff, only added early-career/tech lines
  are notified (once), first fetch seeds silently.
- **Registry + discovery**: `targets/europe_tech.json` (gitignored),
  `targets/europe_registry.py`, `scripts/discover_ats.py`, report `docs/ats_report.md`.
- **Classifier** `scrapers/classify.py` + `scrapers/geo.py`: seniority in EN/DE/FR/IT/ES/NL/PL,
  role family, country/city, remote, clearance. Notify policy in `config/feeds.py`:
  seniority policy + role-family policy (T27), the stricter wins, so only tech roles notify.
- **Europe messages**: company + tier/category, seniority tag, location, remote,
  clearance, link; > 15 new jobs per run → grouped digest split under 4096 chars.
- **Scheduling**: per-feed `min_interval_hours` (europe_tech 3 h) over one hourly cron
  with `flock`; `run_log` table (30 days).
- **Dashboard**: feed switch, Europe filters, per-feed scraper health.
- **Tests**: 12 files in `test/`, all in CI (`.github/workflows/test.yml`), no network.

## Coverage (registry + docs/ats_report.md, 2026-12-05, after T34)

| group | companies | verified with adapter | + page watcher only | custom_needed | blocked | failed |
|---|---|---|---|---|---|---|
| tier 1 | 40 | 30 (75 %) | 2 (CedarDB, D. E. Shaw) | 2 (D. E. Shaw, Meta) | 6 | 1 (Google) |
| tier 2 | 64 | 46 (71 %) | 1 (Millennium) | 17 | 0 | 1 |
| tier 3 | 53 | 29 (54 %) | 7 | 22 | 0 | 2 |
| **tier 1+2** | **104** | **76 (73 %)** | 3 | 19 | 6 | 2 |
| defence (all tiers) | 28 | 21 (75 %) | 4 (IABG, Diehl, Rolls-Royce, OHB) | 7 | 0 | 0 |

Before Stage F (T22): tier 1 23/40 (57 %), tier 1+2 68/104 (65 %). Target 75 % of
tier 1+2 (best effort): **missed by 2 points**; tier 1 alone reaches 75 %. CedarDB has no
listing at all (mailto only), so it is counted as watched, not as an adapter. The registry
loads 98 scrapers + 11 watchers.

## Final verification (T34, 2026-12-05)

- **Tests**: all 12 files green, as in CI.
- **Munich identity** (main worktree vs this branch, minutes apart, no Telegram):
  685 vs 688 (company, external_id). The only difference is 3 MAN ids; `main`'s own code
  returned MAN 49 in the check and 52 a few minutes later, and the MAN scraper is
  byte-identical on both branches (only optional `JobPosting` fields were added), so the
  MAN site varies between calls (same finding as T26). The other 13 companies are identical.
- **europe_tech dry run** (empty temp DB, Workday group 0 due): 98 scrapers, 97 ran,
  29 643 fetched, 7 121 kept (702 notify / 6 419 store), 788 requests on the wire.
  0 kept: JetBrains, Miro (genuinely nothing junior in Europe, as before). G-Research failed
  on its first Workday request with 429 (per-IP Workday rate limit; it verified in T28),
  plus 429s on Lloyds (4) and Lockheed's Eightfold (2) that the retries absorbed. In a
  real run that is a failed/incomplete run (health alert after 3), nothing is deactivated.
  The dry run has no stored state, so incremental fetch (T27) is off; real runs are lower.
- **Watchers**: all 11 fetched and parsed (no failures).

## Notifications: before / after the tech-only policy (T27)

| measured on | notify-eligible by seniority (old policy) | notified after T27 | stored instead |
|---|---|---|---|
| T27 temp DB (Stage E registry) | 1 353 | 623 (tech families) | 730 |
| T34 dry run (current registry, 98 scrapers) | 1 832 | 702 | 1 130 |

Families notified: software, data_ml, quant, hardware_embedded, security, it_infra,
research, controls_robotics. engineering (mechanical / systems / test / production, owner
decision 2026-12-05) / product / finance_business / other are stored only (dashboard).
The counts above were measured with engineering still notified, so real numbers are lower.
Nothing is dropped because of the role family.

## Page watchers (T33)

Daily, robots.txt checked, first fetch silent. Notifies only added lines matching
early-career/tech vocabularies.

| company | tier | page |
|---|---|---|
| CedarDB | 1 | cedardb.com/about/ (selector `main, .footer__top`) |
| D. E. Shaw | 1 | deshaw.com/careers |
| Jane Street | 1 | janestreet.com/join-jane-street/programs-and-events/ (in addition to Greenhouse) |
| Millennium | 2 | mlp.com/careers/students/ |
| Balyasny | 3 | bamfunds.com/careers |
| IABG | 3 | iabg.de/karriere/ |
| Diehl Defence | 3 | diehl.com/career/ |
| Rolls-Royce | 3 | careers.rolls-royce.com/united-kingdom/students-and-graduates |
| OHB | 3 | ohb.de/karriere |
| Nomura | 3 | nomura.com/careers/ |
| ABN AMRO | 3 | abnamro.com/en/careers |

## Blocked companies (not scraped, by rule)

| company | tier | reason |
|---|---|---|
| Google, Google DeepMind | 1 | owner decision (robots.txt disallows the Google Careers results page); DeepMind's "open roles" go to Google Careers |
| Meta | 1 | owner decision: metacareers.com states "Collection of data on Facebook through automated means is prohibited unless you have express written permission" |
| Apple | 1 | apple.com site terms: "You may not use any "deep-link", "page-scrape", "robot", "spider" or other automatic device ... to access, acquire, copy or monitor any portion of the Site" |
| Bloomberg | 1 | bloomberg.com/notices/tos: "You shall not use or attempt to use any "scraper," "robot," "bot," "spider," "data mining," ..." |
| Two Sigma | 1 | twosigma.com/legal-disclosures: "You may not use any data mining, robots or similar data gathering and extraction programs or methods ..." |
| Citadel, Citadel Securities | 1 | Cloudflare bot challenge (HTTP 403), own site, no public API: not circumvented |
| BAE Systems www/careers sites | 2 | Incapsula challenge: not touched; covered via jobsearch.baesystems.com instead |
| Rheinmetall TalentLink | – | robots.txt `Disallow: /`: not used; covered via rheinmetall.com instead |

**For the owner to confirm** (proceeded, generic copyright clause only, no robots/scraping
wording): KNDS (knds.com imprint), Saab (legal notice bans commercial reuse), BAE Systems
(www terms).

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
  and every run is treated as a full pass. Fixed in T27 (ids seen in the last run, full pass
  based on the last full attempt): two real temp-DB runs went 685 -> 561 requests, Oracle 137 -> 2.
- **Biggest remaining consumers per run**: Eightfold 200 (Citi, Lockheed, page cap,
  not incremental), Oracle 137, Deutsche Börse 102, Microsoft 50, Greenhouse 40.
- **Munich**: 55 requests per run, code unchanged (not in `run_host_stats`: Munich
  scrapers use plain `requests`).

Munich identity check (main vs branch, same time): 685 vs 688 (company, external_id); the
only difference is 3 MAN ids. Re-running MAN alone, the *same* branch code returned 49 and
then 52 postings, so the MAN site varies from call to call (it also returned HTTP 500 in T07).
The other 13 Munich companies are identical.

## Known gaps

- **Not covered, tier 1**: D. E. Shaw (watcher only), Meta and Google (owner decision),
  plus the blocked companies above.
- **Not covered, tier 2**: Confluent, DuckDB Labs, Exasol, HSBC, Hugging Face, Klarna,
  LSEG, Marshall Wace, Millennium (watcher), Oracle, Personio, Revolut, Rohde & Schwarz,
  Stark Defence, Trade Republic, UBS, Zalando (custom); Da Vinci (failed).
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
8. First real run (migrates v0 → v7, Europe companies auto-seed silently):
   `.venv/bin/python scheduler_entrypoint.py`. Check `logs/scheduler.log` and
   `sqlite3 data/jobs.db "SELECT * FROM run_log ORDER BY id DESC LIMIT 4"`.
9. Install the hourly `flock` cron line (or the systemd timer) from README "Scheduling".
10. Redeploy the dashboard (GitHub Actions "Deploy" workflow).

Rollback: README "Deploy & rollback" (restore the backup, check out the previous
commit, remove stale WAL files). To switch only Europe off: unset
`TELEGRAM_CHAT_ID_EUROPE` or move `targets/europe_tech.json` away.
