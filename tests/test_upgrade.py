"""Tests for the index upgrade tool (``whoosh.upgrade``).

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import whoosh
from whoosh import index, upgrade
from whoosh.fields import ID, TEXT, Schema
from whoosh.qparser import QueryParser
from whoosh.query import Term
from whoosh.upgrade import UpgradeVerificationError, main, upgrade_index

FIXTURES = Path(__file__).parent / "fixtures" / "indexes"
OLD_FIXTURES = ["whoosh_2_7_4", "whoosh_ng_5_3_1"]


def _src(tmp_path: Path, name: str) -> str:
    """Copy a fixture so even accidental writes never touch the repo."""
    dest = tmp_path / "src"
    shutil.copytree(FIXTURES / name, dest)
    return str(dest)


def _snapshot(path: str) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in Path(path).iterdir()}


@pytest.mark.parametrize("name", OLD_FIXTURES)
def test_upgrade_fixture(tmp_path: Path, name: str) -> None:
    src = _src(tmp_path, name)
    before = _snapshot(src)
    dst = str(tmp_path / "dst")
    report = upgrade_index(src, dst)

    assert _snapshot(src) == before  # source untouched
    assert report.doc_count == 4
    assert report.segments_before == 2
    assert report.segments_after == 1
    assert report.verified is True
    assert report.source_version is not None
    assert report.source_release is not None
    assert report.elapsed >= 0

    six, dix = index.open_dir(src, readonly=True), index.open_dir(dst)
    # The upgraded index is written by the running library, whatever version
    # the committed fixtures were captured with.
    assert dix.release == whoosh.__version__
    with six.searcher() as ss, dix.searcher() as ds:
        assert ds.doc_count() == ss.doc_count() == 4
        assert ds.doc_count_all() == 4  # deleted docs not copied
        assert list(ds.all_stored_fields()) == list(ss.all_stored_fields())
        for q in (Term("tags", "alpha"), QueryParser("title", six.schema).parse("running")):
            assert [h["id"] for h in ds.search(q, limit=None)] == [
                h["id"] for h in ss.search(q, limit=None)
            ]
        assert {h["id"] for h in ds.search(Term("tags", "alpha"))} == {"a1", "b1"}


def _make_index(path: Path, n: int = 5) -> str:
    path.mkdir()
    ix = index.create_in(str(path), Schema(id=ID(stored=True), body=TEXT(stored=True)))
    w = ix.writer()
    for i in range(n):
        w.add_document(id=f"d{i}", body=f"hello word{i}")
    w.commit()
    w = ix.writer()
    w.delete_by_term("id", "d1")
    w.delete_by_term("id", "d3")
    w.commit(merge=False)
    return str(path)


def test_deleted_docs_not_copied(tmp_path: Path) -> None:
    src = _make_index(tmp_path / "s")
    report = upgrade_index(src, str(tmp_path / "d"))
    assert report.doc_count == 3
    with index.open_dir(str(tmp_path / "d")).searcher() as s:
        assert s.doc_count_all() == 3
        assert sorted(d["id"] for d in s.all_stored_fields()) == ["d0", "d2", "d4"]
        assert list(s.search(Term("id", "d1"))) == []


def test_refuses_non_empty_dst(tmp_path: Path) -> None:
    src = _make_index(tmp_path / "s")
    dst = tmp_path / "d"
    dst.mkdir()
    (dst / "x.txt").write_text("hi")
    with pytest.raises(ValueError, match="not an empty"):
        upgrade_index(src, str(dst))
    assert [p.name for p in dst.iterdir()] == ["x.txt"]


def test_accepts_existing_empty_dst(tmp_path: Path) -> None:
    src = _make_index(tmp_path / "s")
    (tmp_path / "d").mkdir()
    assert upgrade_index(src, str(tmp_path / "d")).doc_count == 3


def test_refuses_same_dir(tmp_path: Path) -> None:
    src = _make_index(tmp_path / "s")
    with pytest.raises(ValueError, match="differ"):
        upgrade_index(src, src)
    with pytest.raises(ValueError, match="differ"):
        upgrade_index(src, src + "/../s")


def test_indexname(tmp_path: Path) -> None:
    (tmp_path / "s").mkdir()
    ix = index.create_in(str(tmp_path / "s"), Schema(id=ID(stored=True)), indexname="other")
    w = ix.writer()
    w.add_document(id="x")
    w.commit()
    report = upgrade_index(str(tmp_path / "s"), str(tmp_path / "d"), indexname="other")
    assert report.doc_count == 1
    assert index.exists_in(str(tmp_path / "d"), indexname="other")


def test_verification_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _make_index(tmp_path / "s")
    orig = upgrade._verify

    # Re-open writable for the sabotage: the dst handle used by upgrade is read-only.
    def sabotage(src_ix, dst_ix):
        w = index.open_dir(dst_ix.storage.folder).writer()
        w.delete_by_term("id", "d0")
        w.commit()
        orig(src_ix, index.open_dir(dst_ix.storage.folder))

    monkeypatch.setattr(upgrade, "_verify", sabotage)
    with pytest.raises(UpgradeVerificationError, match="doc_count mismatch"):
        upgrade_index(src, str(tmp_path / "d"))


def test_verify_detects_stored_and_term_difference(tmp_path: Path) -> None:
    a = index.open_dir(_make_index(tmp_path / "a"))
    b_path = _make_index(tmp_path / "b")
    w = index.open_dir(b_path).writer()
    w.delete_by_term("id", "d0")
    w.add_document(id="zz", body="hello word0")  # same count, other stored id
    w.commit()
    with pytest.raises(UpgradeVerificationError, match="stored fields differ"):
        upgrade._verify(a, index.open_dir(b_path))


def test_no_verify_skips_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise AssertionError("verify called")

    monkeypatch.setattr(upgrade, "_verify", boom)
    src = _make_index(tmp_path / "s")
    assert upgrade_index(src, str(tmp_path / "d"), verify=False).verified is False


def test_verification_error_is_index_error() -> None:
    assert issubclass(UpgradeVerificationError, index.IndexError)


def test_cli_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = _src(tmp_path, "whoosh_2_7_4")
    assert main([src, str(tmp_path / "d"), "--no-verify"]) == 0
    out = capsys.readouterr().out
    assert "4 docs" in out
    assert "not verified" in out
    assert len(out.strip().splitlines()) == 1
    assert main([src, str(tmp_path / "d2")]) == 0
    assert "verified" in capsys.readouterr().out


def test_cli_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = _src(tmp_path, "whoosh_2_7_4")
    assert main([src, src]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error:")
    assert "Traceback" not in err
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty), str(tmp_path / "d")]) == 1
    assert "error:" in capsys.readouterr().err


def test_verify_detects_term_difference(tmp_path: Path) -> None:
    schema = Schema(id=ID(stored=True), body=TEXT)
    ixs = []
    for name, word in (("a", "alpha"), ("b", "beta")):
        (tmp_path / name).mkdir()
        ix = index.create_in(str(tmp_path / name), schema)
        w = ix.writer()
        w.add_document(id="1", body=word)
        w.commit()
        ixs.append(ix)
    with pytest.raises(UpgradeVerificationError, match="terms differ for field 'body'"):
        upgrade._verify(ixs[0], ixs[1])
