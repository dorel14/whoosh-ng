"""Declarative, serializable field mapping from a source to an index.

A :class:`MappingSpec` lists :class:`FieldMapping` entries (source field,
target field, role, conversion). Everything is plain JSON data: conversions are
referenced by the name of an entry of :data:`whoosh_modern.schema_contract.COERCIONS`
and analyzers by a short name, so a mapping can be stored, diffed and reloaded
without pickling callables or Whoosh instances.

An identifier may be made of several source fields (``FieldMapping.parts``). Out
of scope here: any other concatenation, and extracting a part of a value
(regex, JSON path). The ``vector`` role is declarative metadata only
(``options["dimension"]``, ``options["model"]``); it is not wired to any
embedding pipeline and produces no Whoosh field.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, cast

from whoosh.fields import BOOLEAN, DATETIME, ID, KEYWORD, NUMERIC, STORED, TEXT, Schema
from whoosh_modern.analysis.structured.registry import AnalyzerConfigError, get_registry
from whoosh_modern.schema_contract import COERCIONS, FieldSpec

if TYPE_CHECKING:
    from whoosh_modern.discovery.report import SchemaReport

__all__ = [
    "ANALYZERS",
    "LANGUAGE_ANALYZERS",
    "ON_ERROR",
    "ROLES",
    "FieldMapping",
    "MappingError",
    "MappingSpec",
    "component_field",
    "compose_id",
    "composed_id",
    "identifier_field",
    "is_identifier",
]

ROLES: tuple[str, ...] = (
    "id",
    "text",
    "keyword",
    "numeric",
    "date",
    "boolean",
    "metadata",
    "stored",
    "vector",
    "exclude",
)
"""Closed vocabulary of mapping roles."""

ON_ERROR: tuple[str, ...] = ("null", "default", "skip_document", "raise")
"""Policies for a value that cannot be converted (see ``FieldSpec``)."""

LANGUAGE_ANALYZERS: tuple[str, ...] = ("de", "en", "es", "fr", "it")
"""Analyzer names that are a language: its stop words and stemmer, accents folded."""

ANALYZERS: tuple[str, ...] = (
    "standard",
    "simple",
    "keyword",
    "stemming",
    "fancy",
    *LANGUAGE_ANALYZERS,
)
"""Analyzer names accepted in ``FieldMapping.analyzer`` (``stemming`` is English)."""

_ROLE_OPTION_KEYS: dict[str, frozenset[str]] = {
    # Keys each Whoosh field constructor accepts, so a mapping that loads
    # also builds its schema.
    "id": frozenset({"field_boost", "sortable", "unique"}),
    "text": frozenset({"field_boost", "phrase", "sortable"}),
    "keyword": frozenset({"commas", "field_boost", "lowercase", "scorable", "sortable", "unique"}),
    "numeric": frozenset({"field_boost", "numtype", "sortable", "unique"}),
    "date": frozenset({"sortable", "unique"}),
    "boolean": frozenset({"field_boost"}),
    "vector": frozenset({"dimension", "model"}),
}
"""Options accepted per role; other roles (metadata, stored, exclude) take none."""


def compose_id(values: Iterable[Any]) -> str:
    r"""Return one identifier made of several values, such as ``1001|2``.

    ``|`` and ``\`` inside a value are escaped, so different values never make
    the same identifier.
    """
    return "|".join(str(v).replace("\\", "\\\\").replace("|", "\\|") for v in values)


class MappingError(ValueError):
    """A mapping is malformed (unknown role, conversion, option...)."""


def is_identifier(analyzer: str | None) -> bool:
    """Return whether ``analyzer`` names a structured identifier (``email``, ``gtin``...)."""
    return analyzer is not None and analyzer not in ANALYZERS and get_registry().has(analyzer)


def _analyzer(name: str, options: Mapping[str, Any] | None = None) -> Any:
    from whoosh import analysis

    if is_identifier(name):
        return get_registry().create(name, options)
    if name in LANGUAGE_ANALYZERS:
        from whoosh_modern.apps.products import product_analyzer

        return product_analyzer(name, languages=(name,))
    factories = {
        "standard": analysis.StandardAnalyzer,
        "simple": analysis.SimpleAnalyzer,
        "keyword": analysis.KeywordAnalyzer,
        "stemming": analysis.StemmingAnalyzer,
        "fancy": analysis.FancyAnalyzer,
    }
    return factories[name]()


@dataclass(frozen=True)
class FieldMapping:
    """How one source field becomes one index field.

    Attributes:
        source: Field name in the source.
        target: Field name in the index (rename = ``source`` -> ``target``).
        role: One of :data:`ROLES`. ``exclude`` drops the field.
        convert: Name of a coercion in ``COERCIONS``, or ``None``.
        on_error: One of :data:`ON_ERROR`.
        default: JSON value used when ``on_error="default"``.
        stored: Whether the value is kept in the stored fields.
        required: Whether the source must provide the field.
        analyzer: Optional name from :data:`ANALYZERS` (text-like roles), or
            of a structured identifier (``email``, ``gtin``, ``phone``...; see
            :mod:`whoosh_modern.analysis.structured`).
        options: Plain JSON options: Whoosh field options (``sortable``,
            ``unique``, ``field_boost``, ``commas``, ``lowercase``...) or, for
            the ``vector`` role, ``dimension`` and ``model``.
        parts: Source fields that make the identifier together
            (:func:`compose_id`), for rows that no single field identifies.
            Only for the ``id`` role; ``source`` is then a mere label. The
            fields may also be mapped on their own.
        analyzer_options: Options of a structured identifier
            (``{"region": "FR"}``).
        component: Keep only this part of a structured identifier, for
            example the ``domain`` of an address, in a field of its own. The
            same source may also be mapped whole.
    """

    source: str
    target: str = ""
    role: str = "text"
    convert: str | None = None
    on_error: str = "null"
    default: Any = None
    stored: bool = True
    required: bool = False
    analyzer: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    parts: tuple[str, ...] = ()
    analyzer_options: dict[str, Any] = field(default_factory=dict)
    component: str = ""

    def __post_init__(self) -> None:
        """Default the target to the source and validate every attribute.

        Raises:
            MappingError: On an empty name, unknown role, conversion, policy,
                analyzer or option, or a non-JSON default or option value.
        """
        if not isinstance(self.source, str) or not self.source:
            raise MappingError("source must be a non-empty string")
        if not self.target:
            object.__setattr__(self, "target", self.source)
        if self.role not in ROLES:
            raise MappingError(f"unknown role {self.role!r}; use one of {list(ROLES)}")
        if self.convert is not None and self.convert not in COERCIONS:
            raise MappingError(
                f"unknown conversion {self.convert!r}; use one of {sorted(COERCIONS)}"
            )
        if self.on_error not in ON_ERROR:
            raise MappingError(f"on_error must be one of {list(ON_ERROR)}, got {self.on_error!r}")
        identifier = is_identifier(self.analyzer)
        if self.analyzer is not None and self.analyzer not in ANALYZERS and not identifier:
            names = [*ANALYZERS, *get_registry().list()]
            raise MappingError(f"unknown analyzer {self.analyzer!r}; use one of {names}")
        if (self.analyzer_options or self.component) and not identifier:
            raise MappingError("analyzer_options and component need a structured identifier")
        if identifier and self.role not in ("text", "id") and not self.component:
            raise MappingError(f"analyzer {self.analyzer!r} needs the role 'text' or a component")
        object.__setattr__(self, "parts", tuple(self.parts))
        if self.parts and (self.role != "id" or len(set(self.parts)) < 2):
            raise MappingError("parts need the role 'id' and at least two different fields")
        allowed = _ROLE_OPTION_KEYS.get(self.role, frozenset())
        for key in self.options:
            if key not in allowed:
                raise MappingError(f"unknown option {key!r} for role {self.role!r}")
        try:
            json.dumps([self.default, self.options, self.analyzer_options])
        except (TypeError, ValueError) as exc:
            raise MappingError("default and options must be JSON data") from exc

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the mapping."""
        data: dict[str, Any] = {
            "source": self.source,
            "target": self.target,
            "role": self.role,
            "convert": self.convert,
            "on_error": self.on_error,
            "default": self.default,
            "stored": self.stored,
            "required": self.required,
            "analyzer": self.analyzer,
            "options": dict(self.options),
        }
        if self.parts:  # left out otherwise: older versions refuse unknown keys
            data["parts"] = list(self.parts)
        if self.analyzer_options:
            data["analyzer_options"] = dict(self.analyzer_options)
        if self.component:
            data["component"] = self.component
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FieldMapping:
        """Rebuild a mapping from :meth:`to_dict` output.

        Args:
            data: Dictionary with at least ``source``.

        Returns:
            The validated mapping.

        Raises:
            MappingError: If a key is unknown or a value is invalid.
        """
        known = set(cls.__dataclass_fields__)
        extra = set(data) - known
        if extra:
            raise MappingError(f"unknown mapping keys: {sorted(extra)}")
        if "source" not in data:
            raise MappingError("mapping needs a 'source'")
        return cls(**{**data, "options": dict(data.get("options") or {})})

    def whoosh_field(self) -> Any:
        """Build the Whoosh field for this mapping.

        Returns:
            A field instance, or ``None`` for ``exclude`` and ``vector``.
        """
        role = self.role
        if role in ("exclude", "vector"):
            return None
        opts = dict(self.options)
        stored = self.stored
        analyzer = None
        if self.analyzer and not self.component:
            try:
                analyzer = _analyzer(self.analyzer, self.analyzer_options)
            except AnalyzerConfigError as exc:
                raise MappingError(f"field {self.target!r}: {exc}") from exc
        if role == "id":
            return ID(stored=stored, **opts)
        if role == "text":
            if is_identifier(self.analyzer):
                opts.setdefault("phrase", False)  # the terms of a value have no order
            return TEXT(stored=stored, **({"analyzer": analyzer} if analyzer else {}), **opts)
        if role == "keyword":
            opts.setdefault("commas", True)
            opts.setdefault("lowercase", True)
            return KEYWORD(stored=stored, **opts)
        if role == "numeric":
            numtype = {"int": int, "float": float}.get(str(opts.pop("numtype", "")))
            if numtype is None:
                numtype = float if self.convert == "float" else int
            return NUMERIC(numtype=cast(Any, numtype), stored=stored, **opts)
        if role == "date":
            return DATETIME(stored=stored, **opts)
        if role == "boolean":
            return BOOLEAN(stored=stored, **opts)
        return STORED()  # metadata, stored

    def field_spec(self) -> FieldSpec | None:
        """Return the matching ``FieldSpec`` contract, or ``None`` if dropped."""
        whoosh_field = self.whoosh_field()
        if whoosh_field is None:
            return None
        return FieldSpec(
            field=whoosh_field,
            coerce=self.convert,
            on_error=self.on_error,  # type: ignore[arg-type]
            default=self.default,
            required=self.required,
        )


def identifier_field(
    mapping: FieldMapping, name: str, options: Mapping[str, Any] | None = None
) -> FieldMapping:
    """Return ``mapping`` read as a structured identifier, kept as text.

    Args:
        mapping: The mapping to change.
        name: Name of the analyzer (``email``, ``gtin``...).
        options: Its options.
    """
    return replace(
        mapping,
        role="text",
        convert="str",
        options={},
        analyzer=name,
        analyzer_options=dict(options or {}),
        component="",
    )


def component_field(mapping: FieldMapping, component: str, target: str) -> FieldMapping:
    """Return a facet on one component of the identifier that ``mapping`` holds.

    Args:
        mapping: The mapping of the whole identifier.
        component: Name of the component (``domain``).
        target: Name of the new index field.
    """
    return FieldMapping(
        source=mapping.source,
        target=target,
        role="keyword",
        options={"commas": True, "lowercase": False},
        analyzer=mapping.analyzer,
        analyzer_options=dict(mapping.analyzer_options),
        component=component,
    )


def composed_id(columns: Sequence[str], taken: Iterable[str]) -> FieldMapping:
    """Return the mapping of an identifier made of several source fields.

    Args:
        columns: The source fields, in order.
        taken: Target names already used; the field is called ``id``, else
            ``id_2``, ``id_3``...
    """
    used = set(taken)
    target, number = "id", 2
    while target in used:
        target, number = f"id_{number}", number + 1
    return FieldMapping(
        source="+".join(columns),
        target=target,
        role="id",
        required=True,
        options={"unique": True},
        parts=tuple(columns),
    )


@dataclass(frozen=True)
class MappingSpec:
    """An ordered list of :class:`FieldMapping`.

    Attributes:
        fields: The mappings, in schema order.
    """

    fields: tuple[FieldMapping, ...] = ()

    def __post_init__(self) -> None:
        """Normalize ``fields`` to a tuple."""
        object.__setattr__(self, "fields", tuple(self.fields))

    @property
    def targets(self) -> list[str]:
        """Target names of the kept (non-excluded) mappings."""
        return [m.target for m in self.fields if m.role != "exclude"]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the mapping."""
        return {"fields": [m.to_dict() for m in self.fields]}

    def to_json(self, **kwargs: Any) -> str:
        """Serialize to JSON (extra keyword arguments go to ``json.dumps``)."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MappingSpec:
        """Rebuild a spec from :meth:`to_dict` output.

        Raises:
            MappingError: If an entry is invalid.
        """
        return cls(tuple(FieldMapping.from_dict(item) for item in data.get("fields", [])))

    @classmethod
    def from_json(cls, text: str) -> MappingSpec:
        """Rebuild a spec from :meth:`to_json` output."""
        return cls.from_dict(json.loads(text))

    def compile(self) -> dict[str, FieldSpec]:
        """Compile to the ``FieldSpec`` contract, keyed by target name.

        Excluded and ``vector`` mappings produce no entry.

        Raises:
            MappingError: If two kept mappings share a target.
        """
        out: dict[str, FieldSpec] = {}
        for mapping in self.fields:
            spec = mapping.field_spec()
            if spec is None:
                continue
            if mapping.target in out:
                raise MappingError(f"duplicate target {mapping.target!r}")
            out[mapping.target] = spec
        return out

    def build_schema(self) -> Schema:
        """Build the Whoosh schema of the kept fields.

        Raises:
            MappingError: If two kept mappings share a target.
        """
        return Schema(**{name: spec.field for name, spec in self.compile().items()})

    @classmethod
    def from_report(
        cls, report: SchemaReport, id_columns: Sequence[str] | None = None
    ) -> MappingSpec:
        """Propose a default mapping from a discovery report.

        The first id candidate gets the ``id`` role; other fields follow their
        normalized type (numbers -> ``numeric``, dates -> ``date``, booleans ->
        ``boolean``, strings -> ``text`` or ``keyword``, ``json``/``mixed`` ->
        ``stored``, ``binary``/``null`` -> ``exclude``). Fields are kept under
        their own name; a non-nullable field is ``required``. A field with a
        ``logical_type`` is read as this identifier, always as text, and its
        ``logical_facet`` makes one more field (``email_domain``). Sensitive
        identifiers (social security, bank account) are left out.

        Args:
            report: A :class:`SchemaReport` from ``whoosh_modern.discovery``.
            id_columns: Fields that identify a row, for example one of
                ``report.key_candidates``. Several fields keep the role of
                their type and make a composed identifier called ``id``; none
                (``()``) leaves the mapping without identifier. By default the
                first id candidate is used.

        Returns:
            The proposed mapping, to be reviewed by the user.
        """
        if id_columns is None:
            id_columns = report.id_candidates[:1]
        id_name = id_columns[0] if len(id_columns) == 1 else None
        mappings: list[FieldMapping] = []
        for fr in report.fields:
            kind = fr.normalized_type
            if fr.name == id_name:
                role = "id"
            elif kind in ("int", "float"):
                role = "numeric"
            elif kind in ("date", "datetime"):
                role = "date"
            elif kind == "bool":
                role = "boolean"
            elif kind == "string":
                role = "keyword" if fr.roles[:1] == ("metadata",) else "text"
            elif kind in ("json", "mixed"):
                role = "stored"
            else:
                role = "exclude"
            options = {"numtype": "float"} if role == "numeric" and kind == "float" else {}
            mappings.append(
                FieldMapping(
                    source=fr.name,
                    role=role,
                    required=role == "id" or not fr.nullable,
                    options=options,
                )
            )
        facets = []
        for position, fr in enumerate(report.fields):
            if fr.logical_type is None or not is_identifier(fr.logical_type):
                continue
            whole = identifier_field(mappings[position], fr.logical_type, fr.logical_options)
            if get_registry().get(fr.logical_type).sensitive:
                # Private: in the index only if the user says so.
                mappings[position] = replace(mappings[position], role="exclude", options={})
                continue
            if mappings[position].role != "id":
                mappings[position] = whole
            if fr.logical_facet:
                taken = {m.target for m in (*mappings, *facets)}
                target = f"{fr.name}_{fr.logical_facet}"
                if target not in taken:
                    facets.append(component_field(whole, fr.logical_facet, target))
        mappings += facets
        if len(id_columns) > 1:
            mappings.append(composed_id(id_columns, [m.target for m in mappings]))
        return cls(tuple(mappings))
