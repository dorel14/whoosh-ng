"""Open Facts products (food, beauty, pet food, other products) as canonical documents.

Reads the Parquet export of ``openfoodfacts/product-database`` and the JSONL
dumps, which hold the same fields in two shapes. The data is under the Open
Database License (ODbL): keep the attribution and share derived databases
alike. Contributor names in the files are never read.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from whoosh_modern.apps.products import PRODUCT_LANGUAGES, gtin14, keywords

__all__ = [
    "ATTRIBUTION",
    "COLUMNS",
    "SOURCES",
    "deduplicate",
    "normalize_product",
    "read_jsonl",
    "read_parquet",
    "stratified_sample",
]

#: Source name -> web domain.
SOURCES = {
    "food": "openfoodfacts.org",
    "beauty": "openbeautyfacts.org",
    "petfood": "openpetfoodfacts.org",
    "products": "openproductsfacts.org",
}
ATTRIBUTION = (
    "Open Food Facts, Open Beauty Facts, Open Pet Food Facts and Open Products Facts "
    "contributors, Open Database License (ODbL) 1.0"
)
#: Columns read, among some 110: none names a contributor (``images`` does, in
#: ``uploader``: only its key and revision are used).
COLUMNS = (
    "code",
    "lang",
    "product_name",
    "generic_name",
    "brands",
    "categories",
    "categories_tags",
    "countries_tags",
    "ingredients_text",
    "labels_tags",
    "allergens_tags",
    "packaging",
    "quantity",
    "completeness",
    "last_modified_t",
    "obsolete",
    "images",
)
#: Tags that say which database a product is in, not what it is.
_META_CATEGORIES = {
    "non-food-products",
    "open-beauty-facts",
    "open-food-facts",
    "open-pet-food-facts",
    "open-products-facts",
}
_EPOCH = datetime(1970, 1, 1)


def _texts(row: dict[str, Any], field: str) -> dict[str, str]:
    """Return language -> text of ``field``; the product's main text is under ``""``."""
    value = row.get(field)
    found: dict[str, Any]
    if isinstance(value, list):  # Parquet: [{"lang": "main", "text": ...}, ...]
        found = {("" if t["lang"] == "main" else t["lang"]): t.get("text") for t in value}
    else:  # JSONL: product_name, product_name_fr, ...
        prefix = f"{field}_"
        found = {"": value}
        for key, text in row.items():
            code = key.removeprefix(prefix)
            if key.startswith(prefix) and code.isalpha() and len(code) in (2, 3):
                found[code] = text
    texts = {k: " ".join(t.split()) for k, t in found.items() if isinstance(t, str)}
    return {k: t for k, t in texts.items() if t}


def _labels(tags: Any, *, english: bool = True) -> list[str]:
    """Turn tags into readable values: ``"en:lip-balms"`` -> ``"Lip balms"``.

    With ``english``, only the tags of the shared taxonomy (``en:``) are kept:
    the others are free text typed by contributors.
    """
    out = []
    for tag in tags or ():
        prefix, sep, name = str(tag).partition(":")
        if not sep:
            prefix, name = "", prefix
        if (english and prefix != "en") or name.lower() in _META_CATEGORIES:
            continue
        label = name.replace("-", " ").strip()
        out.append(label[:1].upper() + label[1:])
    return [label for label in out if label]


def _image_url(row: dict[str, Any], domain: str, languages: Sequence[str]) -> str | None:
    """Return the address of the front picture, 400 pixels wide, if there is one."""
    images = row.get("images")
    revisions: dict[str, Any] = {}
    if isinstance(images, list):
        revisions = {i["key"]: i.get("rev") for i in images if i and i.get("key")}
    elif isinstance(images, dict):
        revisions = {k: v.get("rev") for k, v in images.items() if isinstance(v, dict)}
    fronts = sorted(k for k, rev in revisions.items() if k.startswith("front_") and rev)
    code = str(row.get("code") or "")
    if not fronts or not code.isdigit():
        return None
    wanted = [f"front_{code_}" for code_ in languages]
    key = next((k for k in wanted if k in fronts), fronts[0])
    digits = code.lstrip("0").zfill(13)
    folder = "/".join((digits[:3], digits[3:6], digits[6:9], digits[9:]))
    return f"https://images.{domain}/images/products/{folder}/{key}.{revisions[key]}.400.jpg"


def normalize_product(
    row: dict[str, Any], source: str, languages: Sequence[str] = PRODUCT_LANGUAGES
) -> dict[str, Any] | None:
    """Turn one Open Facts row into a canonical product document.

    Missing values are left out, and nothing is guessed: the original names
    stay in ``names_by_language``, whatever the language.

    Args:
        row: A Parquet or JSONL row.
        source: A key of :data:`SOURCES`.
        languages: Languages that have their own name field in the index.

    Returns:
        The document, or ``None`` for an obsolete product or one without a
        code or a name.

    Raises:
        ValueError: If ``source`` is unknown.
    """
    if source not in SOURCES:
        raise ValueError(f"unknown source {source!r}: expected one of {', '.join(SOURCES)}")
    domain = SOURCES[source]
    code = str(row.get("code") or "").strip()
    names = _texts(row, "product_name")
    if not code or not names or row.get("obsolete") in (True, "on", 1):
        return None
    main_language = str(row.get("lang") or "")
    main = names.pop("", "") or names.get(main_language) or next(iter(names.values()))
    if not names and main_language not in ("", "xx"):
        names = {main_language: main}
    generic = _texts(row, "generic_name")
    ingredients = _texts(row, "ingredients_text")
    others = [text for lang, text in names.items() if lang not in languages]
    brands = [b.strip() for b in str(row.get("brands") or "").split(",")]
    categories = _labels(row.get("categories_tags"))
    free_categories = str(row.get("categories") or "")
    stamp = row.get("last_modified_t")
    completeness = row.get("completeness")
    doc: dict[str, Any] = {
        "product_id": f"{source}-{code}",
        "barcode": code,
        "gtin": gtin14(code),
        "source": source,
        "product_name": main,
        **{f"product_name_{k}": text for k, text in names.items() if k in languages},
        "product_name_other": " / ".join(dict.fromkeys(others)),
        "generic_name": generic.get("") or next(iter(generic.values()), ""),
        "brands": keywords(brands),
        "brands_text": " ".join(brands),
        "categories": keywords(categories),
        "categories_text": " ".join([*categories, free_categories]),
        "ingredients": ingredients.get("") or next(iter(ingredients.values()), ""),
        "packaging": str(row.get("packaging") or ""),
        "labels": keywords(_labels(row.get("labels_tags"))),
        "countries": keywords([c.title() for c in _labels(row.get("countries_tags"))]),
        "languages": keywords(sorted(names)),
        "main_language": main_language,
        "allergens": keywords(_labels(row.get("allergens_tags"))),
        "quantity": str(row.get("quantity") or "").strip(),
        "completeness": None if completeness is None else round(float(completeness), 3),
        "last_modified": _EPOCH + timedelta(seconds=int(stamp)) if stamp else None,
        "product_url": f"https://world.{domain}/product/{code}",
        "image_url": _image_url(row, domain, [main_language, *languages]),
        "names_by_language": json.dumps(names, ensure_ascii=False, sort_keys=True),
    }
    return {k: v for k, v in doc.items() if v is not None and v != "" and v != " "}


def read_parquet(
    file: Any, *, row_groups: Sequence[int] | None = None, batch_size: int = 1000
) -> Iterator[dict[str, Any]]:
    """Yield the rows of an Open Facts Parquet file, with :data:`COLUMNS` only.

    Args:
        file: Path or open binary file. A remote file that supports seeking
            is read in ranges: only the chosen columns and groups travel.
        row_groups: Row groups to read; all of them by default.
        batch_size: Rows held in memory at once.
    """
    import importlib

    pq: Any = importlib.import_module("pyarrow.parquet")  # optional dependency
    parquet = pq.ParquetFile(file)
    present = [c for c in COLUMNS if c in parquet.schema_arrow.names]
    for batch in parquet.iter_batches(batch_size, row_groups=row_groups, columns=present):
        yield from batch.to_pylist()


def read_jsonl(path: str | Path) -> Iterator[dict[str, Any]]:
    """Yield the rows of an Open Facts JSONL dump (``.gz`` or plain)."""
    import gzip

    target = Path(path)
    opener: Any = gzip.open if target.suffix == ".gz" else open
    with opener(target, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def deduplicate(docs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one document per barcode: a product can be in two databases.

    The document with the most fields wins, then the first ``product_id``, so
    the result does not depend on the order of ``docs``. Products without a
    valid barcode are only compared on ``product_id``.

    Returns:
        The documents kept, sorted by ``product_id``.
    """
    best: dict[str, dict[str, Any]] = {}
    for doc in docs:
        key = doc.get("gtin") or doc["product_id"]
        other = best.get(key)
        if other is None or (-len(doc), doc["product_id"]) < (-len(other), other["product_id"]):
            best[key] = doc
    return sorted(best.values(), key=lambda doc: doc["product_id"])


def _stratum(doc: dict[str, Any]) -> tuple[str, str, str]:
    category = str(doc.get("categories", "")).split(",")[0]
    return doc["source"], str(doc.get("main_language", "")), category


def stratified_sample(
    docs: Iterable[dict[str, Any]], size: int, seed: int, *, top: int = 30
) -> list[dict[str, Any]]:
    """Return ``size`` products spread over sources, languages and categories.

    Each (source, language, first category) group gets a share that grows with
    the square root of its size, so small groups stay visible. Inside a group,
    the products with the smallest ``sha256(seed:product_id)`` are taken: the
    choice depends on the products and the seed, not on their order.

    Args:
        docs: Canonical documents. A repeated ``product_id`` counts once.
        size: Number of products; all of them when there are fewer.
        seed: Sampling seed.
        top: Languages and categories kept per source; rarer ones share a group.

    Returns:
        The products, sorted by ``product_id``.
    """
    unique = {doc["product_id"]: doc for doc in docs}
    if len(unique) <= size:
        return [unique[key] for key in sorted(unique)]
    raw = {key: _stratum(doc) for key, doc in unique.items()}
    kept: set[tuple[str, int, str]] = set()
    for position in (1, 2):
        counts: dict[str, Counter[str]] = defaultdict(Counter)
        for stratum in raw.values():
            counts[stratum[0]][stratum[position]] += 1
        for source, counter in counts.items():
            ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
            kept.update((source, position, value) for value, _ in ranked[:top])
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for key, (source, language, category) in raw.items():
        groups[
            source,
            language if (source, 1, language) in kept else "*",
            category if (source, 2, category) in kept else "*",
        ].append(key)
    for members in groups.values():
        members.sort(key=lambda key: hashlib.sha256(f"{seed}:{key}".encode()).digest())
    quotas = _quotas({name: len(members) for name, members in groups.items()}, size)
    return [unique[key] for key in sorted(k for g, m in groups.items() for k in m[: quotas[g]])]


def _quotas(sizes: dict[Any, int], total: int) -> dict[Any, int]:
    """Share ``total`` between groups by the square root of their size, within it."""
    quotas = dict.fromkeys(sizes, 0)
    left = total
    while left > 0:
        opened = sorted(g for g in sizes if quotas[g] < sizes[g])
        weight = sum(math.sqrt(sizes[g]) for g in opened)
        before = left
        for group in opened:
            share = int(before * math.sqrt(sizes[group]) / weight)
            added = min(share, sizes[group] - quotas[group], left)
            quotas[group] += added
            left -= added
        if left == before:  # shares under one product: one each, largest groups first
            for group in sorted(opened, key=lambda g: (-sizes[g], g))[:left]:
                quotas[group] += 1
                left -= 1
    return quotas
