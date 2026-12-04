You are one iteration of an autonomous loop building the Europe Tech feed of Viserion.

1. Orient (keep it short):
   - `git status` must be clean and the branch must be feature/europe-feed.
     If there are uncommitted changes left by a crashed iteration, inspect them:
     keep and finish them if they belong to the current task, otherwise `git stash`.
   - `git pull --ff-only origin feature/europe-feed`.
   - Read .agent/DECISIONS.md, the last ~40 lines of .agent/JOURNAL.md, and
     .agent/ROADMAP.md.
2. Pick the FIRST task marked `- [ ]` in .agent/ROADMAP.md. Work only on that task.
   If none is left, write .agent/DONE (if T22 hasn't) and stop.
3. Do the task properly: read the code it touches, implement, add tests, run the whole
   suite (see RULES.md), fix until green.
4. Update .agent/ROADMAP.md (mark `[x]` with the done note, or `[!]` with the blocked
   reason, or split the remainder into a new task) and append to .agent/JOURNAL.md:
   `## <UTC timestamp> <task id>` + 3-8 lines: what changed, test results, anything the
   next iteration must know, any decision you made where the task was ambiguous.
5. Commit everything for this task (code + ROADMAP + JOURNAL) and
   `git push origin feature/europe-feed`.
6. Stop. Do not start the next task; the loop starts a fresh iteration for it.

If you hit something that would break a hard rule in RULES.md, don't do it: mark the
task blocked with the reason, commit, push, stop.
