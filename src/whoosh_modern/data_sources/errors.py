"""Standardized connector errors with stable, machine-readable codes.

Every error subclasses :class:`~whoosh_modern.exceptions.DataSourceError`, so
existing ``except DataSourceError`` clauses keep working. Errors raised for a
bad configuration or a missing extra also subclass :class:`ValueError`, the
type :meth:`DataSourceConfig.create` has always raised, so older ``except
ValueError`` code is unaffected.

The ``code`` attribute is stable across releases: user interfaces and APIs
can switch on it instead of parsing messages.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from whoosh_modern.exceptions import DataSourceError

__all__ = [
    "ConnectionFailed",
    "ConnectorConfigError",
    "ConnectorError",
    "ConnectorNotFound",
    "ConnectorUnavailable",
    "DataSourceSecurityError",
    "NoUsableKeyError",
    "SecretResolutionError",
    "SourceValidationError",
    "UnsafeQueryError",
]


class ConnectorError(DataSourceError):
    """Base class of connector errors.

    Attributes:
        code: Stable identifier of the error kind (class attribute).
    """

    code: str = "connector_error"


class ConnectorNotFound(ConnectorError, ValueError):  # noqa: N818
    """No connector is registered under the requested type.

    Attributes:
        connector_id: The type that was requested.
        available: Registered connector ids, sorted.
    """

    code = "connector_not_found"

    def __init__(
        self,
        message: str,
        connector_id: str | None = None,
        available: tuple[str, ...] = (),
    ) -> None:
        """Initialize with the requested id and the ids that exist.

        Args:
            message: Human-readable error message.
            connector_id: The type that was requested.
            available: Registered connector ids.
        """
        super().__init__(message, source=connector_id)
        self.connector_id = connector_id
        self.available = available


class ConnectorConfigError(ConnectorError, ValueError):
    """The configuration of a connector is invalid (missing or bad parameter)."""

    code = "connector_config_invalid"


class ConnectorUnavailable(ConnectorError, ValueError):  # noqa: N818
    """The connector exists but cannot run: an optional dependency is missing.

    Attributes:
        extra: Name of the pip extra to install, when known.
    """

    code = "connector_unavailable"

    def __init__(
        self,
        message: str,
        source: str | None = None,
        extra: str | None = None,
    ) -> None:
        """Initialize with the extra that provides the missing dependency.

        Args:
            message: Human-readable error message.
            source: Connector id.
            extra: Name of the pip extra to install.
        """
        super().__init__(message, source=source)
        self.extra = extra


class ConnectionFailed(ConnectorError):  # noqa: N818
    """The connector could not reach its backend (file, database, API)."""

    code = "connection_failed"


class SourceValidationError(ConnectorError):
    """A source failed validation (see :class:`~...contract.ValidationReport`).

    Attributes:
        report: The failing report, when available.
    """

    code = "source_validation_failed"

    def __init__(
        self,
        message: str,
        source: str | None = None,
        report: object | None = None,
    ) -> None:
        """Initialize with the failing report.

        Args:
            message: Human-readable error message.
            source: Name of the source.
            report: The :class:`ValidationReport` that failed.
        """
        super().__init__(message, source=source)
        self.report = report


class DataSourceSecurityError(ConnectorError):
    """An operation was refused for security reasons (policy, read-only mode)."""

    code = "security_violation"


class UnsafeQueryError(DataSourceSecurityError):
    """A SQL query is not a single read-only SELECT (see ``sql_safety``)."""

    code = "unsafe_sql"


class NoUsableKeyError(ConnectorConfigError):
    """A table has no unique, sortable key, so it cannot be paginated safely.

    Table mode scans with keyset pagination, which needs a unique key to
    order rows and to resume after an interruption.
    """

    code = "no_usable_key"


class SecretResolutionError(ConnectorConfigError):
    """A secret reference (``env:``, ``keyring:``) could not be resolved.

    The message names the reference, never a secret value.
    """

    code = "secret_unresolved"
