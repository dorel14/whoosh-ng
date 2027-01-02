"""Fast CSV DataSource using csv.reader with pre-compiled column mapping.

Reads delimited files with ``csv.reader`` and a column index mapping.
:class:`~whoosh_modern.data_sources.csv_options.CSVOptions` controls the
header, quoting, null markers, date format and invalid-line policy; optional
type inference turns bool, int, float, date and datetime columns into Python
values. A scan can be checkpointed (byte offset, line number, last incremental
value) and resumed, and ``get(id)`` uses a light id-to-offset index.

Author: dorel14
Version: 4.0.0
"""

from __future__ import annotations

import codecs
import collections
import csv
import hashlib
import logging
import os
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, BinaryIO

from whoosh.fields import BOOLEAN, DATETIME, NUMERIC, Schema
from whoosh_modern.data_sources.capabilities import Capability, derive_capabilities
from whoosh_modern.data_sources.checkpoint import Checkpoint, CheckpointStore
from whoosh_modern.data_sources.contract import ValidationReport, check_fields, check_file
from whoosh_modern.data_sources.csv_options import CSVOptions
from whoosh_modern.data_sources.encoding import resolve_encoding
from whoosh_modern.data_sources.errors import ConnectorConfigError
from whoosh_modern.exceptions import DataSourceError
from whoosh_modern.schema_discovery import SchemaDiscovery

logger = logging.getLogger(__name__)

Document = Mapping[str, Any]

__all__ = ["BadLine", "BadLineReport", "FastCSVSource"]

_DEFAULT_DELIMITER = ","
_CANDIDATES = (",", ";", "\t", "|")
_DETECT_BYTES = 65536
_DETECT_LINES = 100
_DEFAULT_ENCODING = "utf-8"
_MAX_REPORTED = 1000
_HEAD_BYTES = 256
_TIME_DIRECTIVES = re.compile(r"%[HIMSfpXc]")
_INT = re.compile(r"[+-]?(0|[1-9]\d*)$")
_FLOAT = re.compile(r"[+-]?((0|[1-9]\d*)(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")
# Narrowest type first: a column takes the first kind every value accepts.
_FLOAT_TYPE: Any = float  # whoosh annotates numtype as ``type[int]``
_KIND_ORDER = ("bool", "int", "float", "date", "datetime")


def _sanitize_field_name(name: str) -> str:
    """Sanitize a CSV header into a valid Whoosh field name.

    Strips whitespace, replaces non-word characters with underscores,
    and collapses consecutive underscores.

    Args:
        name: The raw header string.

    Returns:
        A sanitized field name string.
    """
    name = name.strip()
    name = re.sub(r"[^\w]", "_", name)
    name = re.sub(r"_+", "_", name)
    return name.strip("_") or "field"


@dataclass(frozen=True)
class BadLine:
    """One invalid row met during a scan.

    Attributes:
        line: Physical line number (1-based, header included).
        reason: Why the row is invalid.
        raw: The beginning of the offending line.
    """

    line: int
    reason: str
    raw: str = ""


@dataclass
class BadLineReport:
    """Invalid rows met by the last scan.

    Attributes:
        rows_read: Rows read, valid or not (blank lines excluded).
        bad_count: Number of invalid rows.
        bad: The invalid rows, recorded only with ``on_bad_line="report"``
            and capped at 1000 entries.
    """

    rows_read: int = 0
    bad_count: int = 0
    bad: list[BadLine] = field(default_factory=list)

    @property
    def truncated(self) -> bool:
        """Whether more bad rows were met than listed in :attr:`bad`."""
        return bool(self.bad) and self.bad_count > len(self.bad)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the report."""
        return {
            "rows_read": self.rows_read,
            "bad_count": self.bad_count,
            "truncated": self.truncated,
            "bad": [{"line": b.line, "reason": b.reason, "raw": b.raw} for b in self.bad],
        }


@dataclass(frozen=True)
class _Row:
    """A valid row with its position in the file."""

    doc: dict[str, Any]
    raw: dict[str, Any]
    start: int
    end: int
    line: int


class _LineFeed:
    """Iterator of decoded physical lines that tracks the byte offset.

    ``csv.reader`` pulls lines lazily and never reads ahead, so ``pos`` is
    the offset just after the last record it returned.
    """

    def __init__(self, fh: BinaryIO, encoding: str, pos: int = 0) -> None:
        self._fh = fh
        self._encoding = encoding
        self.pos = pos
        self.last = ""
        # A UTF-8 byte order mark opens the file; it is not data.
        self._bom = pos == 0 and encoding.lower().replace("_", "-") in ("utf-8", "utf8")

    def __iter__(self) -> _LineFeed:
        return self

    def __next__(self) -> str:
        raw = self._fh.readline()
        if not raw:
            raise StopIteration
        self.pos += len(raw)
        try:
            if self._bom:
                self._bom = False
                raw = raw.removeprefix(codecs.BOM_UTF8)
            self.last = raw.decode(self._encoding)
        except UnicodeDecodeError as e:
            raise DataSourceError(
                f"Cannot decode CSV with encoding {self._encoding!r}: {e}", source="fast_csv"
            ) from e
        return self.last


def _is_line_safe(encoding: str) -> bool:
    """Whether a newline is exactly one byte in ``encoding`` (offsets are exact).

    A BOM (``utf-8-sig``) is ignored; UTF-16 and UTF-32 fail the test.
    """
    try:
        plain, with_nl = "a".encode(encoding), "a\n".encode(encoding)
    except LookupError:
        return False
    return len(with_nl) - len(plain) == 1 and with_nl.endswith(b"\n")


def delimiter_for_path(path: str, delimiter: str | None = None) -> str:
    """Choose the delimiter of a file.

    An explicit ``delimiter`` other than the historical default ``","`` is
    kept (``"auto"`` too). Otherwise a ``.tsv`` or ``.tab`` extension means
    tab, and anything else a comma.

    Args:
        path: File path.
        delimiter: Delimiter given by the user, or ``None``.

    Returns:
        The delimiter to use.
    """
    if delimiter not in (None, ","):
        return delimiter  # type: ignore[return-value]
    if os.path.splitext(path)[1].lower() in (".tsv", ".tab"):
        return "\t"
    return delimiter or _DEFAULT_DELIMITER


def _split_counts(lines: list[str], delimiter: str, quotechar: str) -> list[int]:
    """Number of fields of each line when split with ``delimiter``."""
    try:
        return [len(r) for r in csv.reader(lines, delimiter=delimiter, quotechar=quotechar) if r]
    except csv.Error:
        return []


def _consistency(lines: list[str], delimiter: str, quotechar: str) -> tuple[float, int]:
    """Score a candidate: share of lines with the most common field count, and that count."""
    counts = _split_counts(lines, delimiter, quotechar)
    if not counts:
        return 0.0, 0
    common, n = collections.Counter(counts).most_common(1)[0]
    return (n / len(counts), common) if common > 1 else (0.0, common)


def detect_delimiter(sample: str, quotechar: str = '"') -> tuple[str, str]:
    """Detect the delimiter of a text sample.

    Tries ``csv.Sniffer`` among ``, ; tab |`` and accepts its answer when the
    sample splits into a consistent number of columns; otherwise picks the
    candidate with the most consistent column count. When no candidate gives
    two or more consistent columns, falls back to a comma.

    Args:
        sample: The first lines of the file.
        quotechar: Quote character.

    Returns:
        ``(delimiter, method)`` where ``method`` is ``"sniffer"``,
        ``"consistency"`` or ``"fallback"``.
    """
    lines = sample.lstrip("\ufeff").splitlines(keepends=True)[:_DETECT_LINES]
    lines = [ln for ln in lines if ln.strip()]
    if not lines:
        return _DEFAULT_DELIMITER, "fallback"
    try:
        guess = csv.Sniffer().sniff("".join(lines), delimiters="".join(_CANDIDATES)).delimiter
    except csv.Error:
        guess = None
    scores = {d: _consistency(lines, d, quotechar) for d in _CANDIDATES}
    if guess in _CANDIDATES:
        score, cols = scores[guess]
        rivals = [d for d, sc in scores.items() if d != guess and sc == (score, cols)]
        if cols > 1 and score >= 0.8 and not rivals:
            return guess, "sniffer"
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, (score, cols)), runner_up = ranked[0], ranked[1][1]
    if cols > 1 and score >= 0.8 and runner_up != (score, cols):
        return best, "consistency"
    return _DEFAULT_DELIMITER, "fallback"


def _as_naive(dt: datetime) -> datetime:
    """Return a naive UTC datetime so aware and naive values compare."""
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


#: A code rather than a number: ``01000``.
_LEADING_ZERO = re.compile(r"\s*0\d+\s*\Z")


class FastCSVSource:
    """High-performance CSV data source using csv.reader.

    Uses a pre-compiled column index-to-field-name mapping to avoid
    per-row dictionary creation overhead. Significantly faster than
    CSVSource for large files.

    Example::

        source = FastCSVSource("data.csv")
        for batch in source.stream_batches(batch_size=5000):
            writer.add_batch(batch)

        # Resumable scan, checkpoint saved every 1000 documents
        store = FileCheckpointStore(".checkpoints")
        for doc in source.scan_from(store=store, key="articles"):
            ...

    Args:
        path: Filesystem path to the CSV file.
        delimiter: Column delimiter: one character, or ``"auto"`` to detect
            ``,`` ``;`` tab or ``|`` from the first lines (see
            :meth:`delimiter_info`). Default: a comma, or tab for a ``.tsv``
            or ``.tab`` file.
        encoding: File encoding (default ``"utf-8"``), or ``"auto"`` to detect
            UTF-8, UTF-16 and Windows-1252.
        incremental_field: Optional field name for incremental syncs.
        id_field: Optional field name that uniquely identifies a
            document.
        sample_size: Number of rows to sample during schema
            discovery.
        overrides: Field name -> Whoosh field type; wins over inference.
            Overridden columns are not converted.
        exclude: Field names dropped from the schema.
        options: Header, quoting, null, date and invalid-line options.
            The defaults keep the historical behaviour.
    """

    def __init__(
        self,
        path: str,
        delimiter: str | None = None,
        encoding: str = _DEFAULT_ENCODING,
        incremental_field: str | None = None,
        id_field: str | None = None,
        sample_size: int = 5,
        overrides: Mapping[str, Any] | None = None,
        exclude: Iterable[str] | None = None,
        options: CSVOptions | None = None,
    ) -> None:
        self.path = path
        delimiter = delimiter_for_path(path, delimiter)
        if delimiter != "auto" and len(delimiter) != 1:
            raise ConnectorConfigError(
                f"delimiter must be one character or 'auto', got {delimiter!r}",
                source="csv",
                field="delimiter",
            )
        self.delimiter = delimiter
        self._detected: tuple[tuple[int, int], str, str] | None = None
        self.encoding = resolve_encoding(path, encoding)
        self.incremental_field = incremental_field
        self.id_field = id_field
        self.sample_size = sample_size
        self.overrides: dict[str, Any] = dict(overrides or {})
        self.exclude: tuple[str, ...] = tuple(exclude or ())
        self.options = options or CSVOptions()
        self._schema: Schema | None = None
        self._types: dict[str, str] | None = None
        self._report = BadLineReport()
        self._index: dict[str, int] | None = None
        self._index_key: tuple[int, int] | None = None
        self._duplicates: list[str] = []
        self.checkpoint: Checkpoint | None = None

    @property
    def name(self) -> str:
        """Return the data source name.

        Returns:
            A string in the form ``fast_csv:<path>``.
        """
        return f"fast_csv:{self.path}"

    def health_check(self) -> bool:
        """Return True if the CSV file exists and is readable.

        Returns:
            ``True`` if the file is readable, ``False`` otherwise.
        """
        return os.path.isfile(self.path) and os.access(self.path, os.R_OK)

    def capabilities(self) -> frozenset[Capability]:
        """Return the capabilities of this source.

        ``INCREMENTAL`` needs an ``incremental_field``; ``CHECKPOINT`` and
        ``GET_BY_ID`` need an encoding where a newline is one byte (every
        ASCII-compatible one).

        Returns:
            The derived capabilities, adjusted to the configuration.
        """
        caps = set(derive_capabilities(self))
        if not self.incremental_field:
            caps.discard(Capability.INCREMENTAL)
        if not _is_line_safe(self.encoding):
            caps.discard(Capability.CHECKPOINT)
            caps.discard(Capability.GET_BY_ID)
        return frozenset(caps)

    # ------------------------------------------------------------------ validation

    def validate(self) -> ValidationReport:
        """Check the file, its encoding, its header and the id/incremental fields.

        Reads only the header row.

        Returns:
            The :class:`ValidationReport`; it never raises.
        """
        report = ValidationReport(self.name)
        if not check_file(report, self.path, "path"):
            return report
        try:
            # Decoding the first block catches a wrong encoding beyond the header.
            with self._open_file() as fh:
                codecs.getincrementaldecoder(self.encoding)().decode(fh.read(65536), final=False)
            names = self._header_names()
        except (OSError, LookupError, UnicodeDecodeError, DataSourceError, csv.Error) as e:
            report.add("readable", False, f"Cannot read CSV header: {e}", field="encoding")
            return report
        if not report.add("header", bool(names), "CSV file has no header row", field="path"):
            return report
        if len(set(names)) != len(names):
            report.add("unique_columns", False, "Duplicate column names", level="warning")
        check_fields(report, names, id_field=self.id_field, incremental=self.incremental_field)
        return report

    # ------------------------------------------------------------------ low level

    def _require_file(self) -> None:
        """Raise if the file is missing or unreadable."""
        if not self.health_check():
            raise DataSourceError(
                f"CSV file not found or not readable: {self.path}",
                source="fast_csv",
            )

    def _open_file(self) -> BinaryIO:
        """Open the CSV file for binary reading.

        Returns:
            An open file handle.

        Raises:
            DataSourceError: If the file cannot be opened.
        """
        try:
            return open(self.path, "rb")
        except OSError as e:
            raise DataSourceError(
                f"Cannot open CSV file: {e}",
                source="fast_csv",
            ) from e

    def _resolved_delimiter(self) -> str:
        """The delimiter in use: the configured one, or the detected one for ``auto``."""
        if self.delimiter != "auto":
            return self.delimiter
        self._require_file()
        stat = os.stat(self.path)
        sig = (stat.st_size, stat.st_mtime_ns)
        if self._detected is None or self._detected[0] != sig:
            with self._open_file() as fh:
                chunk = fh.read(_DETECT_BYTES)
            try:
                text = codecs.getincrementaldecoder(self.encoding)(errors="replace").decode(
                    chunk, final=False
                )
            except LookupError as e:
                raise DataSourceError(f"Unknown encoding: {e}", source="fast_csv") from e
            if len(chunk) == _DETECT_BYTES:  # the last line is cut
                text = text[: text.rfind("\n") + 1] or text
            found, method = detect_delimiter(text, self.options.quotechar)
            self._detected = (sig, found, method)
        return self._detected[1]

    def delimiter_info(self) -> dict[str, Any]:
        """Describe the delimiter in use, so a user can check and correct it.

        Returns:
            ``configured`` (as given), ``delimiter`` (in use), ``method``
            (``"configured"``, ``"sniffer"``, ``"consistency"`` or
            ``"fallback"``) and ``ambiguous``, true when detection found no
            consistent delimiter and fell back to a comma.

        Raises:
            DataSourceError: If the file is unreadable (``"auto"`` only).
        """
        used = self._resolved_delimiter()
        method = (
            "configured"
            if self.delimiter != "auto" or self._detected is None
            else self._detected[2]
        )
        return {
            "configured": self.delimiter,
            "delimiter": used,
            "method": method,
            "ambiguous": method == "fallback",
        }

    def _decimal(self) -> str:
        """The decimal mark in use (``auto`` follows the delimiter)."""
        mark = self.options.decimal_separator
        if mark == "auto":
            return "," if self._resolved_delimiter() == ";" else "."
        return mark

    def _number(self, text: str) -> str | None:
        """Normalize a numeric cell to Python syntax, or ``None`` if it is not one."""
        text = text.strip()
        if self._decimal() == ",":
            if "." in text:
                return None
            return (
                text.replace(",", ".", 1)
                if text.count(",") == 1
                else (None if "," in text else text)
            )
        return text

    def _reader(self, feed: Iterable[str]) -> Any:
        """Return a strict ``csv.reader`` configured from the options."""
        return csv.reader(
            feed,
            delimiter=self._resolved_delimiter(),
            quotechar=self.options.quotechar,
            escapechar=self.options.escapechar,
            strict=self.options.on_bad_line != "lenient",
        )

    def _require_offsets(self) -> None:
        """Raise unless byte offsets are exact for the encoding."""
        if not _is_line_safe(self.encoding):
            raise DataSourceError(
                f"Checkpoints and get() need an ASCII-compatible encoding, not {self.encoding!r}",
                source="fast_csv",
            )

    def _text_feed(self) -> Iterator[str]:
        """Lines of a file whose encoding cannot be split on bytes (UTF-16...)."""
        try:
            with open(self.path, newline="", encoding=self.encoding) as f:
                yield from f
        except (OSError, UnicodeDecodeError, LookupError) as e:
            raise DataSourceError(f"Cannot read CSV file: {e}", source="fast_csv") from e

    @staticmethod
    def _next_row(reader: Any) -> list[str] | None:
        """Next non-blank record of ``reader``, or ``None`` at the end."""
        for row in reader:
            if row:
                return row
        return None

    def _header_names(self) -> list[str]:
        """Return the sanitized column names (generated without a header)."""
        self._require_file()
        try:
            if _is_line_safe(self.encoding):
                with self._open_file() as fh:
                    first = self._next_row(self._reader(_LineFeed(fh, self.encoding)))
            else:
                first = self._next_row(self._reader(self._text_feed()))
        except csv.Error as e:
            raise DataSourceError(f"Cannot parse CSV header: {e}", source="fast_csv") from e
        if first is None:
            return []
        if not self.options.has_header:
            return [f"column_{i + 1}" for i in range(len(first))]
        return [_sanitize_field_name(h) for h in first]

    @staticmethod
    def _extra_names(names: list[str], count: int) -> list[str]:
        """Names ``extra_1``, ``extra_2``... for cells beyond the header.

        No leading underscore: Whoosh rejects field names that start with one.

        A name already used by a header column is skipped, so an extra cell
        never overwrites a real column.
        """
        taken = set(names)
        out: list[str] = []
        n = 1
        while len(out) < count:
            candidate = f"extra_{n}"
            n += 1
            if candidate not in taken:
                out.append(candidate)
        return out

    def _bad(self, line: int, reason: str, raw: str, quiet: bool) -> None:
        """Apply the ``on_bad_line`` policy to an invalid row."""
        if quiet:
            return
        mode = self.options.on_bad_line
        if mode == "error":
            raise DataSourceError(f"Invalid CSV line {line}: {reason}", source="fast_csv")
        self._report.bad_count += 1
        if mode in ("report", "lenient") and len(self._report.bad) < _MAX_REPORTED:
            self._report.bad.append(BadLine(line, reason, raw.rstrip("\r\n")[:200]))

    def _rows(
        self, offset: int = 0, line: int = 0, *, quiet: bool = False, convert: bool = True
    ) -> Iterator[_Row]:
        """Yield the valid data rows with their position.

        Args:
            offset: Byte offset to resume at (0: start of the data).
            line: Line number reached at ``offset``.
            quiet: Skip invalid rows silently and leave the report alone
                (used for sampling, counting and indexing).
            convert: Apply type conversion to ``doc`` (``raw`` never is).

        Yields:
            One :class:`_Row` per valid row.
        """
        names = self._header_names()
        if not names:
            return
        width = len(names)
        types = self._column_types() if convert and self.options.infer_types else {}
        fh = self._open_file() if _is_line_safe(self.encoding) else None
        try:
            base = 0
            feed: Any
            if fh is not None:
                feed = _LineFeed(fh, self.encoding)
                if offset:
                    fh.seek(offset)
                    feed.pos = offset
                    base = line
            else:
                feed = self._text_feed()
            reader = self._reader(feed)
            if self.options.has_header and not offset:
                self._next_row(reader)  # the header record
            nulls = self.options.null_values
            while True:
                start = feed.pos if fh is not None else 0
                last = getattr(feed, "last", "")
                try:
                    row = next(reader)
                except StopIteration:
                    return
                except csv.Error as e:
                    if not quiet:
                        self._report.rows_read += 1
                    self._bad(base + reader.line_num, f"cannot parse: {e}", last, quiet)
                    continue
                if not row:
                    continue
                if not quiet:
                    self._report.rows_read += 1
                ln = base + reader.line_num
                last = getattr(feed, "last", "")
                if len(row) != width:
                    self._bad(ln, f"expected {width} fields, got {len(row)}", last, quiet)
                    if self.options.on_bad_line != "lenient":
                        continue
                # The header defines the columns. zip() stops at the shorter
                # side, so a short row only has the cells present; the cells
                # of a long row (lenient mode) become extra_N fields.
                raw: dict[str, Any] = {
                    n: (None if v in nulls else v) for n, v in zip(names, row, strict=False)
                }
                if len(row) > width:
                    for n, v in zip(
                        self._extra_names(names, len(row) - width), row[width:], strict=True
                    ):
                        raw[n] = None if v in nulls else v
                doc = raw
                if types:
                    try:
                        doc = self._convert(raw, types)
                    except ValueError as e:
                        self._bad(ln, str(e), last, quiet)
                        continue
                yield _Row(doc, raw, start, feed.pos if fh is not None else 0, ln)
        finally:
            if fh is not None:
                fh.close()

    # ------------------------------------------------------------------ types

    def _sample_limit(self) -> int:
        """Rows sampled for discovery."""
        return self.options.discovery_sample_size or self.sample_size

    def _sample(self) -> list[dict[str, Any]]:
        """Return the raw (unconverted) documents of the discovery sample."""
        out: list[dict[str, Any]] = []
        limit = self._sample_limit()
        for row in self._rows(quiet=True, convert=False):
            out.append(row.raw)
            if len(out) >= limit:
                break
        return out

    def _parse_time(self, text: str) -> tuple[datetime, bool]:
        """Parse a date or datetime cell.

        Returns:
            ``(value, has_time)``; a date-only cell gives midnight.

        Raises:
            ValueError: If the text is not a date in the expected format.
        """
        fmt = self.options.date_format
        if fmt:
            return datetime.strptime(text, fmt), bool(_TIME_DIRECTIVES.search(fmt))
        if _ISO_DATE.match(text):
            return datetime.fromisoformat(text), False
        if len(text) > 10 and text[4:5] == "-":
            return datetime.fromisoformat(text), True
        raise ValueError(f"not a date: {text!r}")

    def _kinds_of(self, text: str) -> set[str]:
        """Kinds a non-empty cell can be read as."""
        if text.lower() in ("true", "false"):
            return {"bool"}
        number = self._number(text)
        if number is not None:
            if _INT.match(number):
                return {"int", "float"}
            if _FLOAT.match(number):
                return {"float"}
        try:
            _, has_time = self._parse_time(text)
        except ValueError:
            return set()
        return {"datetime"} if has_time else {"date", "datetime"}

    def _infer_kinds(self, docs: list[dict[str, Any]]) -> dict[str, str]:
        """Infer the kind of each column from sample documents.

        Returns:
            Column name -> ``bool``, ``int``, ``float``, ``date``,
            ``datetime`` or ``str``. A column without any value is ``str``.
            The kind that reads the most values wins, if it leaves out no
            more than ``type_tolerance`` of them. One value with a leading
            zero (``01000``) is enough to make the column text, whatever the
            tolerance: it is a code, and a number would lose the zero.
        """
        codes: set[str] = set()
        matches: dict[str, dict[str, int]] = {}
        seen: dict[str, int] = {}
        for doc in docs:
            for name, value in doc.items():
                counts = matches.setdefault(name, {})
                if value is None or value == "":
                    continue
                seen[name] = seen.get(name, 0) + 1
                if _LEADING_ZERO.match(value):
                    codes.add(name)
                for kind in self._kinds_of(value):
                    counts[kind] = counts.get(kind, 0) + 1
        kinds = {}
        for name, counts in matches.items():
            # max() keeps the first of equals: the most precise kind.
            best = max(_KIND_ORDER, key=lambda kind: counts.get(kind, 0))
            needed = seen.get(name, 0) * (1 - self.options.type_tolerance)
            if name in codes and best in ("int", "float"):
                best = "str"
            kinds[name] = best if counts.get(best, 0) >= max(needed, 1) else "str"
        return kinds

    def _column_types(self) -> dict[str, str]:
        """Return the converted columns (kind other than str, not overridden), cached."""
        if self._types is None:
            kinds = self._infer_kinds(self._sample())
            self._types = {
                n: k
                for n, k in kinds.items()
                if k != "str" and n not in self.overrides and n not in self.exclude
            }
        return self._types

    def _convert(self, raw: dict[str, Any], types: dict[str, str]) -> dict[str, Any]:
        """Convert the typed columns of a row.

        Raises:
            ValueError: If a value does not fit its column type, unless
                ``on_bad_value="keep"``.
        """
        doc = dict(raw)
        for name, kind in types.items():
            value = doc.get(name)
            if value is None:
                continue
            if value == "":
                doc[name] = None
                continue
            try:
                if kind == "bool":
                    if value.lower() not in ("true", "false"):
                        raise ValueError(value)
                    doc[name] = value.lower() == "true"
                elif kind == "int":
                    if self.options.on_bad_value == "keep" and _LEADING_ZERO.match(value):
                        continue  # a code found after the sample: keep its zero
                    doc[name] = int(self._number(value) or value)
                elif kind == "float":
                    doc[name] = float(self._number(value) or value)
                else:
                    doc[name] = self._parse_time(value)[0]
            except ValueError as e:
                if self.options.on_bad_value == "keep":
                    continue  # the text stays
                raise ValueError(f"column {name!r}: cannot read {value!r} as {kind}") from e
        return doc

    def column_types(self) -> dict[str, str]:
        """Return the discovered kind of every column.

        Returns:
            Column name -> ``bool``, ``int``, ``float``, ``date``,
            ``datetime`` or ``str``, from the discovery sample.

        Raises:
            DataSourceError: If the file is not found or not readable.
        """
        self._require_file()
        return self._infer_kinds(self._sample())

    # ------------------------------------------------------------------ schema

    def discover_schema(self) -> Schema:
        """Discover schema from CSV header and sample rows.

        Reads the header row and up to ``sample_size`` data rows (or
        ``options.discovery_sample_size``), then uses
        :class:`SchemaDiscovery` to infer field types. Cells beyond the header
        in a long row (``on_bad_line="lenient"``) appear as ``extra_N`` text
        fields when the sample contains such rows. With
        ``options.infer_types``, bool, int, float, date and datetime columns
        get ``BOOLEAN``, ``NUMERIC`` and ``DATETIME`` fields.

        Returns:
            A Whoosh :class:`~whoosh.fields.Schema` derived from the
            sample data.

        Raises:
            DataSourceError: If the file is not found or not readable.
        """
        self._require_file()
        if not self._header_names():
            return Schema()
        samples = self._sample()
        schema = SchemaDiscovery.from_sample(samples, sample_size=self._sample_limit())
        if self.options.infer_types:
            fields_: dict[str, Any] = dict(schema.items())
            for name, kind in self._infer_kinds(samples).items():
                if kind == "bool":
                    fields_[name] = BOOLEAN(stored=True)
                elif kind == "int":
                    fields_[name] = NUMERIC(numtype=int, stored=True)
                elif kind == "float":
                    fields_[name] = NUMERIC(numtype=_FLOAT_TYPE, stored=True)
                elif kind in ("date", "datetime"):
                    fields_[name] = DATETIME(stored=True)
            schema = Schema(**fields_)
        self._schema = SchemaDiscovery.apply_contract(schema, self.overrides, self.exclude)
        return self._schema

    # ------------------------------------------------------------------ scans

    def bad_line_report(self) -> BadLineReport:
        """Return the invalid rows met by the last scan.

        Returns:
            The report of the last ``iter_documents``, ``stream_batches``,
            ``scan_from`` or ``iter_changes`` run. Rows are only listed
            with ``on_bad_line="report"`` or ``"lenient"``; ``"skip"`` only counts them.
        """
        return self._report

    def iter_documents(self) -> Iterator[Document]:
        """Yield documents from the CSV file.

        Yields:
            Document dictionaries, one per valid data row.

        Raises:
            DataSourceError: If the file is not found or not readable, or a
                row is invalid with ``on_bad_line="error"``.
        """
        self._require_file()
        self._report = BadLineReport()
        for row in self._rows():
            yield row.doc

    def stream_batches(self, batch_size: int = 1000) -> Iterator[list[dict[str, Any]]]:
        """Yield documents from the CSV file in batches.

        Args:
            batch_size: Maximum number of documents per batch.

        Yields:
            Lists of document dictionaries, each list containing at
            most ``batch_size`` items.

        Raises:
            DataSourceError: If the file is not found or not readable.
        """
        self._require_file()
        self._report = BadLineReport()
        batch: list[dict[str, Any]] = []
        for row in self._rows():
            batch.append(row.doc)
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    def _fingerprint(self) -> str:
        """Hash of the first line, to detect a replaced file (appends keep it)."""
        with self._open_file() as fh:
            return hashlib.sha1(fh.readline(_HEAD_BYTES), usedforsecurity=False).hexdigest()

    def _check_resume(self, cp: Checkpoint) -> None:
        """Refuse a checkpoint that does not belong to the current file."""
        head = cp.extra.get("head")
        if cp.offset > os.path.getsize(self.path) or (head and head != self._fingerprint()):
            raise DataSourceError(
                f"Checkpoint does not match {self.path!r} (file replaced or truncated)",
                source="fast_csv",
            )

    def scan_from(
        self,
        checkpoint: Checkpoint | None = None,
        *,
        store: CheckpointStore | None = None,
        key: str | None = None,
        save_every: int = 1000,
    ) -> Iterator[Document]:
        """Yield documents, resuming after a checkpoint.

        :attr:`checkpoint` describes the position after the last document
        the caller has finished with, that is, the one before the document
        currently being handled: it moves when the caller asks for the next
        one. A crash while handling a document therefore delivers it again
        (at-least-once). With a ``store`` the checkpoint is saved every
        ``save_every`` documents and when the generator ends or is closed;
        use ``save_every=1`` to save after each one.

        Args:
            checkpoint: Position to resume at; defaults to the one loaded
                from ``store`` under ``key``, else the start of the file.
            store: Where to save progress.
            key: Store key; defaults to the source name.
            save_every: Documents between two saves.

        Yields:
            Documents after the checkpoint.

        Raises:
            DataSourceError: If the file is unreadable, the encoding does
                not allow byte offsets, or the checkpoint does not match
                the file.
        """
        self._require_file()
        self._require_offsets()
        key = key or self.name
        if checkpoint is None and store is not None:
            checkpoint = store.load(key)
        if checkpoint is not None:
            self._check_resume(checkpoint)
        self._report = BadLineReport()
        head = self._fingerprint()
        current = checkpoint or Checkpoint()
        self.checkpoint = current
        pending = 0
        try:
            for row in self._rows(current.offset, current.line):
                yield row.doc
                self.checkpoint = Checkpoint(
                    row.end, row.line, current.cursor, current.tie_break, {"head": head}
                )
                pending += 1
                if store is not None and pending >= save_every:
                    store.save(key, self.checkpoint)
                    pending = 0
        finally:
            if store is not None and pending and self.checkpoint is not None:
                store.save(key, self.checkpoint)

    def _cursor_key(self, value: Any) -> tuple[str, Any]:
        """Comparable form of an incremental value (number, date or text)."""
        if isinstance(value, datetime):
            return ("d", _as_naive(value))
        if isinstance(value, date):
            return ("d", datetime(value.year, value.month, value.day))
        if isinstance(value, int | float) and not isinstance(value, bool):
            return ("n", float(value))
        text = str(value).strip()
        number = self._number(text)
        if number is not None and (_INT.match(number) or _FLOAT.match(number)):
            return ("n", float(number))
        try:
            return ("d", _as_naive(self._parse_time(text)[0]))
        except ValueError:
            return ("s", text)

    def iter_changes(
        self,
        since: Any,
        *,
        store: CheckpointStore | None = None,
        key: str | None = None,
    ) -> Iterator[Document]:
        """Yield documents whose incremental value is after ``since``.

        The file is read in full; rows need not be sorted. Equal values are
        ordered by line, so records sharing the last timestamp of a previous
        run are neither lost nor repeated. Deletions are not detected: a CSV
        file only shows what it contains.

        :attr:`checkpoint` holds, once the generator is exhausted, the
        highest ``(value, line)`` seen; pass it (or ``(value, line)``) as
        ``since`` next time.

        Args:
            since: ``None`` for everything; a scalar (number, date, string)
                for values strictly after it; a ``(value, line)`` tuple or a
                :class:`Checkpoint` for rows strictly after that position.
            store: Where to save the checkpoint at the end.
            key: Store key; defaults to the source name.

        Yields:
            Changed documents, in file order. Nothing if no
            ``incremental_field`` is set.

        Raises:
            DataSourceError: If the file is unreadable or the incremental
                field is not a column.
        """
        field_name = self.incremental_field
        if not field_name:
            logger.warning("FastCSVSource.iter_changes needs an incremental_field")
            return
        self._require_file()
        if field_name not in self._header_names():
            raise DataSourceError(
                f"incremental_field {field_name!r} is not a column of the CSV file",
                source="fast_csv",
            )
        self._report = BadLineReport()
        if isinstance(since, Checkpoint):
            since = None if since.cursor is None else (since.cursor, since.tie_break or 0)
        floor: tuple[tuple[str, Any], int] | None = None
        scalar = False
        best_raw: Any = None
        if isinstance(since, tuple):
            floor = (self._cursor_key(since[0]), int(since[1]))
            best_raw = since[0]
        elif since is not None:
            floor, scalar, best_raw = (self._cursor_key(since), 0), True, since
        best = floor
        types = self._column_types() if self.options.infer_types else {}
        for row in self._rows(convert=False):
            raw_value = row.raw.get(field_name)
            if raw_value is None or raw_value == "":
                continue
            pos = (self._cursor_key(raw_value), row.line)
            if floor is not None and (pos[0] <= floor[0] if scalar else pos <= floor):
                continue
            try:
                doc = self._convert(row.raw, types) if types else row.raw
            except ValueError as e:
                self._bad(row.line, str(e), "", False)
                continue
            if best is None or pos > best:
                best, best_raw = pos, raw_value
            yield doc
        if best is not None:
            cursor = best_raw.isoformat() if isinstance(best_raw, date) else best_raw
            self.checkpoint = Checkpoint(cursor=cursor, tie_break=best[1])
            if store is not None:
                store.save(key or self.name, self.checkpoint)

    # ------------------------------------------------------------------ lookup

    def _ensure_index(self) -> dict[str, int]:
        """Build (or rebuild after a file change) the id -> byte offset index."""
        self._require_file()
        self._require_offsets()
        stat = os.stat(self.path)
        sig = (stat.st_size, stat.st_mtime_ns)
        if self._index is not None and self._index_key == sig:
            return self._index
        index: dict[str, int] = {}
        duplicates: list[str] = []
        for row in self._rows(quiet=True, convert=False):
            value = row.raw.get(self.id_field) if self.id_field else None
            if value is None or value == "":
                continue
            ident = str(value)
            if ident not in index:
                index[ident] = row.start
            elif len(duplicates) < _MAX_REPORTED:
                duplicates.append(ident)
        self._index, self._index_key, self._duplicates = index, sig, duplicates
        return index

    def duplicate_ids(self) -> list[str]:
        """Return ids met more than once while indexing (first 1000).

        ``get`` returns the first row of a duplicated id.

        Returns:
            The duplicated ids; builds the index if needed.

        Raises:
            DataSourceError: If ``id_field`` is not set.
        """
        if not self.id_field:
            raise DataSourceError("duplicate_ids() requires id_field to be set", source=self.name)
        self._ensure_index()
        return list(self._duplicates)

    def get(self, doc_id: Any) -> Document | None:
        """Return the document whose ``id_field`` equals ``doc_id``.

        The first call reads the file once to build an id-to-offset index
        (rebuilt if the file changes); later calls seek straight to the row.

        Args:
            doc_id: Identifier value (compared as a string).

        Returns:
            The document, or ``None`` if there is none. For a duplicated id,
            the first row.

        Raises:
            DataSourceError: If ``id_field`` is not set.
        """
        if not self.id_field:
            raise DataSourceError("get() requires id_field to be set", source=self.name)
        offset = self._ensure_index().get(str(doc_id))
        if offset is None:
            return None
        # A header-less file has its first row at offset 0, which _rows reads
        # as "start of the data", so the lookup stays correct for both.
        for row in self._rows(offset, 0, quiet=True):
            return row.doc
        return None

    def document_count(self) -> int:
        """Return total row count in the CSV file.

        Returns:
            The number of valid data rows (header and blank lines excluded).

        Raises:
            DataSourceError: If the file is not found or not readable.
        """
        self._require_file()
        return sum(1 for _ in self._rows(quiet=True, convert=False))

    def metadata(self) -> dict[str, Any]:
        """Return metadata about this CSV source.

        Returns:
            A dictionary with keys ``type``, ``path``,
            ``delimiter``, ``encoding``, ``incremental_field``, and
            ``id_field``.
        """
        return {
            "type": "fast_csv",
            "path": self.path,
            "delimiter": self._resolved_delimiter() if self.health_check() else self.delimiter,
            "delimiter_configured": self.delimiter,
            "delimiter_detected": self._resolved_delimiter()
            if self.delimiter == "auto" and self.health_check()
            else None,
            "decimal_separator": self.options.decimal_separator,
            "encoding": self.encoding,
            "incremental_field": self.incremental_field,
            "id_field": self.id_field,
        }
