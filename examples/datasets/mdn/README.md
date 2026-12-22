# MDN Web Docs (JavaScript reference)

Corpus for `DocumentationSearchApplication`: 1,311 pages of the JavaScript reference (about 13 MB).

- Source: <https://github.com/mdn/content>, pinned to commit `c67af599f32b9df8bb049572d2b7e58736e15a5f`, subtree `files/en-us/web/javascript/reference` (git tree `50d3b9c42ff92cca653395610868585357ed5fb9`).
- License (`LICENSE.md` at the pinned commit, sha256 in `manifest.yaml`): all prose is CC-BY-SA 2.5; code examples and snippets added on or after 2010-08-20 are CC0, earlier ones MIT.
- Attribution: MDN Web Docs content by Mozilla Contributors, <https://developer.mozilla.org/>, CC-BY-SA 2.5. An index built from these pages is a derivative work: share it under CC-BY-SA with this credit.
- No MDN content is stored in this repository: `fetch_mdn.py` does a shallow sparse git clone of the pinned commit into a cache directory and checks the tree id (needs `git`).
- `queries/known_items.tsv` is our own data: 36 lookups (query, page documenting it), no graded judgments.

```bash
python examples/datasets/mdn/fetch_mdn.py --cache mdn-cache
```

It prints MRR@10 and success@1 (the right page ranked first).
