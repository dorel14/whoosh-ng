"""Log search template: raw line kept, parsed fields, log-aware tokenisation, facets.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from whoosh.analysis import Filter, LowercaseFilter, RegexTokenizer
from whoosh.fields import DATETIME, ID, STORED, TEXT
from whoosh.query import DateRange
from whoosh_modern.application import SearchApplication
from whoosh_modern.data_sources.iterable import IterableSource

__all__ = [
    "DEFAULT_FIELDS",
    "FACETS",
    "FORMATS",
    "LOG_ANALYZER",
    "LogFormat",
    "LogSearchApplication",
    "date_range",
    "parse_lines",
    "parse_otlp",
]

_KEY_VALUE = re.compile(r"[=@]")
_PART = re.compile(r"[\W_]+")


def _pieces(text: str) -> list[str]:
    """Split on ``=`` and ``@`` first, then on punctuation, keeping each piece whole."""
    out: list[str] = []
    for piece in _KEY_VALUE.split(text):
        subs = [p for p in _PART.split(piece) if p]
        out += ([piece] if piece and piece != text else []) + (subs if subs != [piece] else [])
    return out


class _PartsFilter(Filter):
    """After each token, emit its parts: ``rhost=10.0.0.1`` -> ``10.0.0.1 rhost 10 0 0 1``."""

    def __call__(self, tokens: Iterable[Any]) -> Iterator[Any]:
        for token in tokens:
            yield token
            for part in _pieces(token.text):
                sub = copy.copy(token)
                sub.text = part
                yield sub


#: A token is a run of non-space characters (brackets, quotes, commas excluded) that starts
#: and ends on a word character or ``/``: IPs, UUIDs, paths, ``org.apache.Foo``, ``0x1f3a`` and
#: ``user=root`` stay whole, then their parts are indexed too, so both queries match.
LOG_ANALYZER = (
    RegexTokenizer(re.compile(r"""[/\w](?:[^\s,;()\[\]"'<>]*[\w/])?"""))
    | LowercaseFilter()
    | _PartsFilter()
)

DEFAULT_FIELDS: dict[str, Any] = {
    "id": ID(stored=True, unique=True),
    "raw": STORED(),
    "timestamp": DATETIME(stored=True, sortable=True),
    "host": ID(stored=True),
    "service": ID(stored=True),
    "component": ID(stored=True),
    "level": ID(stored=True),
    "message": TEXT(stored=True, analyzer=LOG_ANALYZER),
    "log_template": ID(stored=True),
    "exception": TEXT(analyzer=LOG_ANALYZER),
    "trace_id": ID(stored=True),
}

#: Facets offered by :meth:`SearchApplication.faceted_search` for this template.
FACETS = ("level", "component", "host")


class LogFormat(NamedTuple):
    """A log line format: a regex with named groups and the timestamp layout.

    Group names are field names (``timestamp`` is required; ``level``, ``host``,
    ``service``, ``component``, ``message``, ``trace_id`` are optional). A
    ``time_format`` without a year (``%Y``) takes the ``year`` given to the parser.
    """

    pattern: re.Pattern[str]
    time_format: str
    level: Callable[[dict[str, str]], str] | None = None


_FAILURE = re.compile(r"fail|invalid|error|refused|break-in|illegal", re.I)

#: Apache error log: ``[Sun Dec 04 04:47:44 2005] [error] [client 1.2.3.4] message``.
APACHE_ERROR = LogFormat(
    re.compile(
        r"\[(?P<timestamp>\w{3} \w{3} +\d+ [\d:]+ \d{4})\] \[(?P<level>\w+)\] "
        r"(?:\[client (?P<host>[^\]]+)\] )?(?P<message>.*)"
    ),
    "%a %b %d %H:%M:%S %Y",
)

#: OpenSSH (syslog): ``Dec 10 06:55:46 LabSZ sshd[24200]: message``. The line has no level:
#: failures, invalid users and refusals are "warning", the rest "info".
OPENSSH = LogFormat(
    re.compile(
        r"(?P<timestamp>\w{3} +\d+ [\d:]+) (?P<host>\S+) (?P<component>[\w./-]+)"
        r"(?:\[\d+\])?: (?P<message>.*)"
    ),
    "%b %d %H:%M:%S",
    lambda g: "warning" if _FAILURE.search(g["message"]) else "info",
)

#: Built-in parsers by name; add a :class:`LogFormat` for another format.
FORMATS: dict[str, LogFormat] = {"apache": APACHE_ERROR, "openssh": OPENSSH}


def parse_lines(
    lines: Iterable[str],
    fmt: LogFormat | str,
    *,
    year: int = 2015,
    service: str = "",
) -> Iterator[dict[str, Any]]:
    """Yield one document per non-empty line; a line the format does not parse keeps its raw text.

    Args:
        lines: Log lines.
        fmt: A :class:`LogFormat` or a key of :data:`FORMATS`.
        year: Year for formats whose timestamp has none (syslog).
        service: Value of the ``service`` field.
    """
    fmt = FORMATS[fmt] if isinstance(fmt, str) else fmt
    for number, line in enumerate(lines):
        raw = line.rstrip("\r\n")
        if not raw.strip():
            continue
        doc: dict[str, Any] = {"id": str(number), "raw": raw, "message": raw, "service": service}
        match = fmt.pattern.match(raw)
        if match:
            groups = {k: v for k, v in match.groupdict().items() if v}
            try:
                stamp = fmt.time_format
                text = groups.pop("timestamp")
                if "%Y" not in stamp:
                    stamp, text = f"%Y {stamp}", f"{year} {text}"
                doc["timestamp"] = datetime.strptime(text, stamp)
            except (KeyError, ValueError):
                pass  # no or unparseable date: keep the other fields
            doc.update(groups)
            if fmt.level and "level" not in doc:
                doc["level"] = fmt.level(doc)
        yield doc


#: OpenTelemetry severity numbers: 1-4 trace, 5-8 debug, 9-12 info, 13-16 warn...
_SEVERITIES = ("trace", "debug", "info", "warning", "error", "fatal")
_EPOCH = datetime(1970, 1, 1)


def _otlp_value(value: dict[str, Any] | None) -> Any:
    """Return the plain value of an OTLP ``AnyValue`` (``{"stringValue": ...}``...)."""
    for kind, item in (value or {}).items():
        if kind == "arrayValue":
            return [_otlp_value(v) for v in item.get("values", [])]
        if kind == "kvlistValue":
            return _otlp_attributes(item.get("values"))
        return int(item) if kind == "intValue" else item  # int64 is a JSON string
    return None


def _otlp_attributes(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {item["key"]: _otlp_value(item.get("value")) for item in items or []}


def _otlp_document(
    record: dict[str, Any], resource: dict[str, Any], scope: str, number: int
) -> dict[str, Any]:
    attributes = _otlp_attributes(record.get("attributes"))
    body = _otlp_value(record.get("body"))
    if body is not None and not isinstance(body, str):
        body = json.dumps(body, ensure_ascii=False)
    severity = int(record.get("severityNumber") or 0)
    level = (
        _SEVERITIES[min((severity - 1) // 4, 5)]
        if severity > 0
        else str(record.get("severityText") or "").lower()
    )
    exception = [attributes.get(f"exception.{part}") for part in ("type", "message", "stacktrace")]
    doc: dict[str, Any] = {
        "id": str(number),
        "raw": json.dumps(record, ensure_ascii=False, separators=(",", ":")),
        "message": body or str(attributes.get("event.name") or record.get("eventName") or ""),
        "service": resource.get("service.name"),
        "host": resource.get("host.name") or resource.get("service.instance.id"),
        "component": scope,
        "level": level,
        "exception": "\n".join(str(part) for part in exception if part),
        # The message before its values are filled in, as .NET loggers send it.
        "log_template": attributes.get("{OriginalFormat}"),
        "trace_id": record.get("traceId"),
    }
    # Some loggers leave the event time at 0: the collector's reading time is set then.
    nanos = int(record.get("timeUnixNano") or 0) or int(record.get("observedTimeUnixNano") or 0)
    if nanos:
        doc["timestamp"] = _EPOCH + timedelta(microseconds=nanos // 1000)
    return {name: value for name, value in doc.items() if value not in (None, "")}


def parse_otlp(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    """Yield one document per OpenTelemetry log record of OTLP JSON ``lines``.

    Each line is an export request (``{"resourceLogs": [...]}``), as the
    ``file`` exporter of the OpenTelemetry Collector writes them. ``service``,
    ``host`` and ``component`` come from ``service.name``, ``host.name`` (else
    ``service.instance.id``) and the scope name; times are UTC.

    Args:
        lines: OTLP JSON lines. Blank lines and requests without logs (traces,
            metrics) are skipped.

    Raises:
        ValueError: If a line is not JSON, or its content is not OTLP. The
            message gives the line number.
    """
    number = 0
    for position, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            for resource_logs in json.loads(line).get("resourceLogs", []):
                resource = _otlp_attributes(resource_logs.get("resource", {}).get("attributes"))
                for scope_logs in resource_logs.get("scopeLogs", []):
                    scope = scope_logs.get("scope", {}).get("name") or ""
                    for record in scope_logs.get("logRecords", []):
                        yield _otlp_document(record, resource, scope, number)
                        number += 1
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            raise ValueError(f"line {position} is not OTLP JSON: {exc}") from exc


def date_range(start: datetime | None = None, end: datetime | None = None) -> DateRange:
    """Return a ``timestamp`` filter, to pass as ``filter=`` to ``search`` or ``faceted_search``."""
    return DateRange("timestamp", start, end)


class LogSearchApplication(SearchApplication):
    """A :class:`SearchApplication` pre-configured for log lines.

    The raw line is stored as is; the parsed fields (``timestamp``, ``host``,
    ``component``, ``level``...) are searchable and ``FACETS`` give level,
    component and host counts. Lines the parser does not understand are still
    indexed, with their raw text as message. Pass ``fields=`` to add or replace
    field types.

    Example::

        app = LogSearchApplication.from_lines(lines, "openssh", year=2015).build()
        app.search("198.51.100.23")
        app.faceted_search("failed", facets=FACETS, filter=date_range(start, end))
    """

    def __init__(self, **kwargs: Any) -> None:
        kwargs["fields"] = {**DEFAULT_FIELDS, **(kwargs.get("fields") or {})}
        super().__init__(**kwargs)

    @classmethod
    def from_lines(
        cls,
        lines: Iterable[str],
        fmt: LogFormat | str,
        *,
        year: int = 2015,
        service: str = "",
        **kwargs: Any,
    ) -> LogSearchApplication:
        """Create an application over ``lines`` parsed with ``fmt`` (see :func:`parse_lines`)."""
        rows = list(lines)
        source = IterableSource(
            lambda: parse_lines(rows, fmt, year=year, service=service), id_field="id"
        )
        return cls(source=source, **kwargs)

    @classmethod
    def from_otlp(cls, path: str | Path, **kwargs: Any) -> LogSearchApplication:
        """Create an application over a file of OpenTelemetry logs (see :func:`parse_otlp`).

        The file is read line by line while indexing, never loaded whole.
        """
        source_path = Path(path)

        def documents() -> Iterator[dict[str, Any]]:
            with source_path.open(encoding="utf-8") as lines:
                yield from parse_otlp(lines)

        return cls(source=IterableSource(documents, id_field="id"), **kwargs)
