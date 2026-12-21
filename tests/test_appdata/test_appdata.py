"""Tests for whoosh_modern.appdata (manifest, fetch, sampling, import, report)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import OrGroup, QueryParser
from whoosh_modern.appdata import (
    ChecksumError,
    ManifestError,
    evaluate_dataset,
    fetch_file,
    import_dataset,
    load_manifest,
    sample_documents,
)

N = 60


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def dataset(tmp_path: Path) -> tuple[Path, dict]:
    src = tmp_path / "src"
    src.mkdir()
    docs = [
        {"id": f"d{i}", "body": f"word{i} common" + (" rare" if i == 3 else "")} for i in range(N)
    ]
    (src / "docs.jsonl").write_text("\n".join(json.dumps(d) for d in docs) + "\n", encoding="utf-8")
    (src / "queries.tsv").write_text("q1\trare\n", encoding="utf-8")
    (src / "qrels.txt").write_text("q1 0 d3 1\n", encoding="utf-8")
    files = [
        {"name": n, "url": str((src / n).resolve().as_uri()), "sha256": _sha(src / n)}
        for n in ("docs.jsonl", "queries.tsv", "qrels.txt")
    ]
    data = {
        "name": "tiny",
        "date": "2026-12-21",
        "source": {"url": "https://example.org/tiny", "version": "1.0"},
        "files": files,
        "license": {"name": "CC0-1.0", "attribution": "nobody"},
        "sampling": {"seed": 7, "tiers": {"small": 10, "medium": 30}},
        "id_field": "id",
        "documents": "docs.jsonl",
        "queries": "queries.tsv",
        "qrels": "qrels.txt",
    }
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path, data


def test_load_manifest(dataset: tuple[Path, dict]) -> None:
    m = load_manifest(dataset[0])
    assert m.name == "tiny"
    assert m.sampling.tiers == {"small": 10, "medium": 30}
    assert m.file("docs.jsonl").format == "jsonl"
    assert m.license.name == "CC0-1.0"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.pop("license"), "license"),
        (lambda d: d["source"].clear(), "url"),
        (lambda d: d["source"].pop("version"), "pin"),
        (lambda d: d["files"][0].update(sha256="xyz"), "sha256"),
        (lambda d: d["files"][0].update(name="../evil"), "plain file name"),
        (lambda d: d["sampling"]["tiers"].update(small=0), "tiers"),
        (lambda d: d.update(queries="nope.tsv"), "not listed"),
        (lambda d: d.pop("date"), "date"),
        (lambda d: d.update(files=[]), "at least one"),
        (lambda d: d["sampling"].update(seed=True), "seed"),
    ],
)
def test_manifest_errors(dataset: tuple[Path, dict], mutate, message: str) -> None:
    path, data = dataset
    mutate(data)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ManifestError, match=message):
        load_manifest(path)


def test_manifest_not_a_mapping(tmp_path: Path) -> None:
    path = tmp_path / "m.yaml"
    path.write_text("- a\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_manifest(path)


def test_fetch_ok_cached_and_local_path(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    m = load_manifest(dataset[0])
    cache = tmp_path / "cache"
    first = fetch_file(m.file("docs.jsonl"), cache)
    assert _sha(first) == m.file("docs.jsonl").sha256
    assert fetch_file(m.file("docs.jsonl"), cache) == first
    local = type(m.files[0])("copy.jsonl", str(first), m.files[0].sha256)
    assert fetch_file(local, cache).name == "copy.jsonl"


def test_fetch_mismatch_and_scheme(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    m = load_manifest(dataset[0])
    bad = type(m.files[0])("docs.jsonl", m.files[0].url, "0" * 64)
    cache = tmp_path / "cache"
    with pytest.raises(ChecksumError):
        fetch_file(bad, cache)
    assert list(cache.iterdir()) == []
    with pytest.raises(ValueError, match="scheme"):
        fetch_file(type(m.files[0])("x", "ftp://h/x", "0" * 64), cache)


def test_sampling_deterministic_nested_and_sized() -> None:
    docs = [{"id": str(i)} for i in range(100)]
    a = sample_documents(docs, "id", 10, seed=1)
    assert a == sample_documents(list(docs), "id", 10, seed=1)
    assert [d["id"] for d in a] == sorted((d["id"] for d in a), key=int)  # input order kept
    assert a != sample_documents(docs, "id", 10, seed=2)
    ids_shuffled = {d["id"] for d in sample_documents(docs[::-1], "id", 10, seed=1)}
    assert ids_shuffled == {d["id"] for d in a}
    assert {d["id"] for d in a} <= {d["id"] for d in sample_documents(docs, "id", 30, seed=1)}
    assert len(sample_documents(docs, "id", 500, seed=1)) == 100
    # Pinned: stable across platforms and Python versions.
    assert [d["id"] for d in sample_documents(docs, "id", 3, seed=1)] == _PINNED


_PINNED = ["30", "71", "72"]


def test_import_and_report(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    m = load_manifest(dataset[0])
    holder = {}

    def make(schema):
        holder["ix"] = RamStorage().create_index(schema)
        return holder["ix"]

    assert import_dataset(m, "small", tmp_path / "c", make) == 10
    assert holder["ix"].doc_count() == 10
    with pytest.raises(ValueError, match="unknown tier"):
        import_dataset(m, "huge", tmp_path / "c", make)
    # Full tier keeps d3 so the report can find it.
    big = dataclasses.replace(m, sampling=dataclasses.replace(m.sampling, seed=7, tiers={"all": N}))
    assert import_dataset(big, "all", tmp_path / "c", make) == N
    with holder["ix"].searcher() as s:
        parser = QueryParser("body", holder["ix"].schema, group=OrGroup)
        report = evaluate_dataset(
            m, tmp_path / "c", lambda q: [h["id"] for h in s.search(parser.parse(q), limit=10)]
        )
    assert report.queries[0].metrics["mrr"] == 1.0


def test_report_requires_queries(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    m = load_manifest(dataset[0])
    bare = dataclasses.replace(m, queries="", qrels="")
    with pytest.raises(ValueError, match="no queries"):
        evaluate_dataset(bare, tmp_path, lambda q: [])


def test_sampling_requires_the_id_field() -> None:
    with pytest.raises(ValueError, match="no id field 'id'"):
        sample_documents([{"id": "a"}, {"title": "x"}], "id", 1, seed=1)
