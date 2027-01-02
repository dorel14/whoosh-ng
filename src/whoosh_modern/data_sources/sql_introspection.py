"""Native discovery of tables and columns through ``sqlalchemy.inspect``.

Lists the schemas and tables of a database and describes one table: columns
with their source type and nullability, primary key, and unique keys. It
asks the database catalog (``PRAGMA table_info``, ``information_schema``...)
through SQLAlchemy, so SQLite, PostgreSQL and MySQL behave the same.

Every function takes a synchronous ``Engine`` or ``Connection``; the ``a*``
variants take an ``AsyncEngine`` or ``AsyncConnection`` and run the same code
through ``run_sync``. ``sqlalchemy`` is an optional dependency (the ``sql``
extra) imported only when a function runs; the Whoosh core never imports it.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from whoosh_modern.data_sources.errors import ConnectorConfigError, ConnectorUnavailable

__all__ = [
    "ColumnInfo",
    "TableInfo",
    "UniqueKey",
    "adescribe_table",
    "alist_schemas",
    "alist_tables",
    "describe_table",
    "list_schemas",
    "list_tables",
]

_T = TypeVar("_T")


@dataclass(frozen=True)
class ColumnInfo:
    """One column of a table.

    Attributes:
        name: Column name.
        type: Source type as the database reports it (``VARCHAR(50)``).
        nullable: Whether the column accepts ``NULL``.
        primary_key: Whether the column belongs to the primary key.
        default: Server default expression, or ``None``.
    """

    name: str
    type: str
    nullable: bool
    primary_key: bool = False
    default: str | None = None


@dataclass(frozen=True)
class UniqueKey:
    """A unique constraint or unique index.

    Attributes:
        name: Constraint or index name; may be ``None`` (SQLite autoindex).
        columns: Column names, in order.
    """

    name: str | None
    columns: tuple[str, ...]


@dataclass(frozen=True)
class TableInfo:
    """Description of a table.

    Attributes:
        name: Table name.
        schema: Schema the table was looked up in, or ``None`` for the default.
        columns: Columns in table order.
        primary_key: Primary-key column names, in key order (may be empty).
        unique_keys: Unique constraints and unique indexes.
    """

    name: str
    schema: str | None
    columns: tuple[ColumnInfo, ...]
    primary_key: tuple[str, ...]
    unique_keys: tuple[UniqueKey, ...]

    @property
    def column_names(self) -> tuple[str, ...]:
        """Names of the columns, in table order."""
        return tuple(c.name for c in self.columns)

    def single_column_keys(self) -> tuple[str, ...]:
        """Return the columns that alone identify a row.

        Returns:
            The primary-key column when it is a single column, then the
            columns of single-column unique keys that are not nullable.
        """
        nullable = {c.name for c in self.columns if c.nullable}
        found: list[str] = []
        if len(self.primary_key) == 1:
            found.append(self.primary_key[0])
        for key in self.unique_keys:
            col = key.columns[0] if len(key.columns) == 1 else None
            if col is not None and col not in nullable and col not in found:
                found.append(col)
        return tuple(found)

    def row_keys(self) -> tuple[tuple[str, ...], ...]:
        """Return every declared group of columns that identifies a row.

        Returns:
            The single columns of :meth:`single_column_keys`, then the primary
            key and the unique keys of several columns, none of them nullable.
        """
        nullable = {c.name for c in self.columns if c.nullable and not c.primary_key}
        found: list[tuple[str, ...]] = [(name,) for name in self.single_column_keys()]
        for columns in (self.primary_key, *(key.columns for key in self.unique_keys)):
            if len(columns) > 1 and columns not in found and not nullable.intersection(columns):
                found.append(tuple(columns))
        return tuple(found)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the table."""
        return {
            "name": self.name,
            "schema": self.schema,
            "columns": [
                {
                    "name": c.name,
                    "type": c.type,
                    "nullable": c.nullable,
                    "primary_key": c.primary_key,
                    "default": c.default,
                }
                for c in self.columns
            ],
            "primary_key": list(self.primary_key),
            "unique_keys": [{"name": k.name, "columns": list(k.columns)} for k in self.unique_keys],
        }


def _sqlalchemy() -> Any:
    """Import ``sqlalchemy`` or explain which extra provides it."""
    try:
        import sqlalchemy
    except ImportError as exc:
        raise ConnectorUnavailable(
            "SQL introspection needs sqlalchemy: pip install 'whoosh-ng[sql]'",
            source="sql_introspection",
            extra="sql",
        ) from exc
    return sqlalchemy


def _inspector(bind: Any) -> Any:
    """Return an ``Inspector`` for a sync engine or connection."""
    if hasattr(bind, "sync_engine") or hasattr(bind, "sync_connection"):
        raise ConnectorConfigError(
            "Got an async engine or connection: use the a* function (alist_tables...)",
            source="sql_introspection",
        )
    return _sqlalchemy().inspect(bind)


def list_schemas(bind: Any) -> tuple[str, ...]:
    """List the schemas of the database.

    Args:
        bind: A synchronous SQLAlchemy ``Engine`` or ``Connection``.

    Returns:
        Schema names, sorted. SQLite reports only ``main`` (and attached databases).

    Raises:
        ConnectorUnavailable: If ``sqlalchemy`` is not installed.
    """
    return tuple(sorted(_inspector(bind).get_schema_names()))


def list_tables(bind: Any, schema: str | None = None) -> tuple[str, ...]:
    """List the tables of a schema (views excluded).

    Args:
        bind: A synchronous SQLAlchemy ``Engine`` or ``Connection``.
        schema: Schema to list; ``None`` for the default one.

    Returns:
        Table names, sorted.

    Raises:
        ConnectorUnavailable: If ``sqlalchemy`` is not installed.
    """
    return tuple(sorted(_inspector(bind).get_table_names(schema=schema)))


def describe_table(bind: Any, table: str, schema: str | None = None) -> TableInfo:
    """Describe a table: columns, primary key and unique keys.

    Args:
        bind: A synchronous SQLAlchemy ``Engine`` or ``Connection``.
        table: Table name (taken as given; it is never interpolated in SQL).
        schema: Schema of the table; ``None`` for the default one.

    Returns:
        The :class:`TableInfo`.

    Raises:
        ConnectorConfigError: If the table does not exist.
        ConnectorUnavailable: If ``sqlalchemy`` is not installed.
    """
    inspector = _inspector(bind)
    if not inspector.has_table(table, schema=schema):
        where = f"{schema}.{table}" if schema else table
        raise ConnectorConfigError(f"Table {where!r} does not exist", source="sql", field="table")
    pk = inspector.get_pk_constraint(table, schema=schema) or {}
    pk_columns = tuple(pk.get("constrained_columns") or ())
    columns = tuple(
        ColumnInfo(
            name=str(c["name"]),
            type=str(c["type"]),
            nullable=bool(c.get("nullable", True)),
            primary_key=c["name"] in pk_columns,
            default=None if c.get("default") is None else str(c["default"]),
        )
        for c in inspector.get_columns(table, schema=schema)
    )
    unique: dict[tuple[str, ...], UniqueKey] = {}
    for item in inspector.get_unique_constraints(table, schema=schema):
        cols = tuple(item["column_names"])
        unique.setdefault(cols, UniqueKey(item.get("name"), cols))
    for index in inspector.get_indexes(table, schema=schema, include_auto_indexes=True):
        cols = tuple(c for c in index["column_names"] if c is not None)
        if index.get("unique") and cols and len(cols) == len(index["column_names"]):
            unique.setdefault(cols, UniqueKey(index.get("name"), cols))
    return TableInfo(
        name=table,
        schema=schema,
        columns=columns,
        primary_key=pk_columns,
        unique_keys=tuple(unique.values()),
    )


async def _arun(bind: Any, func: Callable[[Any], _T]) -> _T:
    """Run ``func(sync_connection)`` on an async engine or connection."""
    if hasattr(bind, "run_sync"):  # AsyncConnection
        return await bind.run_sync(func)
    async with bind.connect() as conn:  # AsyncEngine
        return await conn.run_sync(func)


async def alist_schemas(bind: Any) -> tuple[str, ...]:
    """Async variant of :func:`list_schemas` for an ``AsyncEngine``/``AsyncConnection``."""
    return await _arun(bind, list_schemas)


async def alist_tables(bind: Any, schema: str | None = None) -> tuple[str, ...]:
    """Async variant of :func:`list_tables` for an ``AsyncEngine``/``AsyncConnection``."""
    return await _arun(bind, lambda conn: list_tables(conn, schema))


async def adescribe_table(bind: Any, table: str, schema: str | None = None) -> TableInfo:
    """Async variant of :func:`describe_table` for an ``AsyncEngine``/``AsyncConnection``."""
    return await _arun(bind, lambda conn: describe_table(conn, table, schema))
