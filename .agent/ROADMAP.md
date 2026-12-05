# Europe Tech feed: task queue for the autonomous loop

Each loop iteration takes the FIRST task marked `- [ ]`, finishes it, and marks it.
Markers:
- `- [ ]` open
- `- [x]` done. Add an indented line under it: `  - done: <short sha> <one-line note>`
- `- [!]` blocked. Add an indented line: `  - blocked: <exact reason and what would unblock it>`.
  The loop skips blocked tasks. Never mark a task blocked just because it is hard;
  only for things you truly cannot do (missing credentials, a site that cannot be
  reached after the retries described in RULES.md, a hard-constraint conflict).

If a task is too big for one iteration, finish a coherent, tested slice, commit it,
and split the remainder into a new `- [ ]` task directly below (with a clear scope).

Background for all tasks: README.md, the status note at the end of this file,
.agent/DECISIONS.md (decisions already made; follow them).

---

## Stage A: sync and the Phase 4 checkpoint

- [x] T01 Integrate any work that exists outside this branch
  - done: ba9ce4b merged local feature/europe-phase5 (geo.locate); browser hard timeout added; all 8 discovery fixes tested
  - `git fetch origin`. If `origin/feature/europe-phase5` exists, merge it into
    feature/europe-feed (resolve conflicts, keep all tests green), then delete
    nothing; just note the merge.
  - Check whether these discovery fixes are already in scripts/discover_ats.py; implement
    whichever are missing, with tests in test/test_discover.py:
    unconfirmed slug guesses are dropped; Workday probes that hit 429 are kept as
    "unverified"; the largest confirmed board wins; the browser fallback can neither
    hang nor crash (hard timeout); URL fallback paths are tried when the registry URL
    fails; Personio's .com domain is tried; dead hosts (DNS/connect failure) are
    skipped; boards with fewer than 5 jobs are flagged.

- [x] T02 Full discovery run and ATS report
  - done: 60a0c6d 77 verified / 4 unverified / 70 custom_needed / 5 failed; tier 1+2 55/104 (52%); docs/ats_report.md
  - Run scripts/discover_ats.py over all companies in targets/europe_tech.json
    (create it from the example if missing ONLY if a full company list exists
    somewhere in the repo or targets/; otherwise mark blocked: the 157-company list
    must be provided).
  - Produce scripts/out/ats_report.md: counts per ATS; verified / unverified /
    custom_needed / failed per tier; the custom_needed and failed companies by tier
    with their detected platform. Copy it to docs/ats_report.md and commit that copy
    (scripts/out/ is gitignored).
  - Workday 429s: respect the per-host gate; if Workday tenants stay rate-limited,
    leave them "unverified" and add a follow-up task to re-verify them at the end.

## Stage B: make the feed work end to end with the adapters that exist

- [x] T03 Phase 5a: classifiers (scrapers/classify.py, pure functions, no network)
  - done: 3f3c643 scrapers/classify.py (seniority, role_family, classify); 71 table cases in test/test_classify.py
  - seniority: intern, working_student, placement, graduate, junior, experienced,
    unknown. Title first, then description when present. EN/DE/FR/IT/ES/NL/PL terms:
    Praktikum/Praktikant, Werkstudent, stage/stagiaire, tirocinio/stage,
    prácticas/becario, stagiair, staż/praktykant, industrial placement, year in
    industry, graduate/trainee/graduate programme, new grad, early careers, summer
    analyst/associate, off-cycle, spring week, apprenticeship/Ausbildung/duales Studium.
    experienced = senior/sr/lead/principal/staff/manager/director/head of/VP/
    Associate Director/"x+ years". False positives to handle: "Associate" at banks is
    not entry level; "Senior Working Student" is a working student; "graduate degree
    required" in a description is not a graduate role.
  - role_family: software, data_ml, quant, hardware_embedded, security, it_infra,
    product, research, finance_business, other.
  - country/city via scrapers/geo.py over every posting.locations entry (ISO-2,
    comma-joined); remote (adapter value, else "remote" in location text);
    requires_clearance (registry "clearance" flag OR SC/DV/security clearance/
    Sicherheitsüberprüfung/habilitation keywords); category/tier from the registry.
  - Table-driven tests with at least 60 realistic titles across those languages,
    including the false positives. New test file registered in CI.

- [x] T04 Phase 5b: notify policy + registry wiring
  - done: 1336bc2 apply_policy + targets/europe_registry.py (76 scrapers from the real registry); test_europe_feed
  - Policy for europe_tech (keys in config/feeds.py, read by the scheduler):
    intern/working_student/placement/graduate → stored, notified; junior → stored,
    notified, lower priority (store a priority value for Phase 6); experienced →
    not stored; unknown → stored with notify_status "suppressed"; postings with no
    Europe/UK location → dropped unless the adapter is region_prefiltered.
  - The deactivation guard and scraper_health.last_job_count use the count after
    this filter.
  - Registry loader (e.g. targets/europe_registry.py): reads targets/europe_tech.json
    (path configurable; missing file = feed is a no-op), keeps entries with status
    "verified" and an ats that has an adapter, builds it from entry["ids"], applies
    host_limits to the HTTP client's per-host gate, logs and skips the rest. Plug it
    into FEED_SCRAPERS["europe_tech"]; Munich still always runs first.
  - --company and --dry-run work for europe_tech.
  - Tests: loader (verified, custom_needed, unknown ats, missing file); end-to-end
    europe_tech run on fixtures + temp DB (auto-seed first run; then new intern →
    pending, senior → not stored, unknown → suppressed); Munich-unchanged regression.

- [x] T05 Phase 6: Europe message format and flood digest
  - done: 9951c74 format_europe_job + flood_digest_over=15 digest; europe_tech delivers once per run in main()
  - HTML-escaped Telegram message for europe_tech: company (+ tier/category tag),
    title, seniority tag (junior visibly lower priority), city/country, remote,
    clearance flag, link. Munich's format must not change.
  - Flood control: if a run would send more than N (config, default 15) messages to
    one chat, send one grouped digest instead (grouped by company, links included,
    split under Telegram's 4096-char limit); jobs in it become "sent" only after
    Telegram confirms each digest message.
  - Tests for format, escaping, splitting and the digest threshold.

- [x] T06 Phase 7: scheduling, interval gate, run logs
  - done: b26b1cf min_interval_hours (europe_tech 3) gated on run_log; run_log per run+feed, 30 days; README cron + systemd
  - Per-feed minimum interval (config; europe_tech default 3h, munich unchanged: every
    run) so the single hourly cron can drive both feeds.
  - A run log table or file: per run and feed: start/end, scrapers ok/failed,
    postings fetched/kept/new, messages sent; keep 30 days.
  - D2 default (see DECISIONS.md): README gets the final flock cron line(s) and an
    equivalent systemd timer as an alternative. Do not touch any server.

- [x] T07 Live dry run of both feeds (local, no Telegram)
  - done: 2108de2 munich identical main 639 / branch 639 (MAN 500 on both); europe 76 scrapers, 0 crashes; fixed greenhouse metadata locations (cloudflare) + barclays facet
  - Using a throwaway local DB (never data/jobs.db of production), run
    `python scheduler_entrypoint.py --dry-run` for munich and europe_tech.
  - Munich identity check: run the munich dry run on `main` (git worktree) and on this
    branch; the sets of (company, external_id) must be identical. Record both counts in
    the done note. A difference is a hard-constraint failure: fix it before anything else.
  - Fix any adapter that crashes or returns 0 for a verified company (or downgrade it
    to unverified with a note).

## Stage C: coverage (custom adapters), in this order

For every adapter: built on scrapers/http.py, Europe filtering, early-career search
terms where the platform supports search, verified live against at least one real
company, anonymized fixtures + tests in test/test_ats_adapters.py, registry entries
updated (status verified) for the companies it covers. Respect robots.txt.

- [x] T08 Personio XML adapter
  - done: 1a4cf68 ats.Personio (ids subdomain/tld/country); live 1komma5grad 354 postings; no registry company is on Personio today (Agile Robots board 404)
- [x] T09 Workable adapter
  - done: 2189dda ats.Workable (ids account, widget API); live starling-bank 45 / huggingface 9; no registry company is on Workable today
- [x] T10 Teamtailor adapter (an RSS endpoint was found on KNDS UK)
  - done: 2c90016 ats.Teamtailor (ids subdomain, jobs.rss); live kndsuk 14 (all GB) / polestar 15; registry now loads 77 scrapers
- [x] T11 Europe Workday adapters for Airbus, Microsoft, SAP, IBM (D1: fresh Europe
  entries on the new client; do NOT modify the disabled Munich scrapers). Microsoft/IBM
  may not be Workday: use whatever their careers site really uses (Eightfold, custom API).
  - done: 217d25b New ats.IbmCareers (ibm 268); SAP = SmartRecruiters SAPITBusinessSysteme (1352); Microsoft eightfold per Europe country (229); Airbus workerSubType facets. Registry loads 80
- [x] T12 iCIMS adapter (SIG, Arm, Booking.com)
  - done: 75913a9 ats.Icims (Jibe /api/jobs: SIG 269, Booking.com 120) + ats.TalentBrew (Arm 161, Europe country pages); registry loads 83
- [x] T13 Avature adapter (Goldman Sachs, Bank of America); per-company config is fine
  - done: 8751060 Neither uses Avature publicly: ats.GoldmanHigher (GS GraphQL, Europe filter, 224) + ats.BofaCareers (servlets, 2085 / 85 Europe); registry loads 85
- [x] T14 SuccessFactors adapter (Deutsche Börse, Hensoldt)
  - done: 198bfea ats.SuccessFactors RMK /search/ (Hensoldt 481, CFM 21, QinetiQ 180) + ats.JobShop (Deutsche Börse 145); registry loads 89
- [x] T15 Beesite adapter (Deutsche Bank)
  - done: d625dda ats.Beesite (api-deutschebank.beesite.de /search 1849 + /graduatesearch 67); dry run kept 1155/1916; registry loads 90
- [x] T16 Taleo adapter (Société Générale)
  - done: 1d39d52 Taleo only redirects: ats.SgCareers (careers site Quantum search via token + proxy, 1056 docs = 994 offers); dry run kept 497; registry loads 91
- [!] T17 Meta (Playwright, last). If Playwright cannot run headless here, mark blocked.
  - blocked: metacareers.com/robots.txt opens with "Collection of data on Facebook through automated means is prohibited unless you have express written permission" (facebook.com/apps/site_scraping_tos_terms.php). Paths (/jobs, /graphql, /jobsearch/sitemap.xml) aren't disallowed and headless Playwright works here, but scraping against an explicit ToS ban is an owner decision. Unblock: owner confirms permission/accepts it; then build ats.Meta (sitemap /jobsearch/sitemap.xml or the page's graphql all_jobs, Europe filter), Munich scrapers/companies/meta.py untouched (D1).
- [x] T18 Re-run discovery for everything still unverified or failed (incl. Workday
  tenants that were rate-limited in T02: Salesforce, State Street;
  BlackRock unverified with 248 jobs: confirm its site); update docs/ats_report.md with the final
  coverage numbers (best effort, reported; target 75% of tier 1+2).
  - done: d207837 Salesforce/State Street/BlackRock verified (workday, locked); Qube, Da Vinci, BNP, BMW, Google still failed; tier 1+2 68/104 (65%), registry loads 94

## Stage D: finish

- [x] T19 Phase 8: dashboard: add the europe_tech feed (filter by feed, seniority,
  country, category/tier; scraper health per feed incl. seeded_at and incomplete runs).
  Munich view must keep working.
  - done: 6312115 feed switch (munich default, unchanged columns) + seniority/country/category/tier filters; health table per feed; schema v2 last_incomplete; test_dashboard (AppTest)
- [x] T20 Phase 9: remaining tests; every test file registered in CI; whole suite green.
  - done: 549fe34 all 11 test files already in CI; added geo.locate/europe_country table (19 locations) to test_classify; suite green
- [x] T21 Phase 10: docs and final report
  - done: 548ef9c README "Europe Tech feed" (setup, registry, discovery, notify policy) + v2/rollback notes; docs/FINAL_REPORT.md
  - README: Europe feed setup, registry format, discovery workflow, notify policy,
    deploy + rollback, scheduling.
  - docs/FINAL_REPORT.md: what was built, coverage table, known gaps, open risks
    (incl. the robots.txt finding below), and the exact deploy steps for the owner.
- [x] T22 Final verification: full test suite; T07's live dry runs again; Munich identity
  check again; then write .agent/DONE with a 10-line summary.
  - done: suite green; munich main 689 = branch 689 (diff empty); europe 94 scrapers, 93 ran, 5905 kept; blackrock 429; .agent/DONE written

---

## Stage E: lighter on the sites (added 2026-12-05)

Goal: fewer requests per run and visible rate-limit data, so production never needs
proxies. Same rules as before: Munich must not change (prove it), suite green, no network
in tests. Free public proxy lists are out of scope: never add them.

- [x] T23 Incremental fetch for date-sorted adapters
  - Adapters whose listing is sorted newest first (Workday with its sort, Oracle with
    sortBy=POSTING_DATES_DESC, Eightfold/IBM/others if their API sorts by date) stop
    paging once a whole page contains only external_ids already stored for that
    feed+company (and still active). Pass the known ids in from the scheduler; adapters
    stay pure (no DB access inside scrapers/ats.py).
  - An early stop is NOT incomplete and must not trip the deactivation guard: postings
    not fetched because of an early stop must not count as missed (missed_runs) either.
    Design it so a job only counts as missed when the adapter really saw the full listing,
    and test exactly that.
  - Keep a periodic full pass (config, default once every 24 h per company) so
    deactivation still works.
  - Tests with fixtures: early stop after a page of known ids; full pass when due; no
    false deactivation.
  - done: Workday/Oracle/IBM `incremental`; scheduler passes stored active ids unless a full pass is due
    (FEEDS europe_tech full_pass_hours=24, scraper_health.last_full_pass_at, schema v3); early-stopped runs
    skip deactivation + last_job_count; tests in test_ats_adapters + test_europe_feed.incremental
- [x] T24 Spread Workday tenants across runs
  - europe_tech Workday tenants are split into N groups (config, default 3) by a stable
    hash of the company slug; each europe_tech run fetches one group in rotation (state
    from run_log), so every tenant is still visited at least once every N runs. Tier 1
    tenants may be visited every run (config flag). Non-Workday adapters unaffected.
  - Health/deactivation must not treat a skipped tenant as a failed or empty run.
  - --company still runs that tenant immediately; --dry-run shows which group is due.
  - Tests for the rotation, the tier-1 override and the health interaction.
  - done: FEEDS europe_tech workday_groups=3 / workday_tier1_every_run=False; crc32(slug) % N; due group =
    last logged run_log.workday_group + 1 (schema v4 column); skipped tenants not run at all; --company bypasses;
    --dry-run logs + fetches only the due group; test_europe_feed.rotation + test_migration v4
- [x] T25 Rate-limit telemetry and per-host cool-down
  - scrapers/http.py counts per host per run: requests, 429s, 5xx, total Retry-After
    seconds waited. Store them per run (run_log column or a small run_host_stats table,
    migration with backup like v1/v2) and show them in the dashboard health view.
  - If a host returned 429 on more than half of its requests in K consecutive runs
    (default K=2), skip that host for the next run (cool-down), mark those scrapers
    incomplete (no deactivation), and mention it once in the consolidated health alert.
  - Tests: counters, cool-down trigger and release, alert text.
  - done: scrapers/http.py counters per gate key (take_stats); run_host_stats table (schema v5) per run+feed+host;
    FEEDS europe_tech host_cooldown_after_runs=2; scheduler apply_cooldown; health summary "Host cool-down";
    dashboard "HTTP load per host" table; tests in test_http.counters, test_europe_feed.cooldown, test_dashboard, test_migration
- [x] T26 Final verification again
  - Whole suite; live dry runs of both feeds as in T07/T22; Munich identity check on main
    vs branch; report total HTTP requests per feed per run before (from T22's numbers if
    available, else measure on the parent commit) and after Stage E.
  - Update docs/FINAL_REPORT.md (new "Load on the sites" section) and README; then write
    .agent/DONE again.
  - done: suite green; Munich main 685 vs branch 688 (3 MAN ids, MAN flips 49/52 on the same code = site);
    europe requests/run 751 -> 682 (dry) / 682, 693 (real, temp DB); Workday 98 -> 29/39, 429s 12 -> 0/9;
    incremental saved 0 (see T27); FINAL_REPORT "Load on the sites" + README v4/v5; .agent/DONE written
- [x] T27 (proposed by T26, owner to confirm: delete .agent/DONE to run it) Make incremental fetch effective
  - Measured in T26: 0 requests saved. (1) known_ids = stored postings only, so pages with dropped
    rows (senior/non-Europe) never match: pass ids SEEN in the last run instead (store them per
    feed+company, e.g. a small table or a column, migration with backup). (2) Tenants that always hit
    the page cap / request budget (jpmorgan_chase, leonardo, citi, lockheed_martin_uk) never set
    last_full_pass_at, so every run is a "full pass": base "full pass due" on the last full ATTEMPT.
  - Deactivation must still only count runs that saw the full listing (keep T23's tests green).
  - Measure again like T26 (.agent/tmp/t26/count_run.py, two real runs on a temp DB).
  - done: scraper_health.seen_ids + last_full_attempt_at (schema v6, commit 99c7910); known_ids = ids seen since
    the last full attempt. Two real temp-DB runs: 685 -> 561 requests; Oracle 137 -> 2 (JPMC 100->1, IBM 37->1);
    non-Workday 656 -> 519. Leonardo --company early-stopped but still 15 (one first page per keyword x facet).
    Eightfold (citi, lockheed_martin_uk, 100 each) isn't incremental: biggest remaining load.

## Status note carried over (2026-12-03)

- Workday rate-limits per client IP across all companies on the platform; requests are
  gated per platform domain. Microsoft and Airbus 429s are rate limiting, not blocking.
- Oracle paging is only stable with sortBy=POSTING_DATES_DESC.
- Workday search on Airbus: `intern` is fuzzy (returns the capped 2000); quoted
  "internship", graduate, werkstudent and praktikum are precise. Big tenants also need
  country facets.
- robots.txt disallows the Google careers results page and the root of
  jobs.infineon.com, both fetched by the existing MUNICH scrapers. Do not change Munich;
  list it in FINAL_REPORT.md as an owner decision.
- First discovery run (before fixes): 72 verified, 70 custom_needed, 7 failed,
  7 unverified (~50% of tier 1+2 covered).

---

## Stage F: tech-only notifications and more coverage (added 2026-12-05, after Stage E)

Run these only after T23-T26 are done (they come later in the file, so the loop already
does that). Same rules: Munich must not change, suite green, no network in tests,
robots.txt respected. Owner decisions: Google and Meta are OUT (robots.txt / ToS); never
build them. For any new site, read its robots.txt AND the terms/notice on its careers
pages: if they explicitly prohibit automated collection, mark that company blocked with
the quote and move on.

- [x] T27 Notify only tech roles (role-family policy)
  - Done 2026-12-05: role_family_policy in config/feeds.py, stricter of the two wins in apply_policy.
    classify.role_family fixed first (tech/technology, SW, GPU, compiler, IA, Strats, antenna, verification,
    technical support, ...) plus a new last-resort "engineering" family (notified). On the T27 temp DB
    (1353 notify-eligible): tech families 428 -> 623; other 530 -> 346, finance_business 374 -> 363.
  - config/feeds.py europe_tech gets "role_family_policy", applied together with
    seniority_policy (the stricter outcome wins): notify = software, data_ml, quant,
    hardware_embedded, security, it_infra, research; store (notify_status "suppressed") =
    product, finance_business, other. Nothing is dropped because of role family.
  - Before changing anything, measure on the T22/T26 dry-run data (or a fresh dry run)
    how many currently-notified postings fall in each role_family, and spot-check 40
    random "other"/"finance_business" titles: if real tech roles land there (e.g.
    "Technology Analyst", "Engineering Intern", "Strats", "Quant Developer"), fix
    classify.role_family first, with table tests. Report the before/after counts.
  - Dashboard: role_family filter. Tests for the policy combination.

- [x] T28 Recheck tier-1 companies marked custom_needed or failed, by hand
  - done: 6fe0585 Resolved (registry only, no code): NVIDIA + Morgan Stanley (Eightfold), Optiver +
    QRT (Greenhouse), G-Research (Workday). Blocked: Citadel, Citadel Securities (Cloudflare), DeepMind
    (Google Careers). Lockheed Martin UK got Europe locations (88 postings, 13 requests). docs/tier1_recheck.md.
    Tier 1 57% -> 70%, tier 1+2 65% -> 70%. Two Sigma uses Avature like Bloomberg (T30 adapter covers both).
  - Amazon/AWS, Apple, Bloomberg, CedarDB, Citadel, Citadel Securities, D. E. Shaw,
    G-Research, Google DeepMind, Morgan Stanley, NVIDIA, Optiver, Quantum Systems,
    Two Sigma, Qube Research & Technologies (skip Google and Meta).
  - For each: open the careers/early-careers pages, follow the "view jobs" links and the
    network calls the page makes (Playwright if needed) to find where the listings really
    come from. Many showcase sites embed a supported ATS (e.g. DeepMind may be on
    Greenhouse, NVIDIA on Workday): if so, update the registry entry (ats, ids, status
    verified, locked true) with no new code.
  - Write the outcome per company to docs/tier1_recheck.md: resolved (ATS + ids),
    needs a dedicated adapter (what API was found), watcher only (no listing API, few
    seasonal programs), or blocked (robots/ToS quote). Update docs/ats_report.md counts.

- [x] T29 Dedicated adapters: Amazon, Apple
  - Done 2026-12-05: ats.AmazonJobs ("amazon"): amazon.jobs search.json, 28 Europe ISO-3 countries server-side +
    early-career terms, budget 25 (live 708 postings / 18 requests, 600 kept). Apple BLOCKED: apple.com site terms
    prohibit robots/page-scrape (quote in docs/tier1_recheck.md). Tier 1 29/40, tier 1+2 74/104 (71%).
  - Skip any already resolved by T28. Use the site's own JSON endpoint found in T28
    (e.g. the search API the careers page calls), Europe filtering server-side where the
    API allows (country/location params), early-career terms where it supports search,
    request budget per run like Workday, fixtures + tests, registry verified + locked.
- [x] T30 Dedicated adapters: NVIDIA (if T28 didn't resolve it), Bloomberg
  - Done 2026-12-05, no code: NVIDIA was resolved in T28 (Eightfold). Bloomberg and Two Sigma (same Avature
    adapter) BLOCKED: their careers footers link site terms that ban robots/scrapers/data mining (quotes in
    docs/tier1_recheck.md). Registry blocked + locked (local). Tier 1 still 29/40; custom_needed 48 -> 46.
  - Same requirements as T29.
- [x] T31 Dedicated adapters: Rheinmetall, KNDS Deutschland
  - Done 2026-12-05: ats.RheinmetallJobs ("rheinmetall"): rheinmetall.com /api/en/search/job, 5 early-career
    entry levels (203); server-side paging overlaps, so it re-pages with equivalent filters until it has `hits`
    (live 203/203, ~60 s, budget 70). KNDS Deutschland = SuccessFactors jobs.knds.de (284; fixed the shared
    SuccessFactors total regex + slug-city fallback); KNDS UK split into its own knds_uk entry (teamtailor).
  - Same requirements as T29. KNDS Deutschland must cover the German entities (today only
    the KNDS UK Teamtailor board is covered); keep the UK board as its own entry.
- [x] T32 Dedicated adapters: BAE Systems, Saab, Quantum Systems
  - Done 2026-12-05: ats.SaabCareers ("saab"): saab.com/career/job-opportunities renders all jobs server-side;
    ?country= per European option (8 requests, 501 postings). ats.BaeJobsearch ("bae"): jobsearch.baesystems.com
    (FacetWP, outside the Incapsula-protected www site), 15 early-career level facets, 33 jobs / 4 pages.
    Quantum Systems = Recruitee quantumsystemsgmbh (registry only, 217). classify: Swedish/Finnish intern words.
  - Same requirements as T29. BAE returned HTTP 403 to discovery: if the only way in is
    defeating bot protection, mark blocked with the reason instead (no evasion tricks).
- [x] T33 Page-change watcher for companies without a listing API
  - Done 2026-12-05: scrapers/watch.py + scheduler run_watchers (after the feed's scrapers, only when europe_tech
    runs; watch_interval_hours 24), page_watch table (schema v7), one message per changed URL with the added
    early-career/tech lines, dashboard table. 11 watchers (registry, local): cedardb (ats watch) + "watch" blocks
    on d_e_shaw, jane_street, millennium, balyasny, iabg, ohb, diehl_defence, rolls_royce, nomura, abn_amro.
  - New lightweight "watch" adapter: registry entries with "ats": "watch" and ids
    {"urls": [...], optional "selector" (CSS) to limit the region}. Daily at most
    (own min interval, default 24 h), polite (robots, per-host gate).
  - Normalise the page (or the selector's region) to text, hash it, keep state in a small
    table (migration with backup, like the others). First fetch seeds silently. On change,
    send ONE message to the europe_tech chat: company, URL, and the added lines that
    contain early-career or tech keywords (classify's vocabularies); if none of the added
    lines match, store the change without notifying (noise from dates, cookie banners).
  - Add registry entries (watch) for the quant firms and other T28 "watcher only"
    companies (student/graduate programme pages), and for tier-3 custom_needed companies
    where a programmes page exists. Show watchers in the dashboard health view.
  - Tests: normalisation stability, seed, change with/without relevant lines, selector.

- [x] T34 Final verification (Stage F)
  - done: suite green (12); Munich main 685 vs branch 688 (3 MAN ids, main's own code gave MAN 49 then 52 = site);
    europe dry 98 scrapers, 97 ran, 7121 kept (702 notify vs 1832 by seniority alone), 788 requests, g_research 429;
    11 watchers OK; FINAL_REPORT coverage/defence/notify/watchers/blocked sections; .agent/DONE written
  - As T26: whole suite, live dry runs of both feeds, Munich identity check on main vs
    branch. Update docs/FINAL_REPORT.md: new coverage table (tier 1/2/3 and a defence
    row), notify counts before/after T27, list of watchers, blocked companies with
    reasons. Then write .agent/DONE again.
