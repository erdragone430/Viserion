# Journal of the autonomous loop

Newest entries at the bottom. Each iteration appends one entry.

## 2026-12-04 setup
Loop set up. State at start: feature/europe-feed at 3b248e3 (Phases 1-3 done, discovery
script committed). Discovery fixes from 2026-12-03 and any Phase 5 work were not on
GitHub when the loop was created: T01 handles both.

## 2026-12-04T15:09Z T01
- origin/feature/europe-phase5 doesn't exist, but there is a LOCAL branch with the same name (worktree
  ../viserion-phase5, clean) holding one commit, d140dfe (geo.locate()). I merged it; there were no conflicts.
- Discovery fixes: 7 of 8 were already in scripts/discover_ats.py. The missing one was the hard timeout on the
  browser fallback: fetch_rendered now runs in a child process (`--render URL`, own process group, SIGKILL after
  RENDER_TIMEOUT=90s; a crash or bad output becomes a note). test_discover now covers all 8 fixes, offline.
- Test env fix: agent_loop.sh exports empty TELEGRAM_* and a persistent DATABASE_URL (.agent/tmp/dev.db), which
  broke the tests' os.environ.setdefault (test_clear_chat failed). Tests now force sqlite :memory: and fake Telegram values.
- Run tests with .venv/bin/python (there's no `python` on PATH outside the venv). The whole suite is green.
- Guard hook: a Bash call that has a "+" anywhere and also uploads to the remote counts as a force push and is
  blocked. Upload to the remote in its own Bash call.
