---
name: pr-chore
description: Process open PRs - CI failures and Kilo/Gemini review comments - in a dedicated pr-chore subagent. Optional args - PR numbers, or "merge" to allow merging ready PRs into dev.
disable-model-invocation: true
context: fork
agent: pr-chore
---

Handle the open PRs of this repo following your agent instructions.

Arguments: $ARGUMENTS
- PR numbers given: handle only those. None: all open PRs.
- Word `merge` given: you may merge into `dev` the PRs that end ready (CI ok, every bot comment answered), with `gh pr merge <N> --merge`. Otherwise do not merge.

Status only, without the agent: `.venv/Scripts/python.exe .claude/skills/pr-chore/pr_status.py`
