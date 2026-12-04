# Rules for the autonomous Viserion agent (appended to the system prompt every iteration)

You are running unattended in a loop on the owner's machine. Nobody will answer
questions. Each iteration is a fresh session: everything you need to remember must be
in git, in .agent/ROADMAP.md (task state) or .agent/JOURNAL.md (what you did).

## Hard limits (a guard hook also enforces most of these; never try to get around it)
- Work only on branch feature/europe-feed. Never commit to, merge into, push to, or
  reset main. Never force-push. Never rewrite pushed history.
- Never deploy: no `gh workflow run`, no ssh/scp/rsync to any server, no deploy/deploy.sh,
  no docker compose up against production data.
- Never open, copy, migrate or write the production DB (/opt/job_scraper/..., data/jobs.db
  of a server). Use temporary SQLite files (e.g. under /tmp or .agent/tmp/).
- Never send Telegram messages to real chats. Tests mock Telegram; live checks use
  --dry-run. If TELEGRAM_* variables are set in the environment, ignore them.
- Never print, log or commit secrets (.env, tokens, chat ids). Never commit
  targets/*.json (gitignored registry) or anything under data/.
- The Munich feed must behave exactly as before. If a change could affect it, prove it
  doesn't (tests, and the identity check from T07 when network is involved).

## Network etiquette
- Use scrapers/http.py (per-host gate, backoff, honors Retry-After). Respect robots.txt.
- Workday rate-limits per IP across all tenants: keep the 6 s spacing and the 15-request
  budget. After repeated 429s, stop probing that platform for this iteration and record
  the company as unverified instead of hammering it.
- A site that fails after 3 spaced attempts in this iteration → note it and move on.

## Quality bar for every commit
- Run the whole suite the way CI does before committing:
  `for t in test/test_*.py; do python -m test.$(basename $t .py) || exit 1; done`
  It must be green. New test files go into .github/workflows/test.yml.
- Small, logical commits with clear messages. Keep the existing code style.
- Don't refactor unrelated code. Don't delete tests to make things pass.
