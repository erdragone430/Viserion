# Decisions already made by the owner (follow them; don't re-ask)

- Auto-seed: each company's first successful europe_tech fetch is stored silently
  (seeded_at on the `europe_tech:<company>` health row, set even with 0 jobs kept).
- Migration: verified backup `<db>.bak-<timestamp>` first, abort if it fails, keep 5.
- HTML escaping applies to Munich messages too (already done).
- Health alerts: consolidated per-run alert with recovery messages, threshold 3, both feeds.
- Telegram throttle: per chat_id ~3.1 s between messages, honor 429 retry_after.
- Delivery queue: pending → sent only after Telegram confirms; pending retried every run;
  pending > 7 days goes out as one digest; non-retryable message-specific 4xx → failed
  after 3 attempts; 429/5xx/network/chat-wide 4xx keep the queue pending.
- Deactivation guard: a run doesn't count if it returned 0, dropped > 50%, hit the page
  cap, or was incomplete.
- Run order: Munich always before Europe (Munich's Workday calls bypass the rate gate).
- Workday (Europe): early-career keywords deduped by job path + Europe country facets;
  15 requests per tenant per run (hitting it = incomplete run); 6 s spacing.
- D1: the five disabled Munich scrapers are treated as broken. Build fresh Europe adapters
  (Airbus, Microsoft, SAP, IBM; Meta last with Playwright). Don't touch the Munich versions.
- D2 (prod schedule), decided by default: one hourly cron entry wrapped in
  `flock -w 1800 /tmp/viserion.lock` running all feeds; europe_tech throttled by its own
  minimum interval (T06). Document a systemd timer alternative. The owner applies it.
- Custom scrapers, decided by default, in this order: Personio XML, Workable, Teamtailor,
  Europe Workday set (D1), iCIMS, Avature, SuccessFactors, Beesite, Taleo, Meta.
- Coverage target 75% of tier 1+2: best effort, reported, not a blocker.
- Notify policy: see ROADMAP T04.
- Munich must behave exactly as before. Always.
- Lockheed Martin UK (added 2026-12-05, part of T28): its Eightfold entry
  (lockheedmartin.eightfold.ai) has no location filter, so it pages the global board
  (6721 jobs, mostly US) and hits the page cap. In T28, add server-side Europe location
  filters the way Microsoft's Eightfold entry does (UK first, plus any European LM sites the
  API exposes), confirm with a live fetch that UK postings come back in a few requests with
  no page cap, update the registry entry and fixtures.
- Task ids: the roadmap has two "T27" lines. The one "proposed by T26" is the incremental-fetch
  fix (call it T26b in commits and the journal); "T27 Notify only tech roles" is Stage F.
