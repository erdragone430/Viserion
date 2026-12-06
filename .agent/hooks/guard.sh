#!/usr/bin/env bash
# PreToolUse guard for the autonomous loop. Exit 2 = block the tool call (stderr goes to Claude).
# Defense in depth: RULES.md tells the agent the same things; this makes the dangerous ones impossible.
set -u
input=$(cat)
tool=$(printf '%s' "$input" | python3 -c 'import sys,json; print(json.load(sys.stdin).get("tool_name",""))' 2>/dev/null)
field() { printf '%s' "$input" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_input',{}).get('$1','') or '')" 2>/dev/null; }

block() { echo "BLOCKED by .agent/hooks/guard.sh: $1" >&2; exit 2; }

case "$tool" in
  Bash)
    cmd=$(field command)
    # normalise whitespace for matching
    c=$(printf '%s' "$cmd" | tr '\n\t' '  ' | tr -s ' ')

    # --- git: never touch main, never force, never rewrite
    if [[ "$c" =~ git[^\;\&\|]*push ]]; then
      [[ "$c" =~ (--force|[[:space:]]-f([[:space:]]|$)|--force-with-lease|--delete|[[:space:]]:[a-zA-Z]) ]] && block "force/delete push is not allowed"
      [[ "$c" =~ (^|[[:space:]:/])main([[:space:]]|$) ]] && block "pushing to main is not allowed"
      [[ "$c" =~ --all|--mirror|--tags ]] && block "only 'git push origin feature/europe-feed' is allowed"
    fi
    [[ "$c" =~ git[[:space:]]+(checkout|switch)[[:space:]]+(-[bBC][[:space:]]+)?main([[:space:]]|$) ]] && block "don't switch to main; use 'git worktree add /tmp/viserion-main main' to compare"
    [[ "$c" =~ git[[:space:]]+(branch|update-ref)[^\;\&\|]*(-D|-d|-f|--force)[^\;\&\|]*main ]] && block "don't modify the main branch"
    [[ "$c" =~ git[[:space:]]+reset[^\;\&\|]*--hard[^\;\&\|]*(origin/)?main ]] && block "don't reset to main"
    [[ "$c" =~ git[[:space:]]+filter-(branch|repo) ]] && block "history rewriting is not allowed"

    # --- deploy / servers
    [[ "$c" =~ gh[[:space:]]+(workflow|run)[[:space:]] ]] && block "triggering GitHub workflows (deploy) is not allowed"
    [[ "$c" =~ gh[[:space:]]+(pr[[:space:]]+merge|repo[[:space:]]+(delete|edit)|api[^\;\&\|]*-X[[:space:]]*(POST|PUT|PATCH|DELETE)) ]] && block "this gh command is not allowed"
    [[ "$c" =~ (^|[[:space:];&|])(ssh|scp|rsync|sftp)[[:space:]] ]] && block "no remote shells or copies to servers"
    [[ "$c" =~ deploy/deploy\.sh ]] && block "deploying is not allowed"

    # --- production data
    [[ "$c" =~ /opt/job_scraper ]] && block "production paths are off limits"

    # --- telegram: no live sends from the shell
    [[ "$c" =~ api\.telegram\.org ]] && block "no direct Telegram API calls; tests must mock Telegram"

    # --- destructive deletes outside the repo/tmp
    if [[ "$c" =~ (^|[[:space:];&|])rm[[:space:]]+-[a-zA-Z]*[rR] ]]; then
      [[ "$c" =~ rm[[:space:]]+-[a-zA-Z]*[[:space:]]+(/|~|\$HOME|\.\.)([[:space:]]|$|/) && ! "$c" =~ rm[[:space:]]+-[a-zA-Z]*[[:space:]]+/tmp/ ]] && block "recursive delete outside the repo or /tmp"
      [[ "$c" =~ rm[[:space:]]+-[a-zA-Z]*[[:space:]]+(\.git|\.agent|\.)([[:space:]]|$|/) ]] && block "don't delete .git, .agent or the repo"
    fi
    ;;
  Write|Edit|MultiEdit|NotebookEdit)
    p=$(field file_path); [[ -z "$p" ]] && p=$(field notebook_path)
    [[ "$p" == /opt/job_scraper* ]] && block "production paths are off limits"
    [[ "$p" =~ (^|/)\.env($|\.) && ! "$p" =~ \.env\.example$ ]] && block "don't write .env files"
    [[ "$p" =~ /\.git/ ]] && block "don't edit .git internals"
    [[ "$p" =~ \.agent/hooks/|\.agent/claude-settings\.json|scripts/agent_loop\.sh ]] && block "the loop's own guard/settings/script are owner-only"
    ;;
  Read)
    p=$(field file_path)
    [[ "$p" =~ (^|/)\.env($|\.) && ! "$p" =~ \.env\.example$ ]] && block "don't read .env (secrets)"
    ;;
esac
exit 0
