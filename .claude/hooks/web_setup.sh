#!/usr/bin/env bash
# SessionStart hook: install the dev environment in Claude Code web sessions only.
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 0
# Same extras as the CI lint job.
uv sync --quiet --frozen --extra dev --extra vector --extra models --extra api --extra embeddings --extra metrics
