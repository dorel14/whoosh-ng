"""SearchView that integrates all data source components.

Author: dorel14
Version: 3.0.0
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from whoosh.fields import Schema
from whoosh.index import create_in, exists_in, open_dir
from whoosh.middleware.chain import MiddlewareChain
from whoosh.middleware.context import MiddlewareContext
from whoosh.middleware.wrappers import MiddlewareWriter
from whoosh_modern.data_sources.changes import ChangeEventDataSource
from whoosh_modern.exceptions import SchemaMismatchError, ValidationError
from whoosh_modern.middleware import Middleware
from whoosh_modern.schema_discovery import coerce_for_field, compare_schemas, resolve_field_type
from whoosh_modern.validation import ValidationFramework, ValidationResult

logger = logging.getLogger(__name__)


class SearchView:
    """View that integrates a DataSource with Whoosh indexing.

    Provides a high-level interface for building, refreshing, and reindexing
    a Whoosh index from any DataSource implementation. Supports incremental
    refreshes, schema evolution, and multi-level validation.

    Attributes:
        name: Human-readable name for this search view.
        source: The DataSource providing documents for indexing.
        fields: Optional field type overrides applied during schema building.
        facets: Facet configuration dict keyed by field name.
        incremental_field: Field name used for incremental refresh tracking.
        strict: If True, raises on validation errors instead of logging.
        middleware: List of Middleware instances applied during processing.
        schema_version: Schema version string stored in index metadata.
    """

    def __init__(
        self,
        name: str,
        source: Any,
        fields: dict[str, Any] | None = None,
        facets: dict[str, dict[str, Any]] | None = None,
        incremental_field: str | None = None,
        strict: bool = False,
        middleware: list[Middleware] | None = None,
        schema_version: str | None = None,
        on_schema_change: str = "error",
    ) -> None:
        """Initialize a SearchView.

        Args:
            name: Human-readable name for this search view.
            source: The DataSource providing documents for indexing.
            fields: Optional field type overrides applied during schema building.
            facets: Facet configuration dict keyed by field name.
            incremental_field: Field name used for incremental refresh tracking.
            strict: If True, raises ValidationError on failed validation.
            middleware: List of Middleware instances applied during processing.
            schema_version: Schema version string; defaults to "1.0".
            on_schema_change: Behaviour when an existing index has a different
                schema: ``"error"`` (default), ``"rebuild"``, ``"warn"`` or ``"ignore"``.
        """
        self.name = name
        self.source = source
        self.fields = fields or {}
        self.facets = facets or {}
        self.incremental_field = incremental_field
        self.strict = strict
        self.middleware = middleware or []
        self.schema_version = schema_version or "1.0"
        if on_schema_change not in ("error", "rebuild", "warn", "ignore"):
            raise ValueError(
                f"on_schema_change must be error|rebuild|warn|ignore, got {on_schema_change!r}"
            )
        self.on_schema_change = on_schema_change
        self._validator = ValidationFramework()
        self._validation_results: list[ValidationResult] = []
        self._index: Any | None = None
        self._index_path: str | None = None
        self._last_sync_value: Any = None
        self._schema: Schema | None = None

    def build(self, index_path: str) -> Any:
        """Create and populate index from source.

        Discover the schema from the data source, apply field overrides,
        run validation, and create or open a Whoosh index at ``index_path``.

        Args:
            index_path: Path to the Whoosh index directory.

        Returns:
            The Whoosh Index object.

        Raises:
            ValidationError: If validation fails in strict mode.
        """
        self._index_path = index_path

        # Discover schema
        schema = self.source.discover_schema()
        self._schema = schema

        # Apply field overrides
        schema = self._apply_field_overrides(schema)

        # Run validation
        self._validation_results = self._validator.validate(self.source)

        if self.strict:
            failed = [r for r in self._validation_results if not r.passed]
            if failed:
                raise ValidationError(
                    "Validation failed in strict mode",
                )

        # Create index directory if needed
        os.makedirs(index_path, exist_ok=True)

        # Create index
        if exists_in(index_path):
            existing = open_dir(index_path)
            diff = compare_schemas(existing.schema, schema)
            if not diff or self.on_schema_change == "ignore":
                self._index = existing
            elif self.on_schema_change == "warn":
                logger.warning("Index schema differs from source schema: %s", diff.summary())
                self._index = existing
            elif self.on_schema_change == "rebuild":
                self._index = create_in(index_path, schema)
            else:
                raise SchemaMismatchError(
                    f"Index at {index_path!r} has a different schema ({diff.summary()}). "
                    "Use on_schema_change='rebuild' or 'ignore' to proceed.",
                    diff=diff,
                )
        else:
            self._index = create_in(index_path, schema)

        # Populate index
        with self._middleware_writer(self._index.writer()) as writer:
            for doc in self.source.iter_documents():
                writer.add_document(**self._coerce_doc(doc, schema))

        self._store_schema_metadata()

        return self._index

    def refresh(self) -> int:
        """Perform an incremental refresh of the index.

        Uses the ``incremental_field`` to fetch only changed documents
        since the last sync and updates them in the index. The next sync
        starts after the highest ``incremental_field`` value seen (the
        current local time when no processed document carries it). When the source
        implements :class:`~whoosh_modern.data_sources.changes.ChangeEventDataSource`
        (for example a SQL source with ``deleted_column``), delete events
        remove documents from the index by the source's ``id_field``.

        Returns:
            The count of documents that were updated or deleted.

        Raises:
            RuntimeError: If the index has not been built yet.
        """
        if self._index is None or self._index_path is None:
            raise RuntimeError("Index not built yet, call build() first")

        if not self.incremental_field:
            return 0

        since = self._last_sync_value if self._last_sync_value else datetime.min

        count = 0
        watermark: Any = None
        incremental_field = self.incremental_field

        def seen(doc: Mapping[str, Any] | None) -> None:
            nonlocal watermark
            value = doc.get(incremental_field) if doc is not None else None
            if value is not None and (watermark is None or value > watermark):
                watermark = value

        schema = self._schema if self._schema is not None else self.source.discover_schema()
        with self._middleware_writer(self._index.writer()) as writer:
            if isinstance(self.source, ChangeEventDataSource):
                id_field = getattr(self.source, "id_field", None)
                for change in self.source.iter_change_events(since):
                    if change.kind == "delete":
                        if not id_field:
                            raise ValueError("source emitted a delete event but has no id_field")
                        key = self._coerce_doc({id_field: change.doc_id}, schema).get(
                            id_field, change.doc_id
                        )
                        writer.delete_by_term(id_field, key)
                    else:
                        assert change.document is not None
                        writer.update_document(**self._coerce_doc(change.document, schema))
                    seen(change.document)
                    count += 1
            else:
                for doc in self.source.iter_changes(since):
                    writer.update_document(**self._coerce_doc(doc, schema))
                    seen(doc)
                    count += 1

        if count > 0:
            self._last_sync_value = watermark if watermark is not None else datetime.now()

        return count

    def reindex(self) -> int:
        """Perform a full reindex of all documents from the source.

        Returns:
            The count of documents that were indexed.

        Raises:
            RuntimeError: If the index has not been built yet.
        """
        if self._index_path is None:
            raise RuntimeError("Index not built yet, call build() first")
        assert self._index is not None

        schema = self._schema if self._schema is not None else self.source.discover_schema()
        schema = self._apply_field_overrides(schema)

        count = 0
        with self._middleware_writer(self._index.writer()) as writer:
            for doc in self.source.iter_documents():
                writer.add_document(**self._coerce_doc(doc, schema))
                count += 1
        return count

    def validate(self) -> list[ValidationResult]:
        """Run all validation levels against the data source.

        Returns:
            A list of ValidationResult objects, one per validation level.
        """
        return self._validator.validate(self.source)

    def _apply_field_overrides(self, schema: Schema) -> Schema:
        """Apply field type overrides from the fields parameter.

        Also injects embedding target fields declared by any
        :class:`EmbeddingMiddleware` so that the generated schema always
        contains the fields required to store computed vectors.

        Args:
            schema: The original discovered Whoosh Schema.

        Returns:
            A new Schema with overridden field types where specified.
        """
        fields: dict[str, Any] = {}
        for field_name, field_type in schema.items():
            fields[field_name] = field_type

        for field_name, field_type in self.fields.items():
            fields[field_name] = resolve_field_type(field_type)

        for middleware in self.middleware:
            embedding_fields = getattr(middleware, "_embedding_fields", None)
            if embedding_fields:
                for field_config in embedding_fields:
                    target_field = field_config.get("target_field")
                    if target_field and target_field not in fields:
                        from whoosh_modern.fields import VECTOR

                        fields[target_field] = VECTOR()
            else:
                target_field = getattr(middleware, "_target_field", None)
                if target_field and target_field not in fields:
                    from whoosh_modern.fields import VECTOR

                    fields[target_field] = VECTOR()

        return Schema(**fields)

    def _coerce_doc(self, doc: dict[str, Any], schema: Schema) -> dict[str, Any]:
        """Keep the schema fields of a document, coerced to their declared type.

        Args:
            doc: Source document as a dict.
            schema: The Whoosh Schema to use for type checking.

        Returns:
            A new dict holding only the schema fields.
        """
        return {
            field_name: coerce_for_field(doc[field_name], field_type, field_name)
            for field_name, field_type in schema.items()
            if field_name in doc
        }

    def _prepare_doc(self, doc: dict[str, Any], schema: Schema) -> dict[str, Any]:
        """Prepare a document for indexing.

        Coerces the schema fields (see :meth:`_coerce_doc`) and runs the
        middleware ``before_index`` hooks. Indexing itself goes through
        :meth:`_middleware_writer`, which runs the same hooks; this helper
        only previews the result.

        Args:
            doc: Source document as a dict.
            schema: The Whoosh Schema to use for type checking.

        Returns:
            Prepared document dict ready for indexing.
        """
        prepared = self._coerce_doc(doc, schema)
        if not self.middleware:
            return prepared
        context = MiddlewareContext("index")
        context.document = prepared
        context = MiddlewareChain(list(self.middleware)).run_before("before_index", context)
        return context.document if context.document is not None else prepared

    def _middleware_writer(self, writer: Any) -> MiddlewareWriter:
        """Wrap a writer so documents go through the middleware chain.

        The wrapper handles documents deferred by middleware (batch
        embedding): they are written with their original operation before
        the commit, and dropped if the write is cancelled.

        Args:
            writer: The index writer to wrap.

        Returns:
            The wrapping :class:`~whoosh.middleware.wrappers.MiddlewareWriter`.
        """
        return MiddlewareWriter(writer, MiddlewareChain(list(self.middleware)))

    def _store_schema_metadata(self) -> None:
        """Store schema version and update timestamp in a sidecar JSON file.

        Writes ``schema_metadata.json`` inside the index directory so the
        metadata does not become an extra searchable document.
        """
        if self._index is None or self._index_path is None:
            return

        metadata_path = Path(self._index_path) / "schema_metadata.json"
        try:
            metadata_path.write_text(
                json.dumps(
                    {
                        "schema_version": self.schema_version,
                        "updated_at": time.time(),
                    }
                )
            )
        except Exception:
            logger.debug("Could not store schema metadata", exc_info=True)

    def check_schema_version(self) -> bool:
        """Check if the stored schema version matches the current version.

        Returns:
            True if the schema is up to date, False otherwise.
        """
        if self._index is None or self._index_path is None:
            return True

        metadata_path = Path(self._index_path) / "schema_metadata.json"
        if not metadata_path.exists():
            return False

        try:
            data = json.loads(metadata_path.read_text())
            return cast(bool, data.get("schema_version") == self.schema_version)
        except Exception:
            return False

    def evolve_schema(self, new_fields: dict[str, Any]) -> None:
        """Evolve the schema by adding new fields without a full reindex.

        Args:
            new_fields: Dict of field_name -> Whoosh field type to add.

        Raises:
            RuntimeError: If the index has not been built yet.
        """
        if self._index is None or self._index_path is None:
            raise RuntimeError("Index not built yet, call build() first")

        assert self._schema is not None
        existing_fields = {name for name, _ in self._schema.items()}
        fields_to_add = {name: ft for name, ft in new_fields.items() if name not in existing_fields}

        if not fields_to_add:
            return

        from whoosh.index import open_dir

        ix = open_dir(self._index_path)
        with ix.writer() as writer:
            for field_name, field_type in fields_to_add.items():
                try:
                    writer.add_field(field_name, field_type)
                except Exception:
                    logger.debug("Could not add field %s", field_name, exc_info=True)
