"""Schema discovery logic for result sets from various data sources.

``SchemaDiscovery`` is used by data sources that consume **raw/untyped**
records (JSON, CSV, REST, GraphQL, Pydantic models, SQL result sets).
It infers a Whoosh ``Schema`` from actual data values or DB metadata.

Data sources backed by **strongly-typed systems** (Pandas, Polars,
PyArrow, SQLAlchemy, Peewee, Tortoise ORM) implement their own
``discover_schema()`` directly from the native type system and do not
need ``SchemaDiscovery``.

Type mapping itself is **not** duplicated here: every inference delegates
to the canonical :class:`whoosh_modern.models.base.TypeMapper`.

Author: dorel14
Version: 3.2.0
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import decimal as _decimal
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import TYPE_CHECKING, Any, cast

from whoosh.fields import BOOLEAN, DATETIME, ID, KEYWORD, NUMERIC, STORED, TEXT, FieldType, Schema
from whoosh_modern.exceptions import SchemaDiscoveryError
from whoosh_modern.models.base import TypeMapper
from whoosh_modern.models.types import SearchOptions

if TYPE_CHECKING:
    from whoosh.analysis.analyzers import Analyzer

# String aliases accepted wherever a field type override is expected.
FIELD_ALIASES: dict[str, Callable[[], Any]] = {
    "text": lambda: TEXT(stored=True),
    "keyword": lambda: KEYWORD(stored=True, commas=True, lowercase=True),
    "id": lambda: ID(stored=True),
    "numeric": lambda: NUMERIC(stored=True),
    "datetime": lambda: DATETIME(stored=True),
    "boolean": lambda: BOOLEAN(stored=True),
    "stored": lambda: STORED(),
}


def resolve_field_type(spec: Any) -> Any:
    """Turn an override spec (alias, field class or instance) into a field instance.

    Args:
        spec: Alias such as ``"text"``, a ``FieldType`` subclass or instance.

    Returns:
        A field type instance.

    Raises:
        ValueError: If the alias is unknown or the spec is not a field type.
    """
    if isinstance(spec, str):
        factory = FIELD_ALIASES.get(spec.strip().lower())
        if factory is None:
            raise ValueError(
                f"Unknown field type alias {spec!r}; available: {sorted(FIELD_ALIASES)}"
            )
        return factory()
    if isinstance(spec, type) and issubclass(spec, FieldType):
        return cast(Any, spec)()
    if isinstance(spec, FieldType):
        return spec
    raise ValueError(f"Invalid field type override: {spec!r}")


def coerce_for_field(value: Any, field_type: Any, field_name: str | None = None) -> Any:
    """Coerce a raw value to what the declared field type expects.

    NUMERIC fields receive ``int``/``float`` (from strings), DATETIME fields a
    ``datetime`` (from ISO strings); other scalars follow the legacy rule
    (non-string scalars are stringified, except booleans for BOOLEAN fields).
    The final validation reuses :meth:`ValidationFramework.coerce_value`.

    Args:
        value: Raw value from the data source.
        field_type: Target Whoosh field instance.
        field_name: Optional name used in error messages.

    Returns:
        The coerced value.

    Raises:
        ValidationError: If the value is not compatible with the field.
    """
    from whoosh_modern.validation import ValidationFramework

    if value is None or isinstance(value, bytes | list | tuple):
        return value
    # DATETIME subclasses NUMERIC in whoosh: test it first.
    if isinstance(field_type, DATETIME):
        if isinstance(value, str):
            try:
                parsed = _dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
                value = parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
            except ValueError:
                pass  # let coerce_value raise the typed error
        return ValidationFramework.coerce_value(value, field_type, field_name=field_name)
    if isinstance(field_type, NUMERIC):
        if isinstance(value, str):
            text = value.strip()
            numtype = getattr(field_type, "numtype", int)
            try:
                value = numtype(text)
            except (TypeError, ValueError):
                # On failure keep the raw value: coerce_value raises the typed error.
                with contextlib.suppress(TypeError, ValueError):
                    value = float(text) if numtype is float else int(float(text))
        return ValidationFramework.coerce_value(value, field_type, field_name=field_name)
    if isinstance(field_type, BOOLEAN):
        return value
    if not isinstance(value, str):
        return str(value)
    return value


def _digest(values: Any) -> str:
    """Return a short, order-independent sha256 digest of a collection."""
    if isinstance(values, Mapping):
        items = sorted((str(k), str(v)) for k, v in values.items())
    else:
        items = sorted(str(v) for v in values)
    payload = json.dumps(items, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


#: Scalar analyzer settings that change the indexed terms.
_SCALAR_SETTINGS = (
    "min",
    "max",
    "lang",
    "renumber",
    "delims",
    "splitting",
    "mergewords",
    "mergenums",
)
#: Collection settings, compared through an order-independent digest.
_COLLECTION_SETTINGS = ("stops", "ignore", "overrides", "charmap")


def _describe_component(component: Any) -> dict[str, Any]:
    """Describe one analyzer component by the settings that change its output.

    Only an allowlist of attributes is read (tokenizer pattern, stop words,
    stemming language and function, ignored words, stem overrides, charset
    maps, intra-word splitting flags), so that
    bookkeeping attributes (caches, ``snowball_version`` on old pickles) never
    turn an unchanged analyzer into a schema change.
    """
    desc: dict[str, Any] = {"class": type(component).__name__}
    attrs = vars(component) if hasattr(component, "__dict__") else {}
    expression = attrs.get("expression")
    if expression is not None:
        desc["expression"] = getattr(expression, "pattern", str(expression))
        desc["gaps"] = bool(attrs.get("gaps", False))
    for name in _SCALAR_SETTINGS:
        if name in attrs and isinstance(attrs[name], str | int | float | bool | type(None)):
            desc[name] = attrs[name]
    stemfn = attrs.get("stemfn")
    if stemfn is not None:
        desc["stemfn"] = (
            f"{getattr(stemfn, '__module__', '')}.{getattr(stemfn, '__qualname__', '')}"
        )
    for name in _COLLECTION_SETTINGS:
        value = attrs.get(name)
        if isinstance(value, Mapping | set | frozenset | list | tuple):
            desc[name] = _digest(value)
    return desc


def _describe_analyzer(analyzer: Any) -> list[dict[str, Any]] | None:
    """Describe an analyzer as the ordered list of its components."""
    if analyzer is None:
        return None
    items = getattr(analyzer, "items", None)
    components = list(items) if isinstance(items, list | tuple) else [analyzer]
    return [_describe_component(c) for c in components]


def _describe_field(f: Any) -> dict[str, Any]:
    """Return the contract-relevant options of a field as JSON-safe values."""
    cls = type(f)
    analyzer = getattr(f, "analyzer", None)
    numtype = getattr(f, "numtype", None)
    return {
        "class": f"{cls.__module__}.{cls.__qualname__}",
        "stored": bool(getattr(f, "stored", False)),
        "unique": bool(getattr(f, "unique", False)),
        "analyzer": type(analyzer).__name__ if analyzer is not None else None,
        "analysis": _describe_analyzer(analyzer),
        "numtype": getattr(numtype, "__name__", None) if numtype is not None else None,
        "bits": getattr(f, "bits", None),
        "scorable": bool(getattr(f, "scorable", False)),
        "sortable": bool(getattr(f, "sortable_typecode", None)),
        "vector": bool(getattr(f, "vector", None)) or "vector" in cls.__name__.lower(),
    }


def _schema_description(schema: Any) -> dict[str, dict[str, Any]]:
    return {name: _describe_field(schema[name]) for name in sorted(schema.names())}


def schema_fingerprint(schema: Any) -> str:
    """Compute a stable sha256 fingerprint of a schema's contract.

    Independent of field declaration order and of the Python hash seed.

    Args:
        schema: A Whoosh ``Schema``.

    Returns:
        Hex digest string.
    """
    payload = json.dumps(_schema_description(schema), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SchemaDiff:
    """Difference between two schemas.

    Attributes:
        added: Field names only present in the new schema.
        removed: Field names only present in the old schema.
        changed: Field name -> (old options, new options) for modified fields.
    """

    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    changed: dict[str, tuple[dict[str, Any], dict[str, Any]]] = dc_field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.added or self.removed or self.changed)

    def summary(self) -> str:
        """Human-readable one-paragraph description of the diff."""
        parts: list[str] = []
        if self.added:
            parts.append(f"added: {', '.join(self.added)}")
        if self.removed:
            parts.append(f"removed: {', '.join(self.removed)}")
        for name, (old, new) in self.changed.items():
            delta = ", ".join(
                f"{k} {old.get(k)!r}->{new.get(k)!r}"
                for k in sorted(new)
                if old.get(k) != new.get(k)
            )
            parts.append(f"changed {name}: {delta}")
        return "; ".join(parts) or "no differences"


def compare_schemas(old: Any, new: Any) -> SchemaDiff:
    """Compare two schemas field by field.

    Args:
        old: Previous (e.g. stored) schema.
        new: Candidate schema.

    Returns:
        A :class:`SchemaDiff` (falsy when schemas are equivalent).
    """
    old_d = _schema_description(old)
    new_d = _schema_description(new)
    return SchemaDiff(
        added=tuple(sorted(set(new_d) - set(old_d))),
        removed=tuple(sorted(set(old_d) - set(new_d))),
        changed={
            n: (old_d[n], new_d[n]) for n in sorted(set(old_d) & set(new_d)) if old_d[n] != new_d[n]
        },
    )


class SchemaDiscovery:
    """Infers Whoosh Schema from data source results.

    Provides static methods to build a Whoosh ``Schema`` from SQL column
    metadata, sample documents, or optimized field type detection.
    """

    SQL_TYPE_MAP: dict[str, type] = {
        "VARCHAR": TEXT,
        "TEXT": TEXT,
        "CHAR": TEXT,
        "INTEGER": NUMERIC,
        "BIGINT": NUMERIC,
        "SMALLINT": NUMERIC,
        "FLOAT": NUMERIC,
        "DOUBLE": NUMERIC,
        "DECIMAL": NUMERIC,
        "BOOLEAN": BOOLEAN,
        "DATE": DATETIME,
        "TIMESTAMP": DATETIME,
        "UUID": ID,
        "JSON": KEYWORD,
        "ENUM": KEYWORD,
        "COUNT": NUMERIC,
        "SUM": NUMERIC,
        "AVG": NUMERIC,
        "MIN": NUMERIC,
        "MAX": NUMERIC,
        "STRING_AGG": TEXT,
    }

    @staticmethod
    def apply_contract(
        schema: Schema,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> Schema:
        """Apply explicit field type overrides and exclusions to a schema.

        Overrides always win over inference.

        Args:
            schema: Inferred schema.
            overrides: Field name -> field type, class or alias (``"text"``,
                ``"keyword"``, ``"id"``, ``"numeric"``, ``"datetime"``,
                ``"boolean"``, ``"stored"``).
            exclude: Field names to drop.

        Returns:
            A new Schema.

        Raises:
            ValueError: If an override names an unknown (or excluded) column.
        """
        if not overrides and not exclude:
            return schema
        excluded = set(exclude or ())
        available = [n for n in schema.names() if n not in excluded]
        fields: dict[str, Any] = {n: schema[n] for n in available}
        for name, spec in (overrides or {}).items():
            if name not in fields:
                raise ValueError(
                    f"Override for unknown field {name!r}; available columns: {sorted(fields)}"
                )
            fields[name] = resolve_field_type(spec)
        return Schema(**fields)

    @staticmethod
    def from_result_set(
        columns: Sequence[Sequence[str | None]],
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> Schema:
        """Infer Schema from column name/type tuples.

        Args:
            columns: List of (column_name, sql_type) tuples or lists; ``sql_type``
                may be ``None`` when the driver does not report it (mapped to TEXT).
            overrides: Optional field type overrides (win over inference).
            exclude: Optional field names to drop.

        Returns:
            Whoosh Schema with fields inferred from column types.

        Raises:
            SchemaDiscoveryError: If duplicate column names are found.
        """
        fields: dict[str, Any] = {}
        seen: set[str] = set()

        for col in columns:
            raw_name = col[0]
            if not raw_name:
                raise SchemaDiscoveryError(f"Column without a name in result set: {tuple(col)!r}")
            col_name = str(raw_name)
            sql_type = col[1]
            if col_name in seen:
                raise SchemaDiscoveryError(
                    f"Duplicate column name: {col_name}",
                    field=col_name,
                )
            seen.add(col_name)

            whoosh_field = SchemaDiscovery._map_type(sql_type)
            fields[col_name] = whoosh_field

        return SchemaDiscovery.apply_contract(Schema(**fields), overrides, exclude)

    @staticmethod
    def from_sample(
        documents: Sequence[Any],
        sample_size: int = 5,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
        *,
        stored: bool = False,
        text_analyzer: Analyzer | None = None,
        keyword_options: Mapping[str, Any] | None = None,
    ) -> Schema:
        """Infer Schema from sample documents.

        Samples multiple documents and takes the majority type
        for each field to avoid outliers skewing the schema.

        Without any of the keyword-only options the result is identical to
        previous versions (field classes with default options). When one of
        them is given, every inferred field is built as an instance that
        honours it, and ``NUMERIC`` fields keep the inferred ``numtype``
        (``float`` values give ``NUMERIC(float)``).

        Args:
            documents: List of document mappings to infer types from.
            sample_size: Number of documents to sample for type inference.
            overrides: Optional field type overrides (win over inference).
            exclude: Optional field names to drop.
            stored: Store the value of every inferred field.
            text_analyzer: Analyzer used by inferred ``TEXT`` fields
                (e.g. a ``StemmingAnalyzer`` or an accent-folding chain).
            keyword_options: Extra ``KEYWORD`` options for inferred keyword
                fields, e.g. ``{"commas": True, "lowercase": True}``.

        Returns:
            Whoosh Schema with fields inferred from document values.

        Raises:
            TypeError: If ``keyword_options`` holds an option ``KEYWORD``
                does not accept.

        Example:
            >>> from whoosh.fields import TEXT
            >>> schema = SchemaDiscovery.from_sample([{"title": "Hi"}], stored=True)
            >>> isinstance(schema["title"], TEXT) and schema["title"].stored
            True
        """
        if not documents:
            return SchemaDiscovery.apply_contract(Schema(), overrides, exclude)

        sample = documents[:sample_size]
        configured = stored or text_analyzer is not None or bool(keyword_options)
        if not configured:
            field_types: dict[str, list[type]] = {}
            for doc in sample:
                for key, value in doc.items():
                    inferred = SchemaDiscovery._infer_field_type(value)
                    field_types.setdefault(key, []).append(inferred)

            fields: dict[str, Any] = {}
            for field_name, types in field_types.items():
                if not types:
                    fields[field_name] = TEXT
                else:
                    most_common = Counter(types).most_common(1)[0][0]
                    fields[field_name] = most_common
            SchemaDiscovery._refine_numeric_fields(fields, sample)
            return SchemaDiscovery.apply_contract(Schema(**fields), overrides, exclude)

        options = SearchOptions(stored=stored)
        samples: dict[str, list[Any]] = {}
        for doc in sample:
            for key, value in doc.items():
                samples.setdefault(key, []).append(TypeMapper.map_value(value, options))

        built: dict[str, Any] = {}
        for field_name, instances in samples.items():
            winner = Counter(type(i) for i in instances).most_common(1)[0][0]
            matching = [i for i in instances if type(i) is winner]
            # Mixed int/float samples: float wins so no value is truncated.
            float_numeric = next(
                (i for i in matching if getattr(i, "numtype", None) is float), None
            )
            representative = float_numeric or matching[0]
            built[field_name] = SchemaDiscovery._configure_field(
                representative,
                stored=stored,
                text_analyzer=text_analyzer,
                keyword_options=keyword_options,
            )
        SchemaDiscovery._refine_numeric_fields(built, sample)
        return SchemaDiscovery.apply_contract(Schema(**built), overrides, exclude)

    @staticmethod
    def _refine_numeric_fields(fields: dict[str, Any], sample: Sequence[Mapping[str, Any]]) -> None:
        """Fit integer ``NUMERIC`` fields to the sampled values.

        A field inferred as an integer ``NUMERIC`` (32 bits by default)
        becomes ``NUMERIC(float)`` when a sampled value has a fraction
        (``float`` or ``Decimal``), so ``1.5`` is not truncated to ``1``, and
        ``NUMERIC(int, bits=64)`` when a sampled int does not fit in 32 bits
        (a PostgreSQL ``bigint``). Only the sampled values are known, so a
        column whose first such value comes later still needs an override.

        Args:
            fields: Inferred fields by name, edited in place.
            sample: The sampled documents (at most ``sample_size``).
        """
        for name, field in list(fields.items()):
            is_int_numeric = field is NUMERIC or (
                isinstance(field, NUMERIC)
                and not isinstance(field, DATETIME)
                and getattr(field, "numtype", None) is int
            )
            if not is_int_numeric:
                continue
            fractional = wide = False
            for doc in sample:
                value = doc.get(name)
                if isinstance(value, float | _decimal.Decimal):
                    fractional = True
                    break
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and not -(2**31) <= value < 2**31
                ):
                    wide = True
            stored = bool(getattr(field, "stored", False))
            if fractional:
                fields[name] = NUMERIC(
                    cast(Any, float), stored=stored
                )  # numtype is inferred as type[int]
            elif wide and getattr(field, "bits", 32) < 64:
                fields[name] = NUMERIC(int, bits=64, stored=stored)

    @staticmethod
    def _configure_field(
        field: Any,
        *,
        stored: bool,
        text_analyzer: Analyzer | None,
        keyword_options: Mapping[str, Any] | None,
    ) -> Any:
        """Rebuild an inferred field instance with the requested options.

        Args:
            field: Field instance returned by ``TypeMapper.map_value``.
            stored: Whether the field value is stored.
            text_analyzer: Analyzer for ``TEXT`` fields, if any.
            keyword_options: Extra ``KEYWORD`` options, if any.

        Returns:
            A field instance.
        """
        if isinstance(field, TEXT):
            if text_analyzer is not None:
                return TEXT(stored=stored, analyzer=text_analyzer)
            return TEXT(stored=stored)
        if isinstance(field, KEYWORD):
            kwargs: dict[str, Any] = {"stored": stored}
            kwargs.update(keyword_options or {})
            return KEYWORD(**kwargs)
        if isinstance(field, DATETIME):
            return DATETIME(stored=stored)
        if isinstance(field, NUMERIC):
            numtype = getattr(field, "numtype", int)
            return NUMERIC(numtype, stored=stored)
        if isinstance(field, BOOLEAN):
            return BOOLEAN(stored=stored)
        if isinstance(field, ID):
            return ID(stored=stored)
        return field

    @staticmethod
    def from_sample_optimized(
        documents: Sequence[Any],
        sample_size: int = 5,
        searchable_text: Sequence[str] | None = None,
        *,
        stored: bool = False,
        text_analyzer: Analyzer | None = None,
        keyword_options: Mapping[str, Any] | None = None,
    ) -> Schema:
        """Infer an optimized Schema from sample documents.

        Applies post-processing rules to reduce index size:
        - drop TEXT fields not listed in ``searchable_text``
        - downgrade obviously unique identifiers from TEXT to ID
        - downgrade low-cardinality boolean-like TEXT to BOOLEAN

        ``ID`` and ``BOOLEAN`` fields produced by these rules are always
        stored, as before. The keyword-only options are passed to
        :meth:`from_sample` for the other fields.

        Args:
            documents: List of document mappings to infer types from.
            sample_size: Number of documents to sample for type inference.
            searchable_text: field names that should remain TEXT. All other
                TEXT-like fields are dropped unless their inferred type is
                already more specific than TEXT.
            stored: Store the value of every kept field.
            text_analyzer: Analyzer used by the ``TEXT`` fields that are kept.
            keyword_options: Extra ``KEYWORD`` options for keyword fields.

        Returns:
            Optimized Whoosh Schema.
        """
        base = SchemaDiscovery.from_sample(
            documents,
            sample_size=sample_size,
            stored=stored,
            text_analyzer=text_analyzer,
            keyword_options=keyword_options,
        )
        searchable = set(searchable_text or [])
        optimized: dict[str, Any] = {}
        for name, field in base.items():
            current = type(field).__name__
            if current == "TEXT" and name not in searchable:
                continue
            usage = {
                "is_id": SchemaDiscovery._looks_like_id(name),
                "is_bool": SchemaDiscovery._looks_like_bool(documents, name),
            }
            suggested = TypeMapper.suggest_type(current, usage)
            if suggested == "BOOLEAN":
                optimized[name] = BOOLEAN(stored=True)
                continue
            if suggested == "ID":
                optimized[name] = ID(stored=True)
                continue
            optimized[name] = field
        return Schema(**optimized)

    @staticmethod
    def detect_id_field(fields: dict[str, Any]) -> str | None:
        """Detect ID field from schema fields.

        Args:
            fields: Dict of field name to Whoosh field type.

        Returns:
            Name of the ID field, or None if no ID field is found.
        """
        for name, field in fields.items():
            if isinstance(field, ID):
                return name
        return None

    @staticmethod
    def _map_type(sql_type: str | None) -> Any:
        """Map a SQL type string to a Whoosh field class.

        Args:
            sql_type: SQL type name (e.g. ``"VARCHAR"``, ``"INTEGER"``), or ``None``.

        Returns:
            A Whoosh field class (TEXT, NUMERIC, BOOLEAN, DATETIME, ID, KEYWORD).
        """
        upper = (sql_type or "UNKNOWN").upper().strip()
        return SchemaDiscovery.SQL_TYPE_MAP.get(upper, TEXT)

    @staticmethod
    def _infer_field_type(value: Any) -> Any:
        """Infer a Whoosh field class from a Python value.

        Delegates to the canonical
        :meth:`whoosh_modern.models.base.TypeMapper.map_value`.

        Args:
            value: A sample Python value to infer the type from.

        Returns:
            A Whoosh field class (BOOLEAN, NUMERIC, KEYWORD, TEXT).
        """
        return type(TypeMapper.map_value(value))

    @staticmethod
    def _looks_like_id(name: str) -> bool:
        """Check if a field name looks like an identifier.

        Args:
            name: The field name to check.

        Returns:
            True if the name ends with ``"id"`` or equals ``"id"`` (case-insensitive).
        """
        lower = name.lower()
        return lower.endswith("id") or lower == "id"

    @staticmethod
    def _looks_like_bool(documents: Sequence[Any], field: str, sample_size: int = 20) -> bool:
        """Check if a TEXT field's values resemble boolean values.

        Args:
            documents: Sequence of document dicts to sample.
            field: The field name to inspect.
            sample_size: Maximum number of documents to sample.

        Returns:
            True if all sampled values are recognized as boolean-like.
        """
        sample = [doc.get(field) for doc in documents[:sample_size] if field in doc]
        if not sample:
            return False
        lowered = {str(v).lower() for v in sample}
        return lowered.issubset({"true", "false", "1", "0", "yes", "no", "oui", "non"})
