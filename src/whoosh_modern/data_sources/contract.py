"""Optional methods of the data source contract: ``validate``, ``get``, ``close``.

The base :class:`~whoosh_modern.data_sources.DataSource` protocol and its
capability protocols stay as they are. This module formalizes three more
optional methods as protocols, plus the structured :class:`ValidationReport`
returned by ``validate()``:

* :class:`ValidatableDataSource` - ``validate()`` checks configuration,
  connectivity and schema without reading every record.
* :class:`LookupDataSource` - ``get(doc_id)`` returns one document by id.
* :class:`ClosableDataSource` - ``close()`` releases connections and handles.

:func:`close_source` and :func:`aclose_source` close any source, whether or
not it defines the method.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import inspect
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from whoosh_modern.data_sources.errors import SourceValidationError
from whoosh_modern.exceptions import DataSourceError

__all__ = [
    "CheckResult",
    "ClosableDataSource",
    "LookupDataSource",
    "ValidatableDataSource",
    "ValidationReport",
    "aclose_source",
    "check_fields",
    "check_file",
    "close_source",
    "find_by_id",
]

Level = Literal["ok", "warning", "error"]


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one validation check.

    Attributes:
        name: Short stable name of the check (``"path_exists"``).
        level: ``"ok"``, ``"warning"`` or ``"error"``.
        message: Human-readable detail.
        field: Config parameter or column the check is about, if any.
    """

    name: str
    level: Level = "ok"
    message: str = ""
    field: str | None = None


@dataclass
class ValidationReport:
    """Structured result of ``validate()``.

    Attributes:
        source: Name of the validated source.
        checks: Every check that ran, in order.
    """

    source: str
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Whether no check reported an error (warnings are allowed)."""
        return not self.errors

    @property
    def errors(self) -> list[CheckResult]:
        """Checks with level ``"error"``."""
        return [c for c in self.checks if c.level == "error"]

    @property
    def warnings(self) -> list[CheckResult]:
        """Checks with level ``"warning"``."""
        return [c for c in self.checks if c.level == "warning"]

    def add(
        self,
        name: str,
        ok: bool,
        message: str = "",
        *,
        field: str | None = None,
        level: Level = "error",
    ) -> bool:
        """Record a check.

        Args:
            name: Short stable check name.
            ok: Whether the check passed.
            message: Detail, shown mostly on failure.
            field: Config parameter or column concerned.
            level: Level used when the check fails (``"error"`` or
                ``"warning"``).

        Returns:
            ``ok``, so callers can stop at the first failed prerequisite.
        """
        self.checks.append(CheckResult(name, "ok" if ok else level, message, field))
        return ok

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the report.

        Returns:
            A dict with ``source``, ``ok`` and the list of ``checks``.
        """
        return {
            "source": self.source,
            "ok": self.ok,
            "checks": [
                {"name": c.name, "level": c.level, "message": c.message, "field": c.field}
                for c in self.checks
            ],
        }

    def raise_if_invalid(self) -> None:
        """Raise :class:`SourceValidationError` when any check failed.

        Raises:
            SourceValidationError: If :attr:`ok` is false; ``report`` holds
                this report.
        """
        if not self.ok:
            detail = "; ".join(f"{c.name}: {c.message}" for c in self.errors)
            raise SourceValidationError(
                f"Source {self.source!r} is invalid: {detail}", source=self.source, report=self
            )


@runtime_checkable
class ValidatableDataSource(Protocol):
    """Source that can check itself without reading every record."""

    def validate(self) -> ValidationReport:
        """Check configuration, connectivity and schema.

        Must not read the whole source and must not raise for an invalid
        configuration: failures go into the report.

        Returns:
            The report; ``report.ok`` is false when a check failed.
        """
        ...


@runtime_checkable
class LookupDataSource(Protocol):
    """Source that can fetch one document by its identifier."""

    def get(self, doc_id: Any) -> Mapping[str, Any] | None:
        """Return the document with the given id.

        Args:
            doc_id: Value of the source's ``id_field``.

        Returns:
            The document, or ``None`` if there is none.
        """
        ...


@runtime_checkable
class ClosableDataSource(Protocol):
    """Source holding resources (connections, handles) to release."""

    def close(self) -> None:
        """Release resources. Must be safe to call more than once."""
        ...


def find_by_id(
    documents: Iterable[Mapping[str, Any]],
    id_field: str | None,
    doc_id: Any,
    *,
    source: str | None = None,
) -> Mapping[str, Any] | None:
    """Scan documents for one whose ``id_field`` equals ``doc_id``.

    The comparison also accepts the string form of both sides, since ids
    often travel as strings (URLs, JSON) while sources store integers.

    Args:
        documents: Documents to scan.
        id_field: Name of the identifier field.
        doc_id: The id to find.
        source: Source name, for the error message.

    Returns:
        The first matching document, or ``None``.

    Raises:
        DataSourceError: If ``id_field`` is not set.
    """
    if not id_field:
        raise DataSourceError("get() requires id_field to be set", source=source)
    wanted = str(doc_id)
    for doc in documents:
        value = doc.get(id_field)
        if value is not None and (value == doc_id or str(value) == wanted):
            return doc
    return None


def check_file(report: ValidationReport, path: str | None, param: str = "path") -> bool:
    """Add the usual file checks (set, exists, readable) to a report.

    Args:
        report: Report to fill.
        path: The configured path.
        param: Name of the config parameter, used as the check ``field``.

    Returns:
        ``True`` if the file can be read, so callers can stop otherwise.
    """
    if not report.add("path_set", bool(path), f"'{param}' is required", field=param):
        return False
    assert path is not None
    if not report.add("path_exists", os.path.isfile(path), f"File not found: {path}", field=param):
        return False
    return report.add(
        "path_readable", os.access(path, os.R_OK), f"File not readable: {path}", field=param
    )


def check_fields(
    report: ValidationReport,
    columns: Iterable[str],
    *,
    id_field: str | None = None,
    incremental: str | None = None,
) -> None:
    """Check that ``id_field`` and ``incremental_field`` exist among columns.

    Args:
        report: Report to fill.
        columns: Column or field names found in the source.
        id_field: Configured identifier field, if any.
        incremental: Configured incremental field, if any.
    """
    known = set(columns)
    for param, name in (("id_field", id_field), ("incremental_field", incremental)):
        if name is not None:
            report.add(
                f"{param}_present",
                name in known,
                f"{param} {name!r} is not a column of the source",
                field=param,
            )


def close_source(source: Any) -> None:
    """Close a source if it has a ``close()`` method (no-op otherwise).

    Args:
        source: Any data source.
    """
    close = getattr(source, "close", None)
    if callable(close):
        close()


async def aclose_source(source: Any) -> None:
    """Close a source, awaiting ``aclose()`` when it is asynchronous.

    Uses ``aclose()`` if present, else ``close()``; no-op if neither exists.

    Args:
        source: Any data source.
    """
    for name in ("aclose", "close"):
        method = getattr(source, name, None)
        if callable(method):
            result = method()
            if inspect.isawaitable(result):
                await result
            return
