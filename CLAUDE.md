# CLAUDE.md

Guidance for Claude Code in this repo. **Read [AGENTS.md](AGENTS.md) for conventions** (module docstrings, typing, Google docstrings, commits, docs policy). This file adds only what AGENTS.md lacks or gets wrong.

## Environment

- Windows. Use `.venv/Scripts/python.exe -m <tool>` (ruff, pyright, pytest). No `python -m build` installed.
- Work on `dev`. PRs target `dev`. Conventional Commits. Never push or commit without being asked.
- `llms-doc.yml` auto-commits `llms*.txt` to `dev` after each push: always `git fetch` and merge `origin/dev` before pushing.
- Line endings are LF everywhere (`.gitattributes`). Never write CRLF; check `git diff --stat` for whole-file rewrites before committing.
- `python -m pytest` puts the cwd on `sys.path`; CI (`uv run pytest`) does not. `tests/` is not a package: never `from tests...`, use relative imports inside test packages. Check with `.venv/Scripts/pytest.exe`.
- Full test run: ~3.5 min (`pytest -q --no-cov`). Coverage run: ~3 min more. Prefer targeted runs: `pytest tests/<file> -q --no-cov`.

## Quality gates (state 2026-11-29)

| Gate | State |
|---|---|
| `ruff check .` | 0 errors |
| `pyright src/` | 0 errors, 0 warnings |
| `pytest` | ~2050 pass, 17 skip (real-model tests opt-in: `WHOOSH_NG_RUN_MODEL_TESTS=1`) |
| Coverage | 77 % total (2026-12-11), gate `fail_under = 75` (ratchet up, never lower; target 95 %). Many legacy modules at 0 % |

Do not regress any of these. Fix the warnings you touch.

## Architecture (real, verified)

- `src/whoosh/` (~68k LOC): legacy Whoosh core. Entry points: `index.py` (`create_in`/`open_dir`, `FileIndex`), `filedb/filestore.py` (`FileStorage`, `RamStorage`), `writing/` (`IndexWriter`, `SegmentWriter`, `BufferedWriter`), `reading/`, `searching/searcher.py`, `qparser/`, `query/`, `scoring.py` (BM25F). Default codec: `codec/whoosh3.py` (`W3Codec`).
  - `backends/` (File/SQLite/LMDB/Encryption) is **not wired** into `index.py`. `SQLiteBackend` has `NotImplementedError` methods.
  - `plugins/manager.py`: `PluginManager`. `middleware/`: `MiddlewareChain`, wrappers, Prometheus. `event_bus.py`, `hooks.py`.
  - `__version__` is a tuple `(5, 4, 0)` (legacy compat). Keep it a tuple.
- `src/whoosh_modern/` (~26k LOC): `application.py` (`SearchApplication`), `config/` (`WhooshNGConfig`, engines), `data_sources/` (12 sources), `models/`, `indexing/` (`BatchIndexWriter`: add/update/delete, `apply_changes`), `embeddings/` (ONNX, fastembed, libembedding, sentence-transformers), `vector/`, `searching/hybrid.py` (RRF), `linguistics/`, `analysis/`, `autocomplete/`, `storage/` (S3, hybrid), `profiling/`.
- `src/whoosh_fastapi/__init__.py` and `src/whoosh_admin/__init__.py`: one file each, thin. Both take an optional `auth` dependency; without it they are open.

## Workflow rules (maintainer)

- **Never write `CHANGELOG.md` by hand**: python-semantic-release generates it from conventional commits (`mode = "update"`, flag `<!-- version list -->`). Put behaviour changes in a `BREAKING CHANGE:` footer.
- **Merge into `dev` through a PR**: push the feature branch, open a PR to `dev`, wait for CI, then read and answer every Kilo Code (`kilo-code-bot`) and Gemini review comment (fix or reply with the reason) before merging.

## Known traps

- Plugin entry points: canonical group `whoosh_ng.plugins` (targets in `whoosh_modern/api_plugins.py`); `PluginManager` still reads the legacy `whoosh.*` groups.
- Look before adding code: helpers go in `whoosh/util` (`whoosh/utils` is a deprecated shim, `whoosh/support` holds legacy stdlib-style helpers). `whoosh/async_writer.py` (asyncio, awaitable commit) and `whoosh/writing/async_writer.py` (Whoosh 2.7 thread wrapper) are two different `AsyncWriter`s. Storage ABCs live in `plugins/storage_base.py`, implementations in `whoosh_modern/storage/` and `whoosh_modern/middleware/storage.py`.
- Import cycles through the `__init__` of `whoosh/query` and `whoosh/qparser` are the normal package pattern and work: do not "fix" them by reordering imports.
- Index files use `pickle` (schema in TOC, codecs). An index directory is trusted input. Never load indexes from untrusted sources in tests or examples.
- `EventBus.publish` isolates listeners: errors are logged, never raised to the publisher.
- Legacy core files start with `# type: ignore`. Do not add new type errors; do not remove the header without typing the file.
- Core `src/whoosh/` must not import optional deps at module level.
- Roadmap status in `.kilo/plans/1786003980063-whoosh-ng-roadmap.md` is **not reliable** (e.g. Query Expansion EPIC 5.7 marked DONE, absent from code). Verify in code before trusting a status.
- License: `MIT AND BSD-2-Clause AND Apache-2.0` (Snowball stemmers are Apache-2.0, see `LICENSES/Apache-2.0-Snowball-NLTK.txt`). Files with the Matt Chaput header stay BSD-2-Clause (`LICENSES/BSD-2-Clause-Whoosh.txt`); keep those headers when editing.
- CI: `test.yml` (name "CI") is the only CI workflow that gates merges and releases; `semantic-release.yml` triggers on `workflow_run: ["CI"]`. Release branch is `master` (publishes to PyPI). macOS is not in `test.yml` (GitHub's macOS runners are often unavailable and blocked releases); `macos-nightly.yml` tests dev on macOS every evening (scheduled workflows only run once the file is on `master`).

## Plans

- Production readiness review and fix plan: `.kilo/plans/1786400000000-production-readiness-review.md`.
- Specs per sprint: `.kilo/plans/specs/`.

## Design system (interface NiceGUI)

Toute interface de ce projet est en NiceGUI et suit le design system whoosh-ng, dans `design/whoosh-ng-design-system/`.
- Lis `design/whoosh-ng-design-system/README.md` avant tout travail d'interface (couleurs, typographie, ton, logo), puis le guide du composant concerné dans `components/`.
- Le thème est dans `whoosh_theme.py` : appelle `whoosh_theme.apply()` une fois avant `ui.run(dark=True)`. Thème sombre uniquement.
- Construis les écrans avec ses helpers : `header()`, `logo()`, `icon()`, `primary_button()` (une seule action principale par vue), `secondary_button()`, `search_field()`, `tag()`, `eyebrow()`, `code_block()`.
- Pages de résultats : panneau de facettes à gauche, avec `facets_panel()` contenant `active_filters()`, puis `terms_facet()`, `range_facet()` (curseur min / max pour les valeurs numériques : taille, score, prix… ; avec `buckets=`, les comptes par intervalle, un histogramme cliquable s'affiche au-dessus), `date_range_facet()` (plages prédéfinies + plage personnalisée) et `date_facet()` ; règles dans `components/Facets.md`. Les dates restent en ISO (AAAA-MM-JJ) dans le code et s'affichent en JJ/MM/AAAA (`fr_date()`). Recalcule les comptes après chaque sélection avec `@ui.refreshable`, comme dans `demo.py`. Un composant qui manque s'ajoute dans `whoosh_theme.py`, pas en style local dans une page.
- Couleurs Quasar disponibles : `primary` (bleu), `secondary` (cyan), `accent` (sky), `positive`, `negative`, `warning`, `muted`. Jamais de couleur hexadécimale en dur dans `.style()` : utilise ces couleurs ou les variables CSS (`var(--surface)`, `var(--space-4)`, `var(--radius-xl)`…).
- Styles de texte : classes `display`, `h1` à `h4`, `subtitle`, `body`, `body-sm`, `label`, `caption`, `eyebrow`, `code` (par ex. `ui.label('…').classes('h1')`).
- Logo : `whoosh_theme.logo()` ou `icon()` — ne jamais le redessiner. Pas d'emoji dans l'interface.
- Démo de référence : `demo.py`.
