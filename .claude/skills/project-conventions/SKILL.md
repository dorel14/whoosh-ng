---
name: project-conventions
description: whoosh-NG code, test, doc and git conventions (condensed AGENTS.md). Load before writing or modifying Python code, tests, docs or commits in this repo.
user-invocable: false
---

Condensed from `AGENTS.md` (sections 4-7, 11). Read the full file only for CI workflows (§8) or Kilo config (§10).

# Code

- Every module starts with a docstring: one-line summary, paragraph(s) on what it provides, then
  `Author: dorel14` and `Version: <semver>` (bump Version when the public API changes).
- `from __future__ import annotations` right after the docstring.
- Type annotations on all public functions, methods, module variables. New code: 0 pyright errors.
- Legacy `src/whoosh/` files starting with `# type: ignore`: keep the header, add no new type errors.
  Keep Matt Chaput BSD-2-Clause headers.
- Google-style docstrings on public classes/functions: `Args:`, `Returns:`, `Raises:`, `Example:` where useful.
- Comments explain why, not what.
- Imports: stdlib, third-party, first-party (`whoosh`, `whoosh_modern`, `whoosh_fastapi`, `whoosh_admin`), absolute imports (ruff isort).
- Naming: snake_case, PascalCase classes, UPPER_SNAKE constants, `_private`.
- Core `src/whoosh/` never imports optional deps (numpy, fastapi, boto3, ...). Optional features live in `whoosh_modern`, `whoosh_fastapi`, `whoosh_admin`.
- Architecture: sync core, async layered via `asyncio.to_thread()`; protocol-first (`typing.Protocol`); plugins via entry points (`whoosh_ng.plugins`); `HybridStorage` (local + S3) is the production storage pattern.

# Tests

- `tests/test_*.py`, mirroring the source layout; `tests/` is not a package (no `from tests...`).
- Async tests: `@pytest.mark.asyncio`. Slow ones: `@pytest.mark.slow`.
- New modules: >= 90 % coverage. Gates: `ruff check .` 0, `pyright src/` 0, pytest green, coverage `fail_under` never lowered.
- Targeted runs: `.venv/Scripts/python.exe -m pytest tests/<file> -q --no-cov`.

# Docs

- Every feature ships with its docs in the same PR, English + French: use the `doc-page` skill.
- Frontmatter `title` + `sidebar_position`; `> **Module:** \`<module>\``; code identifiers stay English in French pages.
- Breaking change: add a migration note. Never edit `CHANGELOG.md` or `llms*.txt` (generated).
- Unpublished notes and specs go to `.kilo/plans/`, not `website/docs/`.

# Git

- Branch from `dev`: `feat/...`, `fix/...`, `docs/...`, `test/...`, `perf/...`. PRs target `dev`; `master` is the release branch.
- Conventional Commits `<type>(<scope>): <subject>`; types feat, fix, refactor, style, perf, test, docs, chore, ci, build.
  Behaviour changes: `BREAKING CHANGE:` footer. Close issues with `Closes #N`.
- PR title in conventional format; body: changes, rationale, breaking changes.
