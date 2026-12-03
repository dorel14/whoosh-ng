"""Compare two pytest-benchmark JSON files and fail on median regressions.

Usage: ``python scripts/bench_compare.py BASE.json HEAD.json``.

Environment:
    BENCH_MAX_REGRESSION: allowed median slowdown as a fraction (default 0.25).
    GITHUB_STEP_SUMMARY: when set, the markdown table is appended to this file.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_MAX_REGRESSION = 0.25


def load_medians(path: str | Path) -> dict[str, float]:
    """Return ``{benchmark name: median seconds}`` from a pytest-benchmark JSON."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {b["fullname"]: float(b["stats"]["median"]) for b in data.get("benchmarks", [])}


def compare(base: dict[str, float], head: dict[str, float], max_regression: float) -> list[dict]:
    """Compare medians. Each row has name, base, head, change (fraction), status."""
    rows = []
    for name in sorted(set(base) | set(head)):
        b, h = base.get(name), head.get(name)
        if b is None:
            rows.append({"name": name, "base": None, "head": h, "change": None, "status": "new"})
        elif h is None:
            rows.append(
                {"name": name, "base": b, "head": None, "change": None, "status": "removed"}
            )
        elif b <= 0:
            rows.append({"name": name, "base": b, "head": h, "change": None, "status": "ok"})
        else:
            change = h / b - 1.0
            status = "REGRESSION" if change > max_regression else "ok"
            rows.append({"name": name, "base": b, "head": h, "change": change, "status": status})
    return rows


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value * 1000:.3f}"


def render_markdown(rows: list[dict], max_regression: float) -> str:
    """Render the comparison as a markdown table."""
    lines = [
        f"### Performance comparison (median, threshold +{max_regression:.0%})",
        "",
        "| Benchmark | Base (ms) | Head (ms) | Change | Status |",
        "|---|---:|---:|---:|---|",
    ]
    for r in rows:
        change = "-" if r["change"] is None else f"{r['change']:+.1%}"
        lines.append(
            f"| {r['name']} | {_ms(r['base'])} | {_ms(r['head'])} | {change} | {r['status']} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """CLI entry point. Return 1 when any benchmark regresses past the threshold."""
    if len(argv) != 3:
        print(__doc__)
        return 2
    max_regression = float(os.environ.get("BENCH_MAX_REGRESSION", DEFAULT_MAX_REGRESSION))
    rows = compare(load_medians(argv[1]), load_medians(argv[2]), max_regression)
    table = render_markdown(rows, max_regression)
    print(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(table)
    bad = [r["name"] for r in rows if r["status"] == "REGRESSION"]
    if bad:
        print(f"FAIL: {len(bad)} regression(s) above {max_regression:.0%}: {', '.join(bad)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
