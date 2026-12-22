"""Log search template: raw line kept, parsed fields, log-aware tokenisation, facets.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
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
            except ValueError:
                doc.update(groups)  # unparseable date: keep the other fields
            else:
                doc.update(groups)
            if fmt.level and "level" not in doc:
                doc["level"] = fmt.level(doc)
        yield doc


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
        app.search("173.234.31.186")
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
