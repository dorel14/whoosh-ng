---
name: doc-page
description: Write or update the Docusaurus documentation page (English + French) for a whoosh-NG feature. Use whenever a PR adds or changes a public feature, since every feature ships with EN and FR docs.
---

# Layout

- English: `website/docs/<section>/<slug>.md`. Sections: `core/` (legacy `whoosh`), `modern/` (`whoosh_modern`), `api/`, `examples/`.
- French: same relative path under `website/i18n/fr/docusaurus-plugin-content-docs/current/`.
- Sidebar: add `'<section>/<slug>'` to the right list in `website/sidebars.ts` (new pages only).
- Same `sidebar_position` and same structure in both languages. French is a real translation, not a summary.

# Page template

```markdown
---
title: "<Title>"
sidebar_position: <n>
---

# <Title>

<2-3 sentences: what it is, when to use it.>

> **Module:** `<dotted.module>`

## <Main API>

<Table of methods/options: name | behaviour. Defaults and units exact.>

```python
<minimal runnable example, real imports>
```

- <Behaviour notes: thread safety, errors raised, limits.>

## <Configuration / integration>
```

Model page: `website/docs/modern/cache.md` and its French twin.

# Rules

- Only document what the code does: read the module first, check names, defaults and errors in the source.
- Optional dependency: say which extra installs it (`pip install "whoosh-ng[<extra>]"`, check `pyproject.toml`).
- Code identifiers stay in English in the French page. LF line endings.
- No build needed for a page edit; `onBrokenLinks` is `warn`. Check relative links by hand.
