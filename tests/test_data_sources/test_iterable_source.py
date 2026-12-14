"""Tests for IterableSource and AsyncIterableSource."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

from whoosh import fields
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.data_sources import AsyncDataSource, DataSource, IncrementalDataSource
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.iterable import AsyncIterableSource, IterableSource
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.indexing import BatchIndexWriter

ROWS = [
    {"id": "1", "title": "alpha song", "year": 2001, "updated": 1},
    {"id": "2", "title": "beta song", "year": 2002, "updated": 2},
    {"id": "3", "title": "gamma song", "year": 2003, "updated": 3},
]


class _Counter:
    """Factory that counts its calls and records when its generator closes."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.calls = 0
        self.closed = 0

    def __call__(self) -> Iterator[dict[str, Any]]:
        self.calls += 1
        try:
            yield from self.rows
        finally:
            self.closed += 1


def _changes(since: Any) -> list[dict[str, Any]]:
    return [r for r in ROWS if r["updated"] > since]


# --- IterableSource -------------------------------------------------------------


def test_constructor_does_no_io_and_factory_reruns() -> None:
    """The factory is called on each read, never in the constructor."""
    factory = _Counter(ROWS)
    source = IterableSource(factory, name="tracks")
    assert factory.calls == 0
    assert [d["id"] for d in source.iter_documents()] == ["1", "2", "3"]
    assert [d["id"] for d in source.iter_documents()] == ["1", "2", "3"]
    assert factory.calls == 2
    assert source.name == "iterable:tracks"
    assert isinstance(source, DataSource)
    assert isinstance(source, IncrementalDataSource)


def test_list_factory_and_row_mapper_skips_none() -> None:
    """A row mapper reshapes rows and drops those it maps to None."""
    source = IterableSource(
        lambda: ROWS,
        row_mapper=lambda r: None if r["id"] == "2" else {"id": r["id"], "t": r["title"].upper()},
    )
    assert list(source.iter_documents()) == [
        {"id": "1", "t": "ALPHA SONG"},
        {"id": "3", "t": "GAMMA SONG"},
    ]


def test_rows_are_copied_without_mapper() -> None:
    """Documents are copies: indexing code cannot change the application's rows."""
    rows = [{"id": "1"}]
    doc = next(IterableSource(lambda: rows).iter_documents())
    doc["id"] = "changed"
    assert rows == [{"id": "1"}]


def test_stream_batches() -> None:
    """Batches hold at most batch_size documents."""
    source = IterableSource(lambda: ROWS)
    assert [len(b) for b in source.stream_batches(2)] == [2, 1]
    with pytest.raises(ValueError, match="batch_size"):
        list(source.stream_batches(0))


def test_abandoned_iteration_closes_the_generator() -> None:
    """Stopping early closes the application's generator (releases its session)."""
    factory = _Counter(ROWS)
    source = IterableSource(factory, sample_size=1)
    source.discover_schema()
    assert factory.closed == 1
    documents = source.iter_documents()
    next(documents)
    documents.close()
    assert factory.closed == 2


def test_abandoned_batches_and_changes_close_the_generator() -> None:
    """Closing stream_batches or iter_changes early closes the inner generator."""
    factory = _Counter(ROWS)
    changes = _Counter(ROWS)
    source = IterableSource(factory, changes_factory=lambda since: changes())
    batches = source.stream_batches(1)
    next(batches)
    batches.close()
    assert factory.closed == 1
    changed = source.iter_changes(0)
    next(changed)
    changed.close()
    assert changes.closed == 1


def test_discover_schema_inferred_or_given() -> None:
    """The schema is inferred from a sample unless one is given."""
    inferred = IterableSource(lambda: ROWS, exclude=["updated"]).discover_schema()
    assert set(inferred.names()) == {"id", "title", "year"}
    given = fields.Schema(id=fields.ID(unique=True))
    assert IterableSource(lambda: ROWS, schema=given).discover_schema() is given
    assert IterableSource(list).discover_schema().names() == []


def test_iter_changes_moves_the_watermark() -> None:
    """iter_changes yields changed rows and records the last incremental value."""
    source = IterableSource(lambda: ROWS, changes_factory=_changes, incremental_field="updated")
    assert [d["id"] for d in source.iter_changes(1)] == ["2", "3"]
    assert source.watermark == 3
    assert list(source.iter_changes(source.watermark)) == []
    assert source.metadata()["incremental"] is True


def test_iter_changes_without_changes_factory() -> None:
    """Incremental sync needs a changes_factory."""
    source = IterableSource(lambda: ROWS)
    with pytest.raises(DataSourceError, match="changes_factory"):
        list(source.iter_changes(0))
    assert source.metadata() == {
        "type": "iterable",
        "name": "rows",
        "id_field": None,
        "incremental_field": None,
        "incremental": False,
    }


def test_invalid_arguments() -> None:
    """The factory must be callable and sample_size positive."""
    with pytest.raises(TypeError, match="factory"):
        IterableSource(ROWS)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="sample_size"):
        IterableSource(lambda: ROWS, sample_size=0)
    assert IterableSource(lambda: ROWS).health_check() is True


def test_index_from_iterable_source_with_upserts() -> None:
    """Rows pushed by the application index, then changes upsert by id."""
    source = IterableSource(lambda: ROWS, changes_factory=_changes, id_field="id")
    schema = fields.Schema(
        id=fields.ID(stored=True, unique=True), title=fields.TEXT(stored=True), year=fields.NUMERIC
    )
    ix = RamStorage().create_index(schema)
    with BatchIndexWriter(ix) as writer:
        for batch in source.stream_batches(2):
            writer.add_batch(batch)
    rows_changed = [{"id": "2", "title": "beta remix", "year": 2002, "updated": 9}]
    changed = IterableSource(lambda: [], changes_factory=lambda since: rows_changed)
    with BatchIndexWriter(ix) as writer:
        writer.update_batch(list(changed.iter_changes(3)))
    assert ix.doc_count() == 3
    with ix.searcher() as searcher:
        assert searcher.document(id="2")["title"] == "beta remix"


# --- AsyncIterableSource ------------------------------------------------------------


class _AsyncCounter:
    """Async factory that counts calls and records when its generator closes."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.calls = 0
        self.closed = 0

    async def __call__(self) -> AsyncIterator[dict[str, Any]]:
        self.calls += 1
        try:
            for row in self.rows:
                yield row
        finally:
            self.closed += 1


async def _achanges(since: Any) -> AsyncIterator[dict[str, Any]]:
    for row in ROWS:
        if row["updated"] > since:
            yield row


@pytest.mark.asyncio
async def test_async_source_reads_and_reruns() -> None:
    """The async factory runs on each read; the constructor does no I/O."""
    factory = _AsyncCounter(ROWS)
    source = AsyncIterableSource(factory, name="tracks", id_field="id")
    assert factory.calls == 0
    assert [d["id"] async for d in source.aiter_documents()] == ["1", "2", "3"]
    assert [len(b) async for b in source.astream_batches(2)] == [2, 1]
    assert factory.calls == 2
    assert source.name == "async_iterable:tracks"
    assert isinstance(source, AsyncDataSource)
    assert await source.ahealth_check() is True


@pytest.mark.asyncio
async def test_async_row_mapper_sync_or_coroutine() -> None:
    """The row mapper may be a plain function or a coroutine function."""

    async def amap(row: dict[str, Any]) -> dict[str, Any] | None:
        return None if row["id"] == "1" else {"id": row["id"]}

    source = AsyncIterableSource(_AsyncCounter(ROWS), row_mapper=amap)
    assert [d async for d in source.aiter_documents()] == [{"id": "2"}, {"id": "3"}]
    sync_mapped = AsyncIterableSource(_AsyncCounter(ROWS), row_mapper=lambda r: {"y": r["year"]})
    assert [d["y"] async for d in sync_mapped.aiter_documents()] == [2001, 2002, 2003]


@pytest.mark.asyncio
async def test_async_schema_changes_and_closing() -> None:
    """Schema sampling stops early and closes the generator; changes move the watermark."""
    factory = _AsyncCounter(ROWS)
    source = AsyncIterableSource(
        factory, changes_factory=_achanges, incremental_field="updated", sample_size=2
    )
    schema = await source.adiscover_schema()
    assert {"id", "title", "year"} <= set(schema.names())
    assert factory.closed == 1
    assert [d["id"] async for d in source.aiter_changes(2)] == ["3"]
    assert source.watermark == 3
    given = fields.Schema(id=fields.ID)
    assert await AsyncIterableSource(factory, schema=given).adiscover_schema() is given
    assert (await AsyncIterableSource(_AsyncCounter([])).adiscover_schema()).names() == []


@pytest.mark.asyncio
async def test_async_errors() -> None:
    """Missing changes_factory, a sync factory result and bad batch sizes are errors."""
    source = AsyncIterableSource(_AsyncCounter(ROWS))
    with pytest.raises(DataSourceError, match="changes_factory"):
        [d async for d in source.aiter_changes(0)]
    with pytest.raises(TypeError, match="async iterable"):
        [d async for d in AsyncIterableSource(lambda: ROWS).aiter_documents()]  # type: ignore[arg-type,return-value]
    with pytest.raises(ValueError, match="batch_size"):
        [b async for b in source.astream_batches(0)]
    with pytest.raises(TypeError, match="factory"):
        AsyncIterableSource(ROWS)  # type: ignore[arg-type]


# --- DataSourceConfig -------------------------------------------------------------------


def test_config_builds_iterable_sources() -> None:
    """DataSourceConfig creates both sources from code-provided factories."""
    sync_source = DataSourceConfig(type="iterable", factory=lambda: ROWS, id_field="id").create()
    assert isinstance(sync_source, IterableSource)
    assert sync_source.id_field == "id"
    async_source = DataSourceConfig(
        type="async_iterable", factory=_AsyncCounter(ROWS), incremental_field="updated"
    ).create()
    assert isinstance(async_source, AsyncIterableSource)
    with pytest.raises(ValueError, match="factory"):
        DataSourceConfig(type="iterable").create()
