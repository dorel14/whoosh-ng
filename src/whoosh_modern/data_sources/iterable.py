"""Data sources fed by the application: any iterable or async iterable of rows.

:class:`IterableSource` and :class:`AsyncIterableSource` let an application
index data it already reads itself, without giving whoosh-ng a database
connection. For example, an API whose rule is "only the API talks to the
database" can stream rows from its own ``AsyncSession``::

    async def rows():
        async with sessionmaker() as session:
            result = await session.stream(select(Track))
            async for track in result.scalars():
                yield {"id": str(track.id), "title": track.title}

    source = AsyncIterableSource(rows, id_field="id")
    async for batch in source.astream_batches(500):
        writer.update_batch(batch)

The source stores *factories*, not iterators: each call to
``iter_documents()`` (or ``aiter_documents()``) calls the factory again, so a
source can be read any number of times. The constructor does no I/O.
"""

from __future__ import annotations

import inspect
from collections.abc import (
    AsyncGenerator,
    AsyncIterable,
    Callable,
    Generator,
    Iterable,
    Mapping,
)
from contextlib import closing
from typing import Any

from whoosh.fields import Schema
from whoosh_modern.data_sources.capabilities import Capability, derive_capabilities
from whoosh_modern.data_sources.contract import find_by_id
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

__all__ = ["AsyncIterableSource", "IterableSource"]

RowMapper = Callable[[Mapping[str, Any]], Any]


class _IterableSourceBase:
    """Options and helpers shared by the sync and async sources."""

    _kind = "iterable"

    def __init__(
        self,
        *,
        name: str,
        row_mapper: RowMapper | None,
        schema: Schema | None,
        id_field: str | None,
        incremental_field: str | None,
        sample_size: int,
        overrides: Mapping[str, Any] | None,
        exclude: Iterable[str] | None,
    ) -> None:
        if sample_size < 1:
            raise ValueError("sample_size must be >= 1")
        self._name = name
        self.row_mapper = row_mapper
        self.schema = schema
        self.id_field = id_field
        self.incremental_field = incremental_field
        self.sample_size = sample_size
        self.overrides = dict(overrides) if overrides else None
        self.exclude = list(exclude) if exclude else None
        #: ``incremental_field`` value of the last document yielded by a
        #: changes stream, to pass as ``since`` to the next sync.
        self.watermark: Any = None

    @property
    def name(self) -> str:
        """Return the source name, ``"iterable:<name>"`` or ``"async_iterable:<name>"``."""
        return f"{self._kind}:{self._name}"

    def _track(self, doc: dict[str, Any]) -> None:
        """Move the watermark to ``doc``'s ``incremental_field`` value."""
        if self.incremental_field is not None and self.incremental_field in doc:
            self.watermark = doc[self.incremental_field]

    def _schema_from(self, sample: list[dict[str, Any]]) -> Schema:
        """Infer a schema from sample documents (empty sample: empty schema)."""
        if not sample:
            return Schema()
        return SchemaDiscovery.from_sample(
            sample,
            sample_size=self.sample_size,
            overrides=self.overrides,
            exclude=self.exclude,
        )

    def metadata(self) -> dict[str, Any]:
        """Return descriptive metadata about the source."""
        return {
            "type": self._kind,
            "name": self._name,
            "id_field": self.id_field,
            "incremental_field": self.incremental_field,
            "incremental": self._has_changes(),
        }

    def _has_changes(self) -> bool:
        raise NotImplementedError


def _no_changes_error(source: str) -> DataSourceError:
    return DataSourceError(
        "this source has no changes_factory: incremental sync is not available",
        source=source,
    )


class IterableSource(_IterableSourceBase):
    """Data source over rows produced by an application callable.

    Args:
        factory: Called with no argument for each read; returns an iterable
            of row mappings (a list, a generator...).
        name: Name used in :attr:`name` and logs.
        changes_factory: Optional; called with ``since`` and returns the rows
            changed after it. Enables :meth:`iter_changes`.
        row_mapper: Optional; turns a row into a document dict, or returns
            None to skip the row.
        schema: Schema to return from :meth:`discover_schema` instead of
            inferring one.
        id_field: Name of the unique document id field, for upserts.
        incremental_field: Field whose last value becomes :attr:`watermark`
            during :meth:`iter_changes`.
        sample_size: Documents read to infer the schema.
        overrides: Field types forced during schema inference.
        exclude: Fields left out of the inferred schema.
    """

    _kind = "iterable"

    def __init__(
        self,
        factory: Callable[[], Iterable[Mapping[str, Any]]],
        *,
        name: str = "rows",
        changes_factory: Callable[[Any], Iterable[Mapping[str, Any]]] | None = None,
        row_mapper: RowMapper | None = None,
        schema: Schema | None = None,
        id_field: str | None = None,
        incremental_field: str | None = None,
        sample_size: int = 100,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> None:
        if not callable(factory):
            raise TypeError("factory must be a callable returning an iterable of rows")
        super().__init__(
            name=name,
            row_mapper=row_mapper,
            schema=schema,
            id_field=id_field,
            incremental_field=incremental_field,
            sample_size=sample_size,
            overrides=overrides,
            exclude=exclude,
        )
        self.factory = factory
        self.changes_factory = changes_factory

    def _has_changes(self) -> bool:
        return self.changes_factory is not None

    def capabilities(self) -> frozenset[Capability]:
        """Return the capabilities of this source.

        ``INCREMENTAL`` is claimed only when a ``changes_factory`` is set.

        Returns:
            The derived capabilities, adjusted for ``changes_factory``.
        """
        caps = derive_capabilities(self)
        return caps if self.changes_factory is not None else caps - {Capability.INCREMENTAL}

    def get(self, doc_id: Any) -> dict[str, Any] | None:
        """Return the document whose ``id_field`` equals ``doc_id``.

        Calls the factory and scans it; fine for in-memory data, costly for
        a large remote source.

        Args:
            doc_id: Identifier value.

        Returns:
            The document, or ``None`` if there is none.

        Raises:
            DataSourceError: If ``id_field`` is not set.
        """
        with closing(self.iter_documents()) as documents:
            found = find_by_id(documents, self.id_field, doc_id, source=self.name)
        return dict(found) if found is not None else None

    def _documents(
        self, rows: Iterable[Mapping[str, Any]]
    ) -> Generator[dict[str, Any], None, None]:
        """Map ``rows`` to documents and close the iterator when done or abandoned."""
        iterator = iter(rows)
        try:
            for row in iterator:
                doc = self.row_mapper(row) if self.row_mapper is not None else dict(row)
                if doc is not None:
                    yield doc
        finally:
            close = getattr(iterator, "close", None)
            if close is not None:
                close()

    def iter_documents(self) -> Generator[dict[str, Any], None, None]:
        """Yield every document, calling the factory again.

        Yields:
            Document dicts.
        """
        yield from self._documents(self.factory())

    def stream_batches(self, batch_size: int = 1000) -> Generator[list[dict[str, Any]], None, None]:
        """Yield documents in lists of at most ``batch_size``.

        Args:
            batch_size: Maximum documents per batch.

        Yields:
            Lists of document dicts.
        """
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        batch: list[dict[str, Any]] = []
        with closing(self.iter_documents()) as documents:
            for doc in documents:
                batch.append(doc)
                if len(batch) >= batch_size:
                    yield batch
                    batch = []
        if batch:
            yield batch

    def iter_changes(self, since: Any) -> Generator[dict[str, Any], None, None]:
        """Yield the documents changed after ``since`` and move :attr:`watermark`.

        Args:
            since: Value passed to ``changes_factory`` (for example the
                previous :attr:`watermark`).

        Yields:
            Changed document dicts.

        Raises:
            DataSourceError: If the source has no ``changes_factory``.
        """
        if self.changes_factory is None:
            raise _no_changes_error(self.name)
        with closing(self._documents(self.changes_factory(since))) as documents:
            for doc in documents:
                self._track(doc)
                yield doc

    def discover_schema(self) -> Schema:
        """Return the given schema, or infer one from the first documents.

        Inference calls the factory and reads up to ``sample_size`` documents.

        Returns:
            A Whoosh schema.
        """
        if self.schema is not None:
            return self.schema
        sample: list[dict[str, Any]] = []
        documents = self.iter_documents()
        try:
            for doc in documents:
                sample.append(doc)
                if len(sample) >= self.sample_size:
                    break
        finally:
            documents.close()
        return self._schema_from(sample)

    def health_check(self) -> bool:
        """Return True: the source has no connection of its own to check."""
        return True


class AsyncIterableSource(_IterableSourceBase):
    """Async data source over rows produced by an application callable.

    Same options as :class:`IterableSource`, but ``factory`` and
    ``changes_factory`` return async iterables (an async generator, an
    ``AsyncResult`` stream...), and ``row_mapper`` may be a coroutine
    function.
    """

    _kind = "async_iterable"

    def __init__(
        self,
        factory: Callable[[], AsyncIterable[Mapping[str, Any]]],
        *,
        name: str = "rows",
        changes_factory: Callable[[Any], AsyncIterable[Mapping[str, Any]]] | None = None,
        row_mapper: RowMapper | None = None,
        schema: Schema | None = None,
        id_field: str | None = None,
        incremental_field: str | None = None,
        sample_size: int = 100,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> None:
        if not callable(factory):
            raise TypeError("factory must be a callable returning an async iterable of rows")
        super().__init__(
            name=name,
            row_mapper=row_mapper,
            schema=schema,
            id_field=id_field,
            incremental_field=incremental_field,
            sample_size=sample_size,
            overrides=overrides,
            exclude=exclude,
        )
        self.factory = factory
        self.changes_factory = changes_factory

    def _has_changes(self) -> bool:
        return self.changes_factory is not None

    async def _documents(
        self, rows: AsyncIterable[Mapping[str, Any]]
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Map ``rows`` to documents and close the iterator when done or abandoned."""
        if not isinstance(rows, AsyncIterable):
            raise TypeError("the factory must return an async iterable")
        iterator = aiter(rows)
        try:
            async for row in iterator:
                if self.row_mapper is None:
                    doc = dict(row)
                else:
                    doc = self.row_mapper(row)
                    if inspect.isawaitable(doc):
                        doc = await doc
                if doc is not None:
                    yield doc
        finally:
            aclose = getattr(iterator, "aclose", None)
            if aclose is not None:
                await aclose()

    async def aiter_documents(self) -> AsyncGenerator[dict[str, Any], None]:
        """Yield every document, calling the factory again.

        Yields:
            Document dicts.
        """
        documents = self._documents(self.factory())
        try:
            async for doc in documents:
                yield doc
        finally:
            await documents.aclose()

    async def astream_batches(
        self, batch_size: int = 1000
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield documents in lists of at most ``batch_size``.

        Args:
            batch_size: Maximum documents per batch.

        Yields:
            Lists of document dicts.
        """
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        batch: list[dict[str, Any]] = []
        documents = self.aiter_documents()
        try:
            async for doc in documents:
                batch.append(doc)
                if len(batch) >= batch_size:
                    yield batch
                    batch = []
        finally:
            await documents.aclose()
        if batch:
            yield batch

    async def aiter_changes(self, since: Any) -> AsyncGenerator[dict[str, Any], None]:
        """Yield the documents changed after ``since`` and move :attr:`watermark`.

        Args:
            since: Value passed to ``changes_factory``.

        Yields:
            Changed document dicts.

        Raises:
            DataSourceError: If the source has no ``changes_factory``.
        """
        if self.changes_factory is None:
            raise _no_changes_error(self.name)
        documents = self._documents(self.changes_factory(since))
        try:
            async for doc in documents:
                self._track(doc)
                yield doc
        finally:
            await documents.aclose()

    async def adiscover_schema(self) -> Schema:
        """Return the given schema, or infer one from the first documents.

        Returns:
            A Whoosh schema.
        """
        if self.schema is not None:
            return self.schema
        sample: list[dict[str, Any]] = []
        documents = self.aiter_documents()
        try:
            async for doc in documents:
                sample.append(doc)
                if len(sample) >= self.sample_size:
                    break
        finally:
            await documents.aclose()
        return self._schema_from(sample)

    async def ahealth_check(self) -> bool:
        """Return True: the source has no connection of its own to check."""
        return True
