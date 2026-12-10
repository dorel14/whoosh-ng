"""DataSource Compiler for pre-compiled transformations.

Pre-compiles data source transformations to reduce per-row Python overhead.
Inspired by Pydantic v2, Polars, and SQLAlchemy compiled queries.

Author: dorel14
Version: 3.0.0

Example::

    source = FastCSVSource("data.csv")
    mapper = source.compile()
    for row in csv_reader:
        doc = mapper(row)  # Zero per-row overhead after compilation
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

DocumentMapper = Callable[[Any], dict[str, Any]]


class CompiledDataSource:
    """Wrapper around a DataSource that provides a compiled mapper.

    The compiled mapper is a callable that transforms raw data rows
    into Whoosh documents with minimal Python overhead.

    Example::

        compiled = CompiledDataSource(source)
        mapper = compiled.mapper()
        for row in source.iter_rows():
            doc = mapper(row)
    """

    def __init__(self, source: Any) -> None:
        """Initialize the compiled data source wrapper.

        Args:
            source: The underlying data source object to wrap.
        """
        self._source = source

    @property
    def source(self) -> Any:
        """The underlying data source object."""
        return self._source

    def mapper(self) -> DocumentMapper:
        """Return a compiled document mapper for this data source.

        The mapper transforms raw data rows into Whoosh documents.
        For sources that support compilation, this avoids per-row
        Python overhead.

        Returns:
            A callable that maps a raw data row to a document dict.
        """
        if hasattr(self._source, "compile_mapper"):
            return self._source.compile_mapper()  # type: ignore[no-any-return]
        return self._default_mapper()

    def _default_mapper(self) -> DocumentMapper:
        """Return a default mapper that passes through dicts.

        Returns:
            A callable that converts a row to a dict, using ``to_dict``
            if available, or returning the dict directly.
        """
        _source = self._source

        def mapper(row: Any) -> dict[str, Any]:
            if hasattr(row, "to_dict"):
                return row.to_dict()  # type: ignore[no-any-return]
            if isinstance(row, dict):
                return row
            return dict(row) if row else {}

        return mapper

    def stream_batches(self, batch_size: int = 1000) -> Any:
        """Return an optimized batch iterator.

        Uses the data source's native ``stream_batches`` if available,
        otherwise falls back to the default implementation.

        Args:
            batch_size: Number of documents per batch. Defaults to 1000.

        Returns:
            An iterator yielding lists of document dicts.
        """
        if hasattr(self._source, "stream_batches"):
            return self._source.stream_batches(batch_size=batch_size)
        return self._default_stream_batches(batch_size)

    def _default_stream_batches(self, batch_size: int) -> Any:
        """Default batch streaming using iter_documents.

        Args:
            batch_size: Number of documents per batch.

        Yields:
            Lists of document dicts of up to ``batch_size`` documents.
        """
        batch: list[dict[str, Any]] = []
        for doc in self._source.iter_documents():
            batch.append(dict(doc))
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    def __repr__(self) -> str:
        """Return a string representation of this compiled data source.

        Returns:
            A string in the form ``CompiledDataSource(source=<source!r>)``.
        """
        return f"CompiledDataSource(source={self._source!r})"


class BatchAnalyzer:
    """Filter documents to the schema fields and add them to a writer in batches.

    Each document is reduced to the fields listed in ``schema_fields`` (all
    fields are kept when it is ``None``) and passed to
    ``writer.add_document``.

    Example::

        analyzer = BatchAnalyzer(writer, batch_size=5000)
        for batch in source.stream_batches(batch_size=5000):
            analyzer.process_batch(batch)
        analyzer.flush()
    """

    def __init__(
        self,
        writer: Any,
        batch_size: int = 5000,
        cache_size: int | None = None,
        schema_fields: set[str] | None = None,
    ) -> None:
        """Initialize the batch analyzer.

        Args:
            writer: The index writer to add documents to.
            batch_size: Number of documents processed per batch. Defaults to 5000.
            cache_size: Deprecated and ignored, kept for backwards
                compatibility. The former per-document cache keyed documents
                on their joined string values, so two different documents
                could share a key and the second one was indexed with the
                first one's content.
            schema_fields: Optional set of field names to keep. If ``None``,
                all fields are kept.
        """
        self._writer = writer
        self._batch_size = batch_size
        self._schema_fields = schema_fields
        self._processed = 0

    def _process_document(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Filter a document to the schema fields.

        Args:
            doc: The document dict to process.

        Returns:
            A new dict holding only the schema fields, or ``doc`` itself when
            no schema fields were given.
        """
        if self._schema_fields is None:
            return doc
        return {k: v for k, v in doc.items() if k in self._schema_fields}

    def process_batch(self, docs: list[dict[str, Any]]) -> int:
        """Process a batch of documents.

        Each document is filtered, then added to the writer.

        Args:
            docs: List of document dicts.

        Returns:
            The number of documents processed.
        """
        for doc in docs:
            self._writer.add_document(**self._process_document(doc))
        self._processed += len(docs)
        return len(docs)

    def flush(self) -> int:
        """Return the total number of documents processed.

        Returns:
            The total number of documents processed.
        """
        return self._processed

    @property
    def processed(self) -> int:
        """int: Total number of documents processed."""
        return self._processed

    @property
    def cache_hits(self) -> int:
        """int: Always 0. Kept for backwards compatibility (no cache anymore)."""
        return 0
