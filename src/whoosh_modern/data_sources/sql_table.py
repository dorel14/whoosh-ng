"""Table mode for SQL: scan one table with generated, dialect-quoted SQL.

:class:`SQLTableSource` reads a single table (or view-like object) through
SQLAlchemy 2 without any SQL text from the user. The statements are built
with ``select()`` on a reflected ``Table``, so identifiers are quoted by the
dialect and values are bound parameters. Table, schema and column names are
also checked against a strict identifier grammar before anything runs.

A full scan uses keyset pagination (``WHERE key > last ORDER BY key LIMIT n``),
never ``OFFSET``: cost per page stays flat and the position survives an
interruption. The key is the ``id_field`` (which must be unique), else
``key_columns`` (checked in the whole table), else the primary key, else a
unique key whose columns are never null. A table that declares none of these,
read without ``key_columns``, is refused with
:class:`~whoosh_modern.data_sources.errors.NoUsableKeyError`.
An incremental read orders by ``(incremental_field, key)``.

Sessions are read-only and statements are time-limited by
:class:`~whoosh_modern.data_sources.sql_safety.SQLSafety`. The connection URL
may hold secret references (``env:VAR``, ``${keyring:service/user}``), read
only when the first connection opens and never shown in ``repr`` or
``metadata()``.

``sqlalchemy`` is an optional dependency (the ``sql`` extra), imported lazily.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from whoosh.fields import Schema
from whoosh_modern.data_sources.capabilities import Capability, derive_capabilities
from whoosh_modern.data_sources.checkpoint import Checkpoint, CheckpointStore
from whoosh_modern.data_sources.contract import ValidationReport
from whoosh_modern.data_sources.errors import (
    ConnectionFailed,
    ConnectorConfigError,
    ConnectorUnavailable,
    NoUsableKeyError,
)
from whoosh_modern.data_sources.secrets import (
    MASK,
    SecretRef,
    redact,
    resolve_secrets,
)
from whoosh_modern.data_sources.sql import (
    _validate_identifier,  # pyright: ignore[reportPrivateUsage]
)
from whoosh_modern.data_sources.sql_introspection import (
    TableInfo,
    describe_table,
    list_schemas,
    list_tables,
)
from whoosh_modern.data_sources.sql_safety import SQLSafety, install_engine_safety
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

logger = logging.getLogger(__name__)

Document = Mapping[str, Any]

__all__ = ["SQLTableSource", "source_tables"]

DEFAULT_BATCH_SIZE = 1000


#: Schemas that hold the catalog of a server, not the data of an application.
_SYSTEM_SCHEMAS = frozenset(
    {"information_schema", "mysql", "performance_schema", "sys", "guest", "pg_catalog", "pg_toast"}
)

_TAGS = ("__datetime__", "__date__", "__decimal__", "__uuid__", "__bytes__")
_RAW_PREFIX = "__wng_k"


def _encode(value: Any) -> Any:
    """Turn a key value into JSON data for a checkpoint (tagged when not a primitive)."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, datetime):
        return {"__datetime__": value.isoformat()}
    if isinstance(value, date):
        return {"__date__": value.isoformat()}
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, UUID):
        return {"__uuid__": str(value)}
    if isinstance(value, bytes):
        return {"__bytes__": value.hex()}
    return str(value)


def _decode(value: Any) -> Any:
    """Rebuild a value written by :func:`_encode`."""
    if not isinstance(value, dict) or len(value) != 1:
        return value
    ((tag, text),) = value.items()
    try:
        if tag == "__datetime__":
            return datetime.fromisoformat(text)
        if tag == "__date__":
            return date.fromisoformat(text)
        if tag == "__decimal__":
            return Decimal(text)
        if tag == "__uuid__":
            return UUID(text)
        if tag == "__bytes__":
            return bytes.fromhex(text)
    except (ValueError, TypeError) as exc:
        raise DataSourceError(
            f"Corrupt checkpoint value {str(text)[:40]!r}", source="sql_table"
        ) from exc
    return value


class SQLTableSource:
    """Scan a table with keyset pagination, resumable through checkpoints.

    Example::

        source = SQLTableSource(
            "postgresql://app:${env:DB_PASSWORD}@db/shop",
            table="articles",
            incremental_field="updated_at",
        )
        for doc in source.scan_from(store=FileCheckpointStore(".cp")):
            ...

    Args:
        connection: A SQLAlchemy ``Engine``, a URL, a :class:`SecretRef`, or
            a string holding ``env:``/``keyring:`` references (see
            :func:`~whoosh_modern.data_sources.secrets.resolve_secrets`).
            References are resolved at the first connection.
        table: Table name (letters, digits, underscores).
        schema: Optional schema name.
        columns: Subset of columns to read; must include the key columns.
            ``None`` reads every column.
        id_field: Unique column identifying a row. Defaults to the primary
            key, else a declared unique key without null.
        key_columns: Columns that together identify a row, for a table that
            declares no key. They are checked before the first page (no empty
            value, no duplicate), since a page ends on the values of its last
            row. ``id_field`` wins when both are given.
        incremental_field: Column ordering changes (for example
            ``updated_at``); enables :meth:`iter_changes`. Rows where it is
            ``NULL`` are never returned by an incremental read.
        batch_size: Rows per page and per batch of :meth:`stream_batches`.
        safety: Read-only and timeout settings; the default is read-only
            with no statement limit. Installed on the engine (also on one
            passed in), so connections opened afterwards are limited.
        overrides: Field name -> Whoosh field type for :meth:`discover_schema`.
        exclude: Field names dropped from the discovered schema.

    Raises:
        DataSourceError: If a name is not a valid identifier.
        ConnectorConfigError: If ``batch_size`` is lower than 1 or the
            connection is missing.
    """

    def __init__(
        self,
        connection: Any,
        table: str,
        *,
        schema: str | None = None,
        columns: Iterable[str] | None = None,
        id_field: str | None = None,
        key_columns: Iterable[str] | None = None,
        incremental_field: str | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        safety: SQLSafety | None = None,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> None:
        _validate_identifier(table, kind="table")
        if schema is not None:
            _validate_identifier(schema, kind="schema")
        selected = None if columns is None else tuple(columns)
        given = tuple(dict.fromkeys(key_columns or ()))
        for kind, names in (
            ("column", selected or ()),
            ("key column", given),
            ("id_field", () if id_field is None else (id_field,)),
            ("incremental_field", () if incremental_field is None else (incremental_field,)),
        ):
            for name in names:
                _validate_identifier(name, kind=kind)
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
            raise ConnectorConfigError(
                "batch_size must be an integer >= 1", source="sql_table", field="batch_size"
            )
        if connection is None:
            raise ConnectorConfigError(
                "SQLTableSource requires a connection", source="sql_table", field="connection"
            )
        self._connection = connection
        self.table = table
        self.schema = schema
        self.columns = selected
        self.id_field = id_field
        self.incremental_field = incremental_field
        self.batch_size = batch_size
        self.safety = safety or SQLSafety()
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self.checkpoint: Checkpoint | None = None
        self._engine: Any = None
        self._owns_engine = False
        self._table: Any = None
        self._info: TableInfo | None = None
        self._given_keys = given
        self._keys: tuple[str, ...] | None = None
        self._schema_cache: Schema | None = None

    # ------------------------------------------------------------------ identity

    @property
    def name(self) -> str:
        """Return the source name, ``sql_table:<schema.>table`` (never a URL)."""
        return f"sql_table:{self._qualified}"

    @property
    def _qualified(self) -> str:
        return f"{self.schema}.{self.table}" if self.schema else self.table

    def __repr__(self) -> str:
        """Return a representation without credentials."""
        return f"SQLTableSource({self._qualified!r}, connection={self._connection_label()!r})"

    def _connection_label(self) -> str:
        """Describe the connection without any secret."""
        conn = self._connection
        if isinstance(conn, SecretRef):
            return conn.ref
        if isinstance(conn, str):
            return str(redact(conn))
        url = getattr(conn, "url", None)
        if url is not None:
            try:
                return str(url.render_as_string(hide_password=True))
            except Exception:
                return f"<{type(conn).__name__}>"
        return f"<{type(conn).__name__}>"

    def capabilities(self) -> frozenset[Capability]:
        """Return the capabilities of this source.

        ``INCREMENTAL`` needs an ``incremental_field``; ``GET_BY_ID`` needs
        an ``id_field``.

        Returns:
            The derived capabilities, adjusted to the configuration.
        """
        caps = set(derive_capabilities(self))
        if not self.incremental_field:
            caps.discard(Capability.INCREMENTAL)
        if not self.id_field:
            caps.discard(Capability.GET_BY_ID)
        return frozenset(caps)

    # ------------------------------------------------------------------ connection

    def _get_engine(self) -> Any:
        """Return the engine, creating it (and resolving secrets) on first use."""
        if self._engine is not None:
            return self._engine
        conn = self._connection
        try:
            import sqlalchemy
        except ImportError as exc:
            raise ConnectorUnavailable(
                "SQLTableSource needs sqlalchemy: pip install 'whoosh-ng[sql]'",
                source="sql_table",
                extra="sql",
            ) from exc
        if isinstance(conn, str | SecretRef):
            url = resolve_secrets(conn)
            try:
                engine = sqlalchemy.create_engine(url)
            except Exception as exc:
                raise ConnectionFailed(
                    f"Cannot create the engine for {self._connection_label()}: "
                    f"{self._scrub(exc, url)}",
                    source="sql_table",
                ) from None
            self._owns_engine = True
        else:
            engine = conn
        install_engine_safety(engine, self.safety)
        self._engine = engine
        return engine

    @staticmethod
    def _scrub(exc: BaseException, url: str) -> str:
        """Return an error message with the URL password and credentials removed."""
        text = str(exc)
        try:
            from sqlalchemy.engine import make_url

            password = make_url(url).password
        except Exception:
            password = None
        if password:
            text = text.replace(password, MASK)
        return str(redact(text))

    def close(self) -> None:
        """Release the connection pool of an engine this source created."""
        if self._engine is not None and self._owns_engine:
            self._engine.dispose()
        if self._owns_engine:
            self._engine = None
            self._table = None
            self._info = None
            self._keys = None

    def health_check(self) -> bool:
        """Return ``True`` if the database answers a trivial query.

        Returns:
            ``True`` if ``SELECT 1`` succeeds, ``False`` on any failure.
        """
        try:
            from sqlalchemy import text

            with self._get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ structure

    def table_info(self) -> TableInfo:
        """Return the introspected description of the table.

        Returns:
            The :class:`TableInfo`, cached after the first call.

        Raises:
            ConnectorConfigError: If the table does not exist.
            ConnectionFailed: If the database cannot be reached.
        """
        if self._info is None:
            try:
                with self._get_engine().connect() as conn:
                    self._info = describe_table(conn, self.table, self.schema)
            except DataSourceError:
                raise
            except Exception as exc:
                raise ConnectionFailed(
                    f"Cannot inspect {self._qualified!r} on {self._connection_label()}: "
                    f"{type(exc).__name__}",
                    source="sql_table",
                ) from None
        return self._info

    def _check_columns(self, info: TableInfo) -> None:
        """Check that the configured column names exist and include the keys."""
        known = set(info.column_names)
        wanted = [*(self.columns or ()), *self._given_keys]
        for kind, name in (
            ("id_field", self.id_field),
            ("incremental_field", self.incremental_field),
        ):
            if name:
                wanted.append(name)
                if name not in known:
                    raise ConnectorConfigError(
                        f"{kind} {name!r} is not a column of {self._qualified!r}",
                        source="sql_table",
                        field=kind,
                    )
        missing = [n for n in wanted if n not in known]
        if missing:
            raise ConnectorConfigError(
                f"Unknown column(s) in {self._qualified!r}: {', '.join(sorted(set(missing)))}",
                source="sql_table",
                field="columns",
            )

    def key_columns(self) -> tuple[str, ...]:
        """Return the columns that order and identify rows.

        Returns:
            ``id_field`` if set, else the ``key_columns`` of the constructor,
            else the primary key, else the first declared unique key whose
            columns are never null.

        Raises:
            NoUsableKeyError: If ``id_field`` or ``key_columns`` is not
                unique, or the table declares no usable key.
            ConnectorConfigError: If a configured column does not exist or
                ``columns`` leaves out a key column.
        """
        if self._keys is not None:
            return self._keys
        info = self.table_info()
        self._check_columns(info)
        single = info.single_column_keys()
        if self.id_field:
            if self.id_field not in single:
                raise NoUsableKeyError(
                    f"id_field {self.id_field!r} is neither the primary key nor a non-null "
                    f"unique column of {self._qualified!r}: keyset pagination needs a unique key",
                    source="sql_table",
                    field="id_field",
                )
            keys: tuple[str, ...] = (self.id_field,)
        elif self._given_keys:
            keys = self._given_keys
            if not any(set(declared) == set(keys) for declared in info.row_keys()):
                self._check_unique(keys)
        elif info.primary_key:
            keys = info.primary_key
        elif info.row_keys():
            keys = info.row_keys()[0]
        else:
            raise NoUsableKeyError(
                f"Table {self._qualified!r} has no primary key and no non-null unique column: "
                "give an id_field or key_columns that identify a row, or add a key to the table",
                source="sql_table",
                field="id_field",
            )
        if self.columns is not None:
            left_out = [k for k in (*keys, self.incremental_field) if k and k not in self.columns]
            if left_out:
                raise ConnectorConfigError(
                    f"columns must include the key column(s): {', '.join(left_out)}",
                    source="sql_table",
                    field="columns",
                )
        self._keys = keys
        return keys

    def _check_unique(self, keys: tuple[str, ...]) -> None:
        """Check in the whole table that ``keys`` are never empty nor repeated.

        Raises:
            NoUsableKeyError: If they are.
            ConnectionFailed: If the query fails.
        """
        from sqlalchemy import exc as sa_exc
        from sqlalchemy import func, literal, or_, select

        table = self._reflect()
        columns = [table.c[name] for name in keys]
        empty = select(literal(1)).where(or_(*(c.is_(None) for c in columns))).limit(1)
        repeated = select(literal(1)).select_from(table).group_by(*columns)
        repeated = repeated.having(func.count() > 1).limit(1)
        try:
            with self._get_engine().connect() as conn:
                problem = (
                    "empty"
                    if conn.execute(empty).first()
                    else "repeated"
                    if conn.execute(repeated).first()
                    else ""
                )
        except sa_exc.SQLAlchemyError as exc:
            raise ConnectionFailed(
                f"Cannot check the key of {self._qualified!r}: {type(exc).__name__}",
                source="sql_table",
            ) from None
        if problem:
            raise NoUsableKeyError(
                f"{', '.join(keys)} cannot identify the rows of {self._qualified!r}: "
                f"some values are {problem}",
                source="sql_table",
                field="key_columns",
            )

    def sample(self, limit: int = 1000) -> Iterator[Document]:
        """Yield up to ``limit`` rows in one query, without needing a key.

        Args:
            limit: Most rows to read.

        Yields:
            One dict per row, in the order the database gives.

        Raises:
            ConnectionFailed: If the query fails.
        """
        from sqlalchemy import exc as sa_exc

        self._check_columns(self.table_info())
        self._reflect()
        try:
            with self._get_engine().connect() as conn:
                rows = [dict(r) for r in conn.execute(self._select().limit(limit)).mappings()]
        except sa_exc.SQLAlchemyError as exc:
            raise ConnectionFailed(
                f"Query on {self._qualified!r} failed: {type(exc).__name__}", source="sql_table"
            ) from None
        yield from rows

    def _sa_table(self) -> Any:
        """Return the reflected table, once its key is known to be usable."""
        self.key_columns()
        return self._reflect()

    def _reflect(self) -> Any:
        """Return the reflected SQLAlchemy ``Table`` (cached)."""
        if self._table is None:
            from sqlalchemy import MetaData, Table

            self._table = Table(
                self.table,
                MetaData(),
                schema=self.schema,
                autoload_with=self._get_engine(),
            )
        return self._table

    def validate(self) -> ValidationReport:
        """Check the connection, the table, its columns and its key.

        Returns:
            The :class:`ValidationReport`; it never raises.
        """
        report = ValidationReport(self.name)
        try:
            self.key_columns()
        except ConnectorUnavailable as exc:
            report.add("dependency", False, str(exc), field="connection")
        except NoUsableKeyError as exc:
            report.add("key", False, str(exc), field=exc.field)
        except ConnectionFailed as exc:
            report.add("connection", False, str(exc), field="connection")
        except DataSourceError as exc:
            report.add("table", False, str(exc), field=exc.field or "table")
        else:
            report.add("table", True, "ok", field="table")
        return report

    def discover_schema(self) -> Schema:
        """Build the Whoosh schema from the table's column types.

        Returns:
            A :class:`~whoosh.fields.Schema` for the selected columns, with
            ``overrides`` and ``exclude`` applied.

        Raises:
            ConnectorConfigError: If the table or a column does not exist.
        """
        if self._schema_cache is None:
            info = self.table_info()
            self._check_columns(info)
            wanted = self.columns if self.columns is not None else info.column_names
            types = {c.name: c.type for c in info.columns}
            self._schema_cache = SchemaDiscovery.from_result_set(
                [(n, types[n]) for n in wanted],
                overrides=self.overrides,
                exclude=self.exclude,
            )
        return self._schema_cache

    def reset_schema(self) -> None:
        """Forget the cached structure so the next call reads the catalog again."""
        self._schema_cache = None
        self._info = None
        self._table = None
        self._keys = None

    # ------------------------------------------------------------------ pagination

    def _select(self) -> Any:
        """Return ``select`` of the configured columns."""
        from sqlalchemy import select

        table = self._reflect()
        names = self.columns if self.columns is not None else [c.name for c in table.columns]
        return select(*[table.c[n] for n in names])

    @staticmethod
    def _cmp(column: Any, value: Any) -> Any:
        """Return ``column`` for comparing with ``value``.

        Plain values (text, numbers) are compared as the database stores
        them: the column type is bypassed, so that a date stored as text in a
        format other than SQLAlchemy's own still matches. Rich Python values
        (datetime, Decimal, UUID) keep the column type to be bound correctly.
        """
        from sqlalchemy import type_coerce
        from sqlalchemy.types import NullType

        if isinstance(value, str | int | float | bool):
            return type_coerce(column, NullType())
        return column

    @classmethod
    def _after(cls, columns: Sequence[Any], values: Sequence[Any]) -> Any:
        """Return the condition "tuple of columns is greater than values"."""
        from sqlalchemy import and_, or_

        return or_(
            *(
                and_(
                    *(cls._cmp(columns[j], values[j]) == values[j] for j in range(i)),
                    cls._cmp(columns[i], values[i]) > values[i],
                )
                for i in range(len(columns))
            )
        )

    def _pages(
        self,
        order: Sequence[Any],
        after: Sequence[Any] | None,
        size: int,
        *,
        not_null: Any = None,
        floor: Any = None,
    ) -> Iterator[list[tuple[dict[str, Any], list[Any]]]]:
        """Yield pages of ``(document, raw_key_values)`` strictly after ``after``.

        ``raw_key_values`` are the order columns exactly as the driver returns
        them, so the next page compares with what is stored. ``not_null`` is a
        column that must not be ``NULL``; ``floor`` keeps only rows whose
        first order column is strictly greater than it.
        """
        from sqlalchemy import exc as sa_exc
        from sqlalchemy import type_coerce
        from sqlalchemy.types import NullType

        position = after
        raw_cols = [
            type_coerce(c, NullType()).label(f"{_RAW_PREFIX}{i}") for i, c in enumerate(order)
        ]
        engine = self._get_engine()
        while True:
            stmt = self._select().add_columns(*raw_cols).order_by(*order).limit(size)
            if not_null is not None:
                stmt = stmt.where(not_null.is_not(None))
            if floor is not None:
                stmt = stmt.where(self._cmp(order[0], floor) > floor)
            if position is not None:
                stmt = stmt.where(self._after(order, position))
            # One connection per page: it goes back to the pool before the
            # caller processes the page, however slow that is.
            try:
                with engine.connect() as conn:
                    rows = [dict(r) for r in conn.execute(stmt).mappings()]
            except sa_exc.SQLAlchemyError as exc:
                raise ConnectionFailed(
                    f"Query on {self._qualified!r} failed: {type(exc).__name__}",
                    source="sql_table",
                ) from None
            if not rows:
                return
            page: list[tuple[dict[str, Any], list[Any]]] = []
            for row in rows:
                raw = [row.pop(f"{_RAW_PREFIX}{i}") for i in range(len(order))]
                page.append((row, raw))
            yield page
            if len(rows) < size:
                return
            position = page[-1][1]

    def _decode_all(self, values: Any, names: Sequence[str]) -> list[Any]:
        """Decode checkpoint ``values`` (scalar or list) for the columns ``names``."""
        listed = list(values) if isinstance(values, list | tuple) else [values]
        if len(listed) != len(names):
            raise DataSourceError(
                f"Checkpoint has {len(listed)} key value(s), "
                f"{self._qualified!r} needs {len(names)}",
                source="sql_table",
            )
        return [_decode(v) for v in listed]

    @staticmethod
    def _tie(values: Sequence[Any]) -> Any:
        """Encode key values as one scalar (single key) or a list."""
        encoded = [_encode(v) for v in values]
        return encoded[0] if len(encoded) == 1 else encoded

    # ------------------------------------------------------------------ scans

    def iter_documents(self) -> Iterator[Document]:
        """Yield every row, ordered by the key, one page at a time.

        Yields:
            One dict per row.

        Raises:
            NoUsableKeyError: If the table has no usable unique key.
            ConnectionFailed: If a query fails.
        """
        yield from self.scan_from()

    def stream_batches(self, batch_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
        """Yield rows in lists of ``batch_size`` (default: ``self.batch_size``).

        Args:
            batch_size: Rows per batch.

        Yields:
            Lists of row dicts, in key order.

        Raises:
            ConnectorConfigError: If ``batch_size`` is lower than 1.
        """
        size = self.batch_size if batch_size is None else batch_size
        if size < 1:
            raise ConnectorConfigError(
                "batch_size must be >= 1", source="sql_table", field="batch_size"
            )
        table = self._sa_table()
        order = [table.c[n] for n in self.key_columns()]
        for page in self._pages(order, None, size):
            yield [doc for doc, _ in page]

    def scan_from(
        self,
        checkpoint: Checkpoint | None = None,
        *,
        store: CheckpointStore | None = None,
        key: str | None = None,
        save_every: int = 1000,
    ) -> Iterator[Document]:
        """Yield rows after a checkpoint, saving progress as it goes.

        :attr:`checkpoint` holds the key of the last row the caller has
        finished with; it moves when the next row is requested, so a crash
        while handling a row delivers it again (at-least-once). With a
        ``store`` it is saved every ``save_every`` rows and when the
        generator ends or is closed.

        Args:
            checkpoint: Position to resume at; defaults to the one loaded
                from ``store`` under ``key``, else the start of the table.
            store: Where to save progress.
            key: Store key; defaults to the source name.
            save_every: Rows between two saves.

        Yields:
            Rows after the checkpoint, ordered by key.

        Raises:
            DataSourceError: If the checkpoint belongs to another table or key.
            NoUsableKeyError: If the table has no usable unique key.
        """
        names = self.key_columns()
        table = self._sa_table()
        order = [table.c[n] for n in names]
        key = key or self.name
        if checkpoint is None and store is not None:
            checkpoint = store.load(key)
        after: list[Any] | None = None
        if checkpoint is not None:
            self._check_resume(checkpoint, names)
            if checkpoint.tie_break is not None:
                after = self._decode_all(checkpoint.tie_break, names)
        current = checkpoint or Checkpoint()
        self.checkpoint = current
        extra = {"table": self._qualified, "keys": list(names)}
        pending = 0
        try:
            for page in self._pages(order, after, self.batch_size):
                for doc, raw in page:
                    yield doc
                    self.checkpoint = Checkpoint(tie_break=self._tie(raw), extra=extra)
                    pending += 1
                    if store is not None and pending >= save_every:
                        store.save(key, self.checkpoint)
                        pending = 0
        finally:
            if store is not None and pending and self.checkpoint is not None:
                store.save(key, self.checkpoint)

    def _check_resume(self, checkpoint: Checkpoint, names: Sequence[str]) -> None:
        """Refuse a checkpoint written for another table or key."""
        extra = checkpoint.extra or {}
        if extra.get("table", self._qualified) != self._qualified or list(
            extra.get("keys", names)
        ) != list(names):
            raise DataSourceError(
                f"Checkpoint was written for {extra.get('table')!r} (keys {extra.get('keys')}), "
                f"not for {self._qualified!r} (keys {list(names)})",
                source="sql_table",
            )

    def iter_changes(
        self,
        since: Any,
        *,
        store: CheckpointStore | None = None,
        key: str | None = None,
    ) -> Iterator[Document]:
        """Yield rows whose incremental value is after ``since``.

        Rows are read in ``(incremental_field, key)`` order, so rows that
        share the last value of a previous run are neither lost nor repeated.
        Rows with a ``NULL`` incremental value are not returned (use a full
        scan for them). Deletions are not detected.

        :attr:`checkpoint` holds, once the generator is exhausted, the
        ``(value, key)`` of the last row; pass it as ``since`` next time.

        Args:
            since: ``None`` for everything; a scalar for values strictly
                after it; a ``(value, key)`` tuple or a :class:`Checkpoint`
                for rows strictly after that position.
            store: Where to save the checkpoint at the end.
            key: Store key; defaults to ``<name>:changes``.

        Yields:
            Changed rows, oldest first. Nothing if no ``incremental_field``
            is set.

        Raises:
            DataSourceError: If the checkpoint belongs to another table.
        """
        if not self.incremental_field:
            logger.warning("SQLTableSource.iter_changes needs an incremental_field")
            return
        names = (self.incremental_field, *self.key_columns())
        table = self._sa_table()
        order = [table.c[n] for n in names]
        skey = key or f"{self.name}:changes"
        if since is None and store is not None:
            since = store.load(skey)
        after: list[Any] | None = None
        floor: Any = None
        if isinstance(since, Checkpoint):
            self._check_resume(since, names[1:])
            if since.cursor is not None:
                values = [_decode(since.cursor), *self._listed(since.tie_break)]
                after = self._decode_all(values, names)
        elif isinstance(since, tuple):
            after = self._decode_all([since[0], *self._listed(since[1])], names)
        elif since is not None:
            floor = since
        last: list[Any] | None = None
        for page in self._pages(order, after, self.batch_size, not_null=order[0], floor=floor):
            for doc, raw in page:
                last = raw
                yield doc
        if last is not None:
            self.checkpoint = Checkpoint(
                cursor=_encode(last[0]),
                tie_break=self._tie(last[1:]),
                extra={"table": self._qualified, "keys": list(names[1:])},
            )
            if store is not None:
                store.save(skey, self.checkpoint)

    @staticmethod
    def _listed(value: Any) -> list[Any]:
        return list(value) if isinstance(value, list | tuple) else [value]

    # ------------------------------------------------------------------ lookup

    def get(self, doc_id: Any) -> Document | None:
        """Return the row whose ``id_field`` equals ``doc_id``.

        Args:
            doc_id: Value of the id column.

        Returns:
            The row, or ``None`` if there is none.

        Raises:
            ConnectorConfigError: If the table has no single-column key.
        """
        names = self.key_columns()
        if len(names) != 1:
            raise ConnectorConfigError(
                f"get() needs a single-column key; {self._qualified!r} has {list(names)}",
                source="sql_table",
                field="id_field",
            )
        column = self._sa_table().c[names[0]]
        with self._get_engine().connect() as conn:
            row = conn.execute(self._select().where(column == doc_id).limit(1)).mappings().first()
        return None if row is None else dict(row)

    def document_count(self) -> int:
        """Return the number of rows of the table.

        Returns:
            ``SELECT count(*)`` of the table.
        """
        from sqlalchemy import func, select

        with self._get_engine().connect() as conn:
            return int(
                conn.execute(select(func.count()).select_from(self._sa_table())).scalar_one()
            )

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this source; the connection is redacted.

        Returns:
            A dict with the table, schema, columns, key fields and batch size.
        """
        return {
            "type": "sql_table",
            "table": self.table,
            "schema": self.schema,
            "columns": list(self.columns) if self.columns is not None else None,
            "id_field": self.id_field,
            "incremental_field": self.incremental_field,
            "batch_size": self.batch_size,
            "read_only": self.safety.read_only,
            "statement_timeout_ms": self.safety.statement_timeout_ms,
            "connection": self._connection_label(),
        }


def source_tables(
    connection: Any, *, safety: SQLSafety | None = None
) -> tuple[tuple[str | None, str], ...]:
    """List the tables a :class:`SQLTableSource` could read through ``connection``.

    Args:
        connection: As for :class:`SQLTableSource`: engine, URL or reference.
        safety: Read-only and timeout settings; read-only by default.

    Returns:
        ``(schema, table)`` pairs. The tables of the default schema come
        first, with ``None`` as schema. Catalog schemas, schemas the user may
        not read, and views are left out.

    Raises:
        ConnectorUnavailable: If ``sqlalchemy`` is not installed.
        SecretResolutionError: If a reference cannot be resolved.
        ConnectionFailed: If the database cannot be reached.
    """
    source = SQLTableSource(connection, "tables", safety=safety)
    label = source._connection_label()  # pyright: ignore[reportPrivateUsage]
    try:
        engine = source._get_engine()  # pyright: ignore[reportPrivateUsage]
        try:
            with engine.connect() as conn:
                found: list[tuple[str | None, str]] = [(None, t) for t in list_tables(conn)]
                default = conn.dialect.default_schema_name
                others = [
                    s
                    for s in list_schemas(conn)
                    if s != default and s.lower() not in _SYSTEM_SCHEMAS
                ]
        except DataSourceError:
            raise
        except Exception as exc:
            raise ConnectionFailed(
                f"Cannot list the tables of {label}: {type(exc).__name__}", source="sql_table"
            ) from None
        for schema in others:
            try:
                with engine.connect() as conn:  # a refusal may end the transaction
                    found += [(schema, t) for t in list_tables(conn, schema)]
            except Exception as exc:
                logger.debug("Skipping schema %r: %s", schema, type(exc).__name__)
        return tuple(found)
    finally:
        source.close()
