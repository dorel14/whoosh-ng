"""Tests that a full build or reindex replaces the index content."""

from __future__ import annotations

import asyncio
from pathlib import Path

from whoosh.fields import ID, TEXT, Schema
from whoosh_modern.data_sources.iterable import IterableSource
from whoosh_modern.views.search import SearchView


def _view(rows: list[dict[str, str]]) -> SearchView:
    """Return a view over ``rows`` read again on each build."""
    return SearchView(
        name="rebuild",
        source=IterableSource(
            lambda: list(rows),
            id_field="id",
            schema=Schema(id=ID(stored=True, unique=True), title=TEXT(stored=True)),
        ),
    )


def _ids(index) -> list[str]:
    """Return the sorted stored ids of ``index``."""
    with index.searcher() as searcher:
        return sorted(fields["id"] for fields in searcher.all_stored_fields())


def test_second_build_does_not_duplicate(tmp_path: Path) -> None:
    rows = [{"id": "1", "title": "alpha"}, {"id": "2", "title": "beta"}]
    view = _view(rows)
    view.build(str(tmp_path))
    index = view.build(str(tmp_path))
    assert _ids(index) == ["1", "2"]


def test_build_drops_documents_gone_from_source(tmp_path: Path) -> None:
    rows = [{"id": "1", "title": "alpha"}, {"id": "2", "title": "beta"}]
    view = _view(rows)
    view.build(str(tmp_path))
    rows.pop()
    index = view.build(str(tmp_path))
    assert _ids(index) == ["1"]


def test_build_on_existing_index_from_new_view(tmp_path: Path) -> None:
    rows = [{"id": "1", "title": "alpha"}]
    _view(rows).build(str(tmp_path))
    index = _view(rows).build(str(tmp_path))
    assert _ids(index) == ["1"]


def test_reindex_replaces_content(tmp_path: Path) -> None:
    rows = [{"id": "1", "title": "alpha"}, {"id": "2", "title": "beta"}]
    view = _view(rows)
    view.build(str(tmp_path))
    rows.append({"id": "3", "title": "gamma"})
    assert view.reindex() == 3
    assert _ids(view._index) == ["1", "2", "3"]


def test_abuild_twice_does_not_duplicate(tmp_path: Path) -> None:
    rows = [{"id": "1", "title": "alpha"}, {"id": "2", "title": "beta"}]
    view = _view(rows)
    asyncio.run(view.abuild(str(tmp_path)))
    index = asyncio.run(view.abuild(str(tmp_path)))
    assert _ids(index) == ["1", "2"]


def test_rebuild_removes_old_segment_files(tmp_path: Path) -> None:
    rows = [{"id": str(i), "title": f"doc {i}"} for i in range(20)]
    view = _view(rows)
    view.build(str(tmp_path))
    first = {p.name for p in tmp_path.glob("*.seg")}
    index = view.build(str(tmp_path))
    assert index.doc_count_all() == 20
    assert first.isdisjoint(p.name for p in tmp_path.glob("*.seg"))
