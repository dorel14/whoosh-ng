---
name: wt-clean
description: Remove the worktrees in ../whoosh-NG-wt and the local branches already merged into origin/dev, keeping unmerged or dirty work. Use after a PR is merged into dev.
---

1. Dry run: `.venv/Scripts/python.exe .claude/skills/wt-clean/wt_clean.py`
2. If the list is right: `.venv/Scripts/python.exe .claude/skills/wt-clean/wt_clean.py --apply`

The script only uses safe deletes (`git worktree remove`, `git branch -d`). It never touches unmerged branches, dirty worktrees, `dev` or `master`. Report the removed and kept branches in one line each.
