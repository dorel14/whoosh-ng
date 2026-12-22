# Wayfair WANDS

Product search benchmark used by `EcommerceSearchApplication`: 42,994 products, 480 queries, 233,448 graded labels.

- Source: <https://github.com/wayfair/WANDS>, pinned to commit `3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5`.
- License: MIT, Copyright (c) 2021 ecir2022 (the `LICENSE` file at the pinned commit). Please cite WANDS (Chen et al., ECIR 2022) when you publish results.
- No data is stored in this repository: `run_wands.py` downloads the three files into a cache directory and verifies their sha256 (see `manifest.yaml`).

```bash
python examples/datasets/wands/run_wands.py --cache wands-cache --tier small
```

Labels map to grades Exact = 2, Partial = 1, Irrelevant = 0. The sampled tiers keep all queries, so a small tier lowers recall (judged products missing from the sample).
