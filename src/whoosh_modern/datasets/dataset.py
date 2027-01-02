"""The :class:`Dataset` model: a named source, a mapping and index parameters.

A dataset never holds a secret: connection options may only contain
``env:``/``keyring:`` references (see ``whoosh_modern.data_sources.secrets``)
and anything that looks like an inline password is refused at construction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from whoosh.fields import Schema
from whoosh_modern.data_sources.registry import ConnectorRegistry, get_registry
from whoosh_modern.data_sources.secrets import holds_secret, is_secret_ref, is_sensitive_key
from whoosh_modern.datasets.mapping import MappingSpec

__all__ = ["Dataset", "DatasetError", "DatasetIssue", "SourceRef", "validate_name"]

_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class DatasetError(ValueError):
    """A dataset is malformed or cannot be stored."""


def validate_name(name: str) -> str:
    """Return ``name`` if it is a safe slug (``[a-z0-9][a-z0-9_-]{0,63}``).

    Raises:
        DatasetError: If it is not.
    """
    if not isinstance(name, str) or not _SLUG.fullmatch(name):
        raise DatasetError(f"invalid dataset name {name!r}: use lowercase letters, digits, - and _")
    return name


#: Keys of an authentication (``auth``) whose value may be in clear.
_AUTH_PLAIN = frozenset({"type", "username", "header"})


def _check_no_secret(value: Any, path: str) -> None:
    """Reject inline secrets anywhere in ``value``."""
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}"
            if key == "auth" and isinstance(item, dict):
                wrong = [
                    k for k, v in item.items() if k not in _AUTH_PLAIN and not is_secret_ref(v)
                ]
                if wrong:
                    raise DatasetError(
                        f"{where}.{wrong[0]}: secrets must be env:/keyring: references, "
                        "not inline values"
                    )
                continue
            if is_sensitive_key(key) and item not in (None, "") and not is_secret_ref(item):
                raise DatasetError(
                    f"{where}: secrets must be env:/keyring: references, not inline values"
                )
            _check_no_secret(item, where)
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            _check_no_secret(item, f"{path}[{i}]")
    elif isinstance(value, str) and holds_secret(value):
        raise DatasetError(f"{path}: value looks like an inline credential; use a secret reference")


@dataclass(frozen=True)
class SourceRef:
    """Which connector feeds the dataset, without any secret value.

    Attributes:
        connector: Connector id in the ``ConnectorRegistry``.
        options: Connector options; secrets only as ``env:``/``keyring:``.
    """

    connector: str
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Refuse inline secrets.

        Raises:
            DatasetError: If an option holds a secret value.
        """
        if not self.connector:
            raise DatasetError("connector must not be empty")
        _check_no_secret(self.options, "source_ref.options")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view."""
        return {"connector": self.connector, "options": dict(self.options)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceRef:
        """Rebuild from :meth:`to_dict` output."""
        return cls(connector=data["connector"], options=dict(data.get("options") or {}))


@dataclass(frozen=True)
class DatasetIssue:
    """One problem found by :meth:`Dataset.validate`.

    Attributes:
        code: Stable identifier (``no_id_mapping``, ``duplicate_target``...).
        message: Human-readable explanation.
    """

    code: str
    message: str


@dataclass(frozen=True)
class Dataset:
    """A named, persistable indexing definition.

    Attributes:
        name: Safe slug, also the store key.
        source_ref: The connector and its (secret-free) options.
        id_field: Target field that identifies a document.
        mapping: The field mapping.
        index_params: Plain JSON dict of index parameters.
        created: ISO timestamp set by the store on first save.
        updated: ISO timestamp set by the store on each save.
        version: Optimistic-concurrency counter; 0 until first saved.
    """

    name: str
    source_ref: SourceRef
    id_field: str
    mapping: MappingSpec = field(default_factory=MappingSpec)
    index_params: dict[str, Any] = field(default_factory=dict)
    created: str = ""
    updated: str = ""
    version: int = 0

    def __post_init__(self) -> None:
        """Validate the name and keep index parameters secret-free."""
        validate_name(self.name)
        _check_no_secret(self.index_params, "index_params")

    def validate(self, registry: ConnectorRegistry | None = None) -> list[DatasetIssue]:
        """Check the dataset before creating the index.

        Args:
            registry: Registry used to resolve the connector id; the
                process-wide one by default.

        Returns:
            The issues found, empty when the dataset is usable.
        """
        issues: list[DatasetIssue] = []
        reg = registry if registry is not None else get_registry()
        if not reg.has(self.source_ref.connector):
            issues.append(
                DatasetIssue(
                    "unknown_connector", f"unknown connector {self.source_ref.connector!r}"
                )
            )
        kept = [m for m in self.mapping.fields if m.role != "exclude"]
        if not kept:
            issues.append(DatasetIssue("empty_mapping", "mapping keeps no field"))
        seen: set[str] = set()
        for m in kept:
            if m.target in seen:
                issues.append(DatasetIssue("duplicate_target", f"duplicate target {m.target!r}"))
            seen.add(m.target)
        id_maps = [m for m in kept if m.target == self.id_field]
        if not id_maps:
            issues.append(
                DatasetIssue("id_not_in_mapping", f"id field {self.id_field!r} is not mapped")
            )
        elif id_maps[0].role != "id":
            issues.append(
                DatasetIssue(
                    "id_role", f"id field {self.id_field!r} has role {id_maps[0].role!r}, not 'id'"
                )
            )
        extra_ids = [m.target for m in kept if m.role == "id" and m.target != self.id_field]
        if extra_ids:
            issues.append(DatasetIssue("multiple_ids", f"several id fields: {extra_ids}"))
        for m in kept:
            if m.role == "vector" and not isinstance(m.options.get("dimension"), int):
                issues.append(
                    DatasetIssue("vector_dimension", f"vector {m.target!r} needs an int dimension")
                )
        return issues

    def build_schema(self) -> Schema:
        """Build the Whoosh schema of the mapped fields.

        Raises:
            DatasetError: If validation (except the connector check) finds an issue.
        """
        issues = [i for i in self.validate() if i.code != "unknown_connector"]
        if issues:
            raise DatasetError("; ".join(i.message for i in issues))
        return self.mapping.build_schema()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view."""
        return {
            "name": self.name,
            "source_ref": self.source_ref.to_dict(),
            "id_field": self.id_field,
            "mapping": self.mapping.to_dict(),
            "index_params": dict(self.index_params),
            "created": self.created,
            "updated": self.updated,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Dataset:
        """Rebuild from :meth:`to_dict` output.

        Raises:
            DatasetError: If a field is invalid (mapping errors included).
        """
        try:
            return cls(
                name=data["name"],
                source_ref=SourceRef.from_dict(data["source_ref"]),
                id_field=data["id_field"],
                mapping=MappingSpec.from_dict(data.get("mapping") or {}),
                index_params=dict(data.get("index_params") or {}),
                created=data.get("created", ""),
                updated=data.get("updated", ""),
                version=int(data.get("version", 0)),
            )
        except KeyError as exc:
            raise DatasetError(f"missing dataset key {exc}") from exc
