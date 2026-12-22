# LogHub (Apache and OpenSSH samples)

Corpus for `LogSearchApplication`: the 2,000-line samples `Apache_2k.log` and `OpenSSH_2k.log`.

> **Research and academic use only.** LogHub is NOT under an open license. Its `LICENSE` says: "The datasets are freely available for research or academic work, subject to the following condition: For any usage or distribution of the loghub datasets, please refer to the loghub repository URL (https://github.com/logpai/loghub) and cite the following loghub paper where applicable." Commercial use is not granted: do not assume it. You must accept these terms yourself: `fetch_loghub.py` prints them and refuses to download without `--accept-loghub-terms`. The logs are, wherever possible, not anonymized (real IP addresses and user names).

- Source: <https://github.com/logpai/loghub>, pinned to commit `dd61d0952749ee7963bde24220d1be5ede023033`; files and `LICENSE` checksummed (sha256) in `manifest.yaml`.
- Cite: Jieming Zhu, Shilin He, Pinjia He, Jinyang Liu, Michael R. Lyu. Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics. ISSRE 2023 (arXiv 2008.06448).
- No log data is stored in this repository: the script downloads it to a cache directory.
- `queries/demo_queries.tsv` is our own data: 20 queries, each with a regex that a matching line must satisfy. There are no relevance judgments; the script reports precision and recall against that regex.

```bash
python examples/datasets/loghub/fetch_loghub.py --cache loghub-cache --accept-loghub-terms
```
