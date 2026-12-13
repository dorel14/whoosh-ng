"""Tortoise ORM DataSource implementation (optional backend).

Author: dorel14
Version: 3.0.0
"""

import logging
from collections.abc import Iterator, Mapping
from typing import Any

from whoosh_modern.exceptions import DataSourceError

logger = logging.getLogger(__name__)

Document = Mapping[str, Any]


class TortoiseSource:
    """Tortoise ORM data source implementing the DataSource protocol.

    Supports selecting from a Tortoise ORM model.

    Uses Tortoise field metadata to infer the Whoosh schema directly, so
    ``SchemaDiscovery`` is not needed here.

    Example:
        from tortoise import Tortoise
        from whoosh_modern.data_sources.tortoise_ds import TortoiseSource

        await Tortoise.init(db_url="sqlite://:memory:", modules={"models": ["models"]})
        source = TortoiseSource(model=Article)

    Args:
        model: A Tortoise ORM model class to query for documents.
        incremental_field: Optional column name used for incremental
            (delta) sync; documents with a greater value than the
            last-sync marker are yielded by :meth:`iter_changes`.
        id_field: Optional name of the primary-key or unique-column
            used to identify documents.
        sample_size: Number of records to examine when inferring
            schema or sampling values.
    """

    def __init__(
        self,
        model: Any,
        incremental_field: str | None = None,
        id_field: str | None = None,
        sample_size: int = 5,
    ) -> None:
        self._model = model
        self.incremental_field = incremental_field
        self.id_field = id_field
        self.sample_size = sample_size
        self._schema: Any = None

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            A string in the form ``tortoise:<db_table>``.
        """
        return f"tortoise:{self._model._meta.db_table}"

    def health_check(self) -> bool:
        """Return True if the Tortoise ORM connection is healthy.

        Returns:
            ``True`` if Tortoise ORM has been initialised, ``False``
            otherwise.
        """
        try:
            from tortoise import Tortoise  # pyright: ignore[reportMissingImports]

            return bool(Tortoise.is_inited())
        except Exception:
            return False

    def reset_schema(self) -> None:
        """Forget the cached discovered schema.

        The next schema discovery reads the source again, so a
        :class:`~whoosh_modern.views.search.SearchView` drift check sees
        columns added or removed since the first discovery.
        """
        self._schema = None

    def discover_schema(self) -> Any:
        """Discover schema from Tortoise ORM model fields.

        Inspects the model's field metadata and maps each field to a
        corresponding Whoosh field type.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            model definition.

        Raises:
            DataSourceError: If no model was provided.
        """
        if self._schema is not None:
            return self._schema

        if self._model is None:
            raise DataSourceError(
                "TortoiseSource requires a 'model' to discover schema",
                source="tortoise",
            )

        columns: dict[str, Any] = {}
        for field_name, field in self._model._meta.fields_map.items():
            columns[field_name] = self._map_tortoise_field(field)

        from whoosh.fields import Schema

        self._schema = Schema(**columns)
        return self._schema

    def _map_tortoise_field(self, field: Any) -> Any:
        """Map Tortoise ORM field to Whoosh field.

        Delegates to the canonical
        :meth:`whoosh_modern.models.base.TypeMapper.map_dtype`, using the
        Tortoise field class name as the dtype name.

        Args:
            field: A Tortoise ORM field instance.

        Returns:
            A Whoosh field instance (``TEXT``, ``NUMERIC``,
            ``BOOLEAN``, or ``DATETIME``) configured as stored.
        """
        from whoosh_modern.models.base import TypeMapper

        return TypeMapper.map_dtype(type(field).__name__)

    async def _fetch_all(self) -> list[dict[str, Any]]:
        """Fetch all records from the Tortoise model.

        Returns:
            A list of dictionaries, each representing a model record.

        Raises:
            DataSourceError: If no model was provided.
        """
        if self._model is None:
            raise DataSourceError(
                "TortoiseSource requires a 'model' to fetch documents",
                source="tortoise",
            )
        queryset = self._model.all()
        return list(await queryset.values())

    def iter_documents(self) -> Iterator[Document]:
        """Yield documents from the Tortoise ORM model.

        Runs the async fetch operation in a synchronous context,
        either via ``asyncio.run`` or a thread executor when an event
        loop is already running.

        Yields:
            Document dictionaries from the model table.
        """
        import asyncio

        coro = self._fetch_all()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            docs = asyncio.run(coro)
        else:
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, coro)
                docs = future.result()
        yield from docs

    def iter_changes(self, since: Any) -> Iterator[Document]:
        """Yield documents changed since a timestamp (not implemented for Tortoise).

        Args:
            since: A timestamp or cursor value (accepted but ignored).

        Yields:
            Nothing — incremental changes are not supported for this
            data source.
        """
        return iter([])

    def document_count(self) -> int:
        """Return total document count.

        Returns:
            The number of records in the model table.

        Raises:
            DataSourceError: If no model was provided.
        """
        import asyncio

        if self._model is None:
            raise DataSourceError(
                "TortoiseSource requires a 'model' to count documents",
                source="tortoise",
            )

        async def _count() -> int:
            return int(await self._model.all().count())

        coro = _count()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        else:
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, coro)
                return future.result()

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this Tortoise source.

        Returns:
            A dictionary with keys ``type``, ``table``,
            ``incremental_field``, and ``id_field``.
        """
        return {
            "type": "tortoise",
            "table": self._model._meta.db_table,
            "incremental_field": self.incremental_field,
            "id_field": self.id_field,
        }
