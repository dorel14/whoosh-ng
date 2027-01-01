"""Search Studio evaluation: query sets, saved runs and exports.

Nothing here computes a metric: reports and paired comparisons come from
:mod:`whoosh_modern.evaluation`. This module reads query sets (uploaded or
from server paths under allowed roots), keeps runs as JSON under the Studio
data directory and renders them as JSON or CSV.
"""

from __future__ import annotations

import csv
import io
import json
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from whoosh_modern.evaluation import (
    METRICS,
    EvaluationReport,
    load_qrels,
    load_queries,
    paired_comparison,
)
from whoosh_ng_studio.query import QueryRequest

__all__ = [
    "MAX_UPLOAD",
    "EvalRun",
    "EvalSettings",
    "RunStore",
    "RunSummary",
    "export_csv",
    "export_json",
    "parse_qrels",
    "parse_queries",
    "resolve_eval_path",
    "strategy_to_dict",
]

#: Largest uploaded query or qrels file, in bytes.
MAX_UPLOAD = 20 * 1024 * 1024
_T = TypeVar("_T")
#: Run ids are file names built by :class:`RunStore`.
_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass(frozen=True)
class EvalSettings:
    """Where the evaluation page reads query sets and keeps runs.

    Attributes:
        eval_roots: Directories server-side query files may come from; with
            none, only uploads are offered.
        data_dir: Studio data directory; runs live in ``data_dir/evaluations``.
    """

    eval_roots: tuple[Path, ...] = ()
    data_dir: Path = Path(".whoosh-ng-studio")


def resolve_eval_path(raw: str, roots: Sequence[Path]) -> Path:
    """Return the file ``raw`` names, if it lies inside one of ``roots``.

    The path is resolved first (``..`` and symbolic links followed), so a
    link pointing out of a root is refused.

    Args:
        raw: Path typed by the user; a relative path is read against each root.
        roots: Allowed directories.

    Returns:
        The resolved path of an existing file.

    Raises:
        ValueError: If the path is empty, outside every root, or not a file.
    """
    if not raw.strip():
        raise ValueError("chemin vide")
    resolved_roots = [root.resolve() for root in roots]
    typed = Path(raw.strip())
    candidates = [typed] if typed.is_absolute() else [root / typed for root in resolved_roots]
    for candidate in candidates:
        path = candidate.resolve()
        if any(path.is_relative_to(root) for root in resolved_roots):
            if path.is_file():
                return path
            raise ValueError(f"fichier introuvable : {raw}")
    raise ValueError(f"chemin hors des dossiers autorisés : {raw}")


def _parse_upload(name: str, data: bytes, loader: Callable[[Path], _T]) -> _T:
    """Write ``data`` to a temporary file keeping ``name``'s suffix and load it."""
    if len(data) > MAX_UPLOAD:
        raise ValueError(f"fichier trop gros ({len(data)} octets, maximum {MAX_UPLOAD})")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{Path(name).suffix}"  # the suffix selects .jsonl
        path.write_bytes(data)
        return loader(path)


def parse_queries(name: str, data: bytes) -> dict[str, str]:
    """Parse an uploaded queries file (``.jsonl`` BEIR, or TSV).

    Raises:
        ValueError: If the file is too big or malformed.
    """
    return _parse_upload(name, data, load_queries)


def parse_qrels(name: str, data: bytes) -> dict[str, dict[str, float]]:
    """Parse an uploaded qrels file (TREC or BEIR).

    Raises:
        ValueError: If the file is too big or malformed.
    """
    return _parse_upload(name, data, load_qrels)


def strategy_to_dict(request: QueryRequest) -> dict[str, Any]:
    """Return the settings of a strategy as plain data (the text is left out)."""
    data = asdict(request)
    del data["text"]
    return data


@dataclass
class EvalRun:
    """One evaluation: the strategies, their reports and the queries measured.

    Attributes:
        index: Index name.
        k: Cutoff.
        strategies: Strategy name -> settings (see :func:`strategy_to_dict`).
        reports: Strategy name -> report.
        queries: Query id -> text, for the evaluated queries.
        created: ISO 8601 UTC time of the run.
        run_id: Saved run id (file stem), ``None`` while not saved.
    """

    index: str
    k: int
    strategies: dict[str, dict[str, Any]]
    reports: dict[str, EvaluationReport]
    queries: dict[str, str] = field(default_factory=dict)
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    run_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the run as plain data (for JSON)."""
        return {
            "version": 1,
            "created": self.created,
            "index": self.index,
            "k": self.k,
            "strategies": self.strategies,
            "queries": self.queries,
            "reports": {name: report.to_dict() for name, report in self.reports.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], run_id: str | None = None) -> EvalRun:
        """Rebuild a run from :meth:`to_dict` output.

        Raises:
            KeyError: If a required key is missing.
        """
        return cls(
            index=str(data["index"]),
            k=int(data["k"]),
            strategies={str(n): dict(s) for n, s in data["strategies"].items()},
            reports={str(n): EvaluationReport.from_dict(r) for n, r in data["reports"].items()},
            queries={str(i): str(t) for i, t in data.get("queries", {}).items()},
            created=str(data["created"]),
            run_id=run_id,
        )


@dataclass(frozen=True)
class RunSummary:
    """One line of the history.

    Attributes:
        run_id: Id to reopen or delete the run.
        created: ISO 8601 UTC time.
        index: Index name.
        ndcg: Strategy name -> mean nDCG.
    """

    run_id: str
    created: str
    index: str
    ndcg: dict[str, float]


class RunStore:
    """Saved runs: one JSON file each under ``<data_dir>/evaluations``.

    Every path is checked to stay inside that directory.

    Args:
        data_dir: Studio data directory.
    """

    def __init__(self, data_dir: str | Path) -> None:
        self.root = Path(data_dir) / "evaluations"

    def _path(self, run_id: str) -> Path:
        if not _RUN_ID.match(run_id):
            raise ValueError(f"identifiant de run invalide : {run_id!r}")
        root = self.root.resolve()
        path = (root / f"{run_id}.json").resolve()
        if path.parent != root:
            raise ValueError(f"identifiant de run invalide : {run_id!r}")
        return path

    def save(self, run: EvalRun) -> str:
        """Write ``run`` and return its id (``<timestamp>-<index>``)."""
        stamp = datetime.fromisoformat(run.created).strftime("%Y%m%dT%H%M%S")
        base = f"{stamp}-{re.sub(r'[^A-Za-z0-9._-]', '_', run.index)}"
        run_id, number = base, 1
        while self._path(run_id).exists():
            number += 1
            run_id = f"{base}-{number}"
        self.root.mkdir(parents=True, exist_ok=True)
        self._path(run_id).write_text(json.dumps(run.to_dict(), indent=1), encoding="utf-8")
        run.run_id = run_id
        return run_id

    def load(self, run_id: str) -> EvalRun:
        """Read run ``run_id``.

        Raises:
            ValueError: If the id is invalid or no such run is saved.
        """
        path = self._path(run_id)
        try:
            return EvalRun.from_dict(json.loads(path.read_text(encoding="utf-8")), run_id)
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
            raise ValueError(f"run illisible : {run_id} ({exc})") from None

    def delete(self, run_id: str) -> None:
        """Delete run ``run_id`` (no error when it is already gone)."""
        self._path(run_id).unlink(missing_ok=True)

    def history(self) -> list[RunSummary]:
        """Return the saved runs, newest first; unreadable files are skipped."""
        if not self.root.is_dir():
            return []
        runs = []
        for path in self.root.glob("*.json"):
            try:
                run = self.load(path.stem)
            except ValueError:
                continue
            runs.append(
                RunSummary(
                    path.stem,
                    run.created,
                    run.index,
                    {n: r.means["ndcg"] for n, r in run.reports.items()},
                )
            )
        return sorted(runs, key=lambda r: (r.created, r.run_id), reverse=True)


def comparisons(run: EvalRun) -> dict[str, dict[str, Any]]:
    """Return, per strategy after the first, its paired comparison with the first on each metric.

    Strategies sharing no query with the first are left out.
    """
    names = list(run.reports)
    found: dict[str, dict[str, Any]] = {}
    for other in names[1:]:
        try:
            found[other] = {
                metric: paired_comparison(
                    run.reports[names[0]], run.reports[other], metric
                ).to_dict()
                for metric in METRICS
            }
        except ValueError:
            continue
    return found


def export_json(run: EvalRun) -> str:
    """Render ``run`` as JSON: metadata, ``to_dict`` of each report and paired comparisons."""
    data = run.to_dict()
    data["baseline"] = next(iter(run.reports), None)
    data["comparisons"] = comparisons(run)
    return json.dumps(data, indent=1, ensure_ascii=False)


def export_csv(run: EvalRun) -> str:
    """Render ``run`` as CSV: one row per strategy and query, every metric."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["strategy", "query_id", "query", "latency_ms", *METRICS])
    for name, report in run.reports.items():
        for q in report.queries:
            writer.writerow(
                [name, q.query_id, run.queries.get(q.query_id, ""), q.latency_ms]
                + [q.metrics[m] for m in METRICS]
            )
    return out.getvalue()


def qrels_summary(
    queries: Mapping[str, str], qrels: Mapping[str, Mapping[str, float]]
) -> tuple[int, int, int]:
    """Count the queries, those with a relevant document, and those without judgments.

    Returns:
        ``(queries, judged, unjudged)``.
    """
    judged = sum(1 for q in queries if any(g > 0 for g in qrels.get(q, {}).values()))
    return len(queries), judged, len(queries) - judged


def qrels_doc_ids(qrels: Mapping[str, Mapping[str, float]], limit: int) -> list[str]:
    """Return at most ``limit`` distinct doc ids of ``qrels``, in file order."""
    seen: dict[str, None] = {}
    for grades in qrels.values():
        for doc in grades:
            if len(seen) >= limit:
                return list(seen)
            seen[doc] = None
    return list(seen)
