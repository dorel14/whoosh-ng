---
name: cov-round
description: Start one coverage round - pick the least-covered modules not already touched by an open PR, then delegate the tests to the test-writer agent. Use when asked to raise coverage or do a coverage batch.
---

1. Refresh data only if `.coverage` is older than the last merge into `dev` (costs ~3 min):
   `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --cov --cov-report= `
2. Pick targets:
   `.venv/Scripts/python.exe .claude/skills/cov-round/cov_targets.py 15`
   Choose 3-6 modules from one area (one PR per area). Skip modules needing a real model or network.
3. Create the worktree yourself:
   `git worktree add ../whoosh-NG-wt/<short> -b test/coverage-<area> origin/dev`
4. Launch ONE `test-writer` agent (no parallel agents). Prompt, 2 lines:
   `Worktree ../whoosh-NG-wt/<short>, branch test/coverage-<area>.`
   `Targets: <module paths>. Goal: >=90 % each, fix real bugs found.`
5. Read its report. Push and open the PR to `dev` yourself when the user asked for it. Do not poll CI.
