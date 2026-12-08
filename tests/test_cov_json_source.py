"""JSONSource: JSONL streaming, document_path, caching, batching, errors."""

import json

import pytest

from whoosh_modern.data_sources.json import JSONSource
from whoosh_modern.exceptions import DataSourceError


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def _jsonl(tmp_path, n=5):
    return _write(
        tmp_path / "d.jsonl",
        "\n".join(json.dumps({"id": i, "t": f"x{i}"}) for i in range(n)) + "\n",
    )


def test_name_and_health(tmp_path):
    p = _jsonl(tmp_path)
    assert JSONSource(p).name == f"json:{p}"
    assert JSONSource(p).health_check() is True
    assert JSONSource(str(tmp_path / "nope.json")).health_check() is False


def test_jsonl_iter_skips_blank_bad_and_non_dict_lines(tmp_path):
    p = _write(tmp_path / "m.jsonl", '{"id": 1}\n{"id": 2}\nnot json\n\n[1, 2]\n{"id": 3}\n')
    docs = list(JSONSource(p).iter_documents())
    assert docs == [{"id": 1}, {"id": 2}, {"id": 3}]


@pytest.mark.xfail(
    strict=True,
    reason="BUG: JSONL sniffing needs a non-blank 2nd line; blank 2nd line -> one JSON doc",
)
def test_jsonl_with_blank_second_line(tmp_path):
    p = _write(tmp_path / "m.jsonl", '{"id": 1}\n\n{"id": 2}\n')
    assert list(JSONSource(p).iter_documents()) == [{"id": 1}, {"id": 2}]


def test_jsonl_document_count_and_batches(tmp_path):
    src = JSONSource(_jsonl(tmp_path, 5))
    assert src.document_count() == 5
    batches = list(src.stream_batches(batch_size=2))
    assert [len(b) for b in batches] == [2, 2, 1]
    assert [d["id"] for b in batches for d in b] == [0, 1, 2, 3, 4]


def test_array_file_batches_and_filters_non_dicts(tmp_path):
    p = _write(tmp_path / "a.json", json.dumps([{"id": 1}, 5, "s", {"id": 2}, {"id": 3}]))
    src = JSONSource(p)
    assert [len(b) for b in src.stream_batches(2)] == [2, 1]
    assert src.document_count() == 3


@pytest.mark.parametrize("key", ["results", "data"])
def test_default_envelope_keys(tmp_path, key):
    p = _write(tmp_path / "e.json", json.dumps({key: [{"id": 1}], "meta": 1}))
    assert list(JSONSource(p).iter_documents()) == [{"id": 1}]


def test_unknown_envelope_yields_nothing(tmp_path):
    p = _write(tmp_path / "e.json", json.dumps({"other": [{"id": 1}]}))
    assert list(JSONSource(p).iter_documents()) == []
    p2 = _write(tmp_path / "s.json", json.dumps("scalar"))
    assert list(JSONSource(p2).iter_documents()) == []


def test_document_path_navigation(tmp_path):
    p = _write(tmp_path / "n.json", json.dumps({"a": {"b": [{"id": 1}, {"id": 2}]}}))
    assert [d["id"] for d in JSONSource(p, document_path="a.b").iter_documents()] == [1, 2]
    # missing segment -> empty; path through non-dict -> empty
    assert list(JSONSource(p, document_path="a.zzz").iter_documents()) == []
    assert list(JSONSource(p, document_path="a.b.c").iter_documents()) == []


def test_compile_mapper_with_and_without_path(tmp_path):
    p = _jsonl(tmp_path)
    plain = JSONSource(p)
    m = plain.compile_mapper()
    assert plain.compile_mapper() is m  # memoised
    assert m([{"id": 1}, 3]) == [{"id": 1}]
    assert m({"results": [{"id": 2}]}) == [{"id": 2}]
    assert m({"data": [{"id": 3}]}) == [{"id": 3}]
    assert m({"results": "no"}) == []
    assert m(42) == []

    nested = JSONSource(p, document_path="x.y").compile_mapper()
    assert nested({"x": {"y": [{"id": 9}, "z"]}}) == [{"id": 9}]
    assert nested({"x": 1}) == []
    assert nested({"x": {}}) == []


def test_cache_reused_after_read(tmp_path):
    p = _write(tmp_path / "c.json", json.dumps([{"id": 1}, {"id": 2}]))
    src = JSONSource(p)
    first = list(src.iter_documents())
    # Overwrite file; cached parse must still be served.
    (tmp_path / "c.json").write_text("[]", encoding="utf-8")
    assert list(src.iter_documents()) == first
    assert [len(b) for b in src.stream_batches(1)] == [1, 1]


def test_invalid_json_raises_data_source_error(tmp_path):
    p = _write(tmp_path / "bad.json", "{not valid")
    with pytest.raises(DataSourceError, match="Invalid JSON"):
        list(JSONSource(p).iter_documents())


def test_missing_file_errors_on_every_entry_point(tmp_path):
    src = JSONSource(str(tmp_path / "missing.json"))
    with pytest.raises(DataSourceError):
        list(src.iter_documents())
    with pytest.raises(DataSourceError):
        list(src.stream_batches())
    with pytest.raises(DataSourceError):
        src.document_count()
    with pytest.raises(DataSourceError):
        src.discover_schema()


def test_discover_schema_samples_and_empty(tmp_path):
    p = _write(
        tmp_path / "s.json",
        json.dumps([{"id": i, "title": f"t{i}", "secret": "x"} for i in range(10)]),
    )
    schema = JSONSource(p, sample_size=3, exclude=["secret"]).discover_schema()
    names = schema.names()
    assert "title" in names
    assert "id" in names
    assert "secret" not in names
    empty = _write(tmp_path / "e.json", "[]")
    assert len(JSONSource(empty).discover_schema().names()) == 0


def test_iter_changes_is_empty(tmp_path):
    assert list(JSONSource(_jsonl(tmp_path)).iter_changes(0)) == []
