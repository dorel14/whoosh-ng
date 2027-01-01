# Open Facts products

Demo catalog for `EcommerceSearchApplication(languages=...)`: 50,000 real products from Open Food Facts, Open Beauty Facts and Open Pet Food Facts, in dozens of languages.

```bash
pip install whoosh-ng whoosh-ng-studio pyarrow huggingface_hub numpy libembedding-ng
python examples/datasets/open_facts/run_open_facts.py --cache open-facts-cache --studio
```

Without `--studio`, the script prints the scenarios of `scenarios.yaml`; Studio offers the same ones on its query page. `--tier tiny` takes 5,000 products; `--no-vectors` skips the embedding model. The first run takes a few minutes: about 290 products per second to embed on 2 CPU cores, then 70 seconds to index.

- **Source**: [openfoodfacts/product-database](https://huggingface.co/datasets/openfoodfacts/product-database), pinned in `manifest.yaml`. The beauty and pet food files are checked with their sha256. The food file (7.9 GB) is read in ranges, 60 row groups of 4,872: only the revision is pinned, not a checksum.
- **Sample**: named products with a brand or a category, one per barcode, spread over sources, languages and categories. The same manifest always gives the same products.
- **License**: [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Credit the contributors, and share a derived database that you publish under the same license. Nothing is stored in this repository.
- **Not in the data**: descriptions, prices, availability and relevance judgments. Contributor names are in the files but are never read.
- **Pictures**: Search Studio loads them from the Open Facts sites when you open a result.
- **Open Products Facts** is not in this export. `normalize_product(row, "products")` and `read_jsonl()` handle its JSONL dump, tested on synthetic rows only.
