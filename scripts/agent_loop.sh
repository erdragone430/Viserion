#!/usr/bin/env bash
# Autonomous build loop for the Europe Tech feed.
#
# Runs Claude Code headless, one task of .agent/ROADMAP.md per iteration (fresh context each
# time), until every task is done or blocked, .agent/DONE exists, or you create .agent/STOP.
#
#   scripts/agent_loop.sh            # start (run it inside tmux/screen, or with caffeinate on macOS)
#   touch .agent/STOP                # stop after the current iteration
#   tail -f .agent/logs/loop.log     # follow progress
#
# Env knobs: MAX_ITER (60), MAX_TURNS (300), ITER_TIMEOUT seconds (10800), PAUSE seconds (20),
#            LIMIT_WAIT seconds (1800) and MAX_LIMIT_WAITS (16) for usage/rate limits,
#            MODEL (unset = your default), NOTIFY_CMD (command run with one message argument).
set -uo pipefail

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "run inside the viserion repo"; exit 1; }
cd "$ROOT"
BRANCH=feature/europe-feed
MAX_ITER=${MAX_ITER:-60}
MAX_TURNS=${MAX_TURNS:-300}
ITER_TIMEOUT=${ITER_TIMEOUT:-10800}
PAUSE=${PAUSE:-20}
LIMIT_WAIT=${LIMIT_WAIT:-1800}        # seconds to wait when Claude is rate/usage limited
MAX_LIMIT_WAITS=${MAX_LIMIT_WAITS:-16}  # 16 x 30 min = give up after ~8 h
LOGDIR=.agent/logs
mkdir -p "$LOGDIR" .agent/tmp
LOG=$LOGDIR/loop.log

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
notify() {
  log "NOTIFY: $1"
  if [[ -n "${NOTIFY_CMD:-}" ]]; then $NOTIFY_CMD "$1" || true
  elif command -v osascript >/dev/null; then osascript -e "display notification \"${1//\"/}\" with title \"Viserion loop\"" || true
  elif command -v notify-send >/dev/null; then notify-send "Viserion loop" "$1" || true
  fi
}
open_tasks() { grep -cE '^- \[ \]' .agent/ROADMAP.md || true; }

# ---------- preflight
command -v claude >/dev/null || { echo "Claude Code (claude) not found in PATH"; exit 1; }
command -v python3 >/dev/null || { echo "python3 not found"; exit 1; }
[[ "$(git branch --show-current)" == "$BRANCH" ]] || { echo "check out $BRANCH first"; exit 1; }
[[ -z "$(git status --porcelain)" ]] || { echo "working tree not clean; commit or stash first"; git status --short; exit 1; }
chmod +x .agent/hooks/guard.sh
if ! mkdir .agent/tmp/loop.lock 2>/dev/null; then echo "another loop is running (remove .agent/tmp/loop.lock if not)"; exit 1; fi
trap 'rmdir .agent/tmp/loop.lock 2>/dev/null' EXIT

TIMEOUT_BIN=$(command -v timeout || command -v gtimeout || true)

# Isolate the agent from production and from real Telegram chats. python-dotenv does not
# override variables that already exist, so these win over anything in .env.
export DATABASE_URL="sqlite:///$ROOT/.agent/tmp/dev.db"
export SQLITE_DATA_DIR="$ROOT/.agent/tmp"
export TELEGRAM_BOT_TOKEN="" TELEGRAM_CHAT_ID="" TELEGRAM_CHAT_ID_EUROPE="" \
       TELEGRAM_THREAD_ID_EUROPE="" TELEGRAM_ADMIN_CHAT_ID=""

log "loop start on $(git rev-parse --short HEAD); open tasks: $(open_tasks)"
no_progress=0; failures=0; limit_waits=0

for ((i = 1; i <= MAX_ITER; i++)); do
  [[ -f .agent/STOP ]] && { notify "Stopped by .agent/STOP after $((i-1)) iterations"; rm -f .agent/STOP; exit 0; }
  [[ -f .agent/DONE ]] && { notify "Project done. See .agent/DONE and docs/FINAL_REPORT.md"; exit 0; }
  if [[ "$(open_tasks)" == "0" ]]; then
    blocked=$(grep -cE '^- \[!\]' .agent/ROADMAP.md || true)
    notify "No open tasks left ($blocked blocked). See .agent/ROADMAP.md"; exit 0
  fi

  before_head=$(git rev-parse HEAD); before_open=$(open_tasks)
  task=$(grep -m1 -E '^- \[ \]' .agent/ROADMAP.md | cut -c7- | cut -c1-80)
  ilog="$LOGDIR/iter-$(date +%Y%m%d-%H%M%S)-$i.jsonl"
  log "iteration $i: $task"

  args=(-p "$(cat .agent/LOOP_PROMPT.md)"
        --append-system-prompt-file .agent/RULES.md
        --settings .agent/claude-settings.json
        --permission-mode bypassPermissions
        --max-turns "$MAX_TURNS"
        --output-format stream-json --verbose)
  [[ -n "${MODEL:-}" ]] && args+=(--model "$MODEL")

  started=$(date +%s)
  if [[ -n "$TIMEOUT_BIN" ]]; then "$TIMEOUT_BIN" "$ITER_TIMEOUT" claude "${args[@]}" >"$ilog" 2>&1; rc=$?
  else claude "${args[@]}" >"$ilog" 2>&1; rc=$?; fi
  took=$(( $(date +%s) - started ))
  log "iteration $i exit $rc after ${took}s; log $ilog"

  if (( rc != 0 )); then
    # what Claude Code said: the final "result" event, or the last non-JSON line
    why=$( (grep '"type":"result"' "$ilog" | tail -1 | python3 -c 'import sys,json
try: d=json.loads(sys.stdin.read()); print(d.get("result") or d.get("subtype") or "")
except Exception: pass') 2>/dev/null)
    [[ -z "$why" ]] && why=$(grep -v '^{' "$ilog" | grep -v '^[[:space:]]*$' | tail -1)
    why=$(printf '%s' "$why" | tr '\n' ' ' | cut -c1-200)
    log "reason: ${why:-unknown}"
    if printf '%s' "$why" | grep -qiE 'log ?in|logged out|authenticat|unauthori[sz]ed|invalid api key|oauth'; then
      notify "Claude Code is not logged in ($why). Run 'claude' once, log in, then restart the loop."; exit 1
    fi
    # usage limit / rate limit / overload, or anything that dies within 2 minutes: wait, don't count it
    if printf '%s' "$why" | grep -qiE 'limit|resets|rate|overload|429|529|capacity|credit|quota' || (( took < 120 )); then
      limit_waits=$((limit_waits + 1))
      if (( limit_waits > MAX_LIMIT_WAITS )); then
        notify "Still unavailable after $MAX_LIMIT_WAITS waits ($why); stopping. Last log: $ilog"; exit 1
      fi
      (( limit_waits == 1 )) && notify "Paused: ${why:-Claude Code exited early}. Retrying every $((LIMIT_WAIT / 60)) min."
      [[ -n "$(git status --porcelain)" ]] && git stash push -u -m "loop iter $i leftovers" >/dev/null 2>&1 \
        && log "stashed leftovers of iteration $i (git stash list)"
      log "waiting ${LIMIT_WAIT}s before retrying (wait $limit_waits/$MAX_LIMIT_WAITS)"
      sleep "$LIMIT_WAIT"; i=$((i - 1)); continue
    fi
  fi
  limit_waits=0

  # leave the tree clean for the next iteration even if this one crashed mid-way
  if [[ -n "$(git status --porcelain)" ]]; then
    git stash push -u -m "loop iter $i leftovers" >/dev/null 2>&1 && log "stashed leftovers of iteration $i (git stash list)"
  fi
  if [[ "$(git branch --show-current)" != "$BRANCH" ]]; then
    git checkout -q "$BRANCH" && log "switched back to $BRANCH"
  fi

  if (( rc != 0 )); then failures=$((failures + 1)); else failures=0; fi
  if [[ "$(git rev-parse HEAD)" == "$before_head" && "$(open_tasks)" == "$before_open" ]]; then
    no_progress=$((no_progress + 1))
  else
    no_progress=0
    log "now at $(git rev-parse --short HEAD); open tasks: $(open_tasks)"
  fi

  if (( failures >= 3 )); then notify "3 failed iterations in a row; stopping. Last log: $ilog"; exit 1; fi
  if (( no_progress >= 3 )); then notify "No progress in 3 iterations (stuck on: $task); stopping. Last log: $ilog"; exit 1; fi
  sleep "$PAUSE"
done
notify "Reached MAX_ITER=$MAX_ITER; open tasks: $(open_tasks)"
