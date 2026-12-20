"""Run the performance campaign under whoosh-NG and Whoosh 2.7, then compare.

Both packages are named ``whoosh``, so they must never share an interpreter.
This runner starts ``benchmark/perf_campaign.py`` in two separate processes:

* whoosh-NG: the given interpreter with ``PYTHONPATH=<repo>/src``;
* Whoosh 2.7.4: an isolated venv (created with ``uv`` if missing).

Runs happen one after the other (never in parallel) so they do not disturb
each other. The comparison (JSON + Markdown) checks that document counts and
hit counts agree between engines and lists any mismatch.

Usage::

    python benchmark/run_perf_campaign.py --sizes 20000,50000 --runs 5
    python benchmark/run_perf_campaign.py --compare-only NG.json W27.json
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_campaign import RESULT_MARKER  # noqa: E402  (single source of the marker)

REPO = Path(__file__).resolve().parent.parent
SCRIPT = Path(__file__).resolve().parent / "perf_campaign.py"
RESULTS = Path(__file__).resolve().parent / "results"


def _venv_python(venv: Path) -> Path:
    sub = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return venv / sub


def ensure_whoosh27_venv(venv: Path, python: str) -> Path:
    """Create ``venv`` with Whoosh 2.7.4 and psutil if it does not exist."""
    py = _venv_python(venv)
    if not py.exists():
        subprocess.run(["uv", "venv", str(venv), "--python", python], check=True)
        subprocess.run(
            ["uv", "pip", "install", "--python", str(py), "whoosh==2.7.4", "psutil"],
            check=True,
        )
    return py


def run_engine(
    python: Path, env_extra: dict[str, str], args: list[str], out_dir: Path, timeout: int
) -> Path:
    """Run the campaign script with ``python`` and return the JSON path."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.update(env_extra)
    cmd = [str(python), "-W", "ignore", str(SCRIPT), "--out-dir", str(out_dir), *args]
    print("RUN", " ".join(cmd), flush=True)
    # stderr (progress) is inherited so it streams to the console; stdout is captured.
    proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, text=True, timeout=timeout)
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        raise SystemExit(f"campaign failed with exit code {proc.returncode}")
    marker = RESULT_MARKER
    paths = [x[len(marker) :] for x in proc.stdout.splitlines() if x.startswith(marker)]
    if len(paths) != 1:
        raise SystemExit(f"expected one {marker!r} line from the campaign, got {len(paths)}")
    return Path(paths[0])


def _fmt(v: float, unit: str) -> str:
    if unit == "ms":
        return f"{v:.2f}"
    if unit == "docs/s":
        return f"{v:,.0f}"
    if unit == "s":
        return f"{v:.2f}"
    return f"{v:.1f}"


def _row(label: str, a: dict[str, Any], b: dict[str, Any], unit: str) -> dict[str, Any]:
    """One comparison row: median and min-max of each engine plus NG/2.7 ratio."""
    return {
        "label": label,
        "unit": unit,
        "ng": a,
        "w27": b,
        "ratio": a["median"] / b["median"] if b["median"] else None,
    }


def compare(ng: dict[str, Any], w27: dict[str, Any]) -> dict[str, Any]:
    """Build the comparison structure and the list of mismatches."""
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for n, a in ng["indexing"].items():
        b = w27["indexing"].get(n)
        if b is None:
            continue
        for mode in ("single_commit", "batched_commits"):
            ea, eb = a[mode], b[mode]
            if ea["doc_count"] != eb["doc_count"]:
                mismatches.append(
                    f"doc_count {n}/{mode}: ng={ea['doc_count']} 2.7={eb['doc_count']}"
                )
            rows.append(
                _row(f"Indexing {n} docs, {mode}", ea["docs_per_s"], eb["docs_per_s"], "docs/s")
            )
            rows.append(_row(f"Commit time {n} docs, {mode}", ea["commit_s"], eb["commit_s"], "s"))
            rows.append(_row(f"Optimize {n} docs, {mode}", ea["optimize_s"], eb["optimize_s"], "s"))
            for key, lab in (
                ("index_size_mb", "before optimize"),
                ("index_size_optimized_mb", "after optimize"),
            ):
                rows.append(
                    _row(
                        f"Index size {n} docs, {mode}, {lab}",
                        {"median": ea[key], "min": ea[key], "max": ea[key]},
                        {"median": eb[key], "min": eb[key], "max": eb[key]},
                        "MB",
                    )
                )
    sa, sb = ng["search"], w27["search"]
    for fam, la in sa["latency"].items():
        lb = sb["latency"][fam]
        for pct in ("p50_ms", "p95_ms", "p99_ms"):
            rows.append(_row(f"Search {fam} {pct[:3].upper()}", la[pct], lb[pct], "ms"))
        if sa["hits"][fam] != sb["hits"][fam]:
            bad = sum(x != y for x, y in zip(sa["hits"][fam], sb["hits"][fam], strict=False))
            mismatches.append(f"hit counts {fam}: {bad}/{len(sa['hits'][fam])} queries differ")
    for fam, ids in sa.get("top10_ids", {}).items():
        other = sb.get("top10_ids", {}).get(fam, [])
        same = sum(x == y for x, y in zip(ids, other, strict=False))
        rows.append(
            {
                "label": f"Top-10 identical, {fam}",
                "unit": "queries",
                "ng": {"median": same, "min": same, "max": same},
                "w27": {"median": len(ids), "min": len(ids), "max": len(ids)},
                "ratio": None,
            }
        )
    ra, rb = ng.get("peak_rss_probe"), w27.get("peak_rss_probe")
    if ra and rb and ra["peak_working_set_mb"] and rb["peak_working_set_mb"]:
        x, y = ra["peak_working_set_mb"], rb["peak_working_set_mb"]
        rows.append(
            _row(
                f"Peak working set, {ra['docs']} docs one commit",
                {"median": x, "min": x, "max": x},
                {"median": y, "min": y, "max": y},
                "MB",
            )
        )
    return {
        "date": datetime.date.today().isoformat(),
        "env_ng": ng["env"],
        "env_w27": w27["env"],
        "config": ng["config"],
        "rows": rows,
        "mismatches": mismatches,
        "ng_extras": ng.get("ng_extras"),
    }


def to_markdown(cmp: dict[str, Any]) -> str:
    """Render the comparison as a Markdown document."""
    e1, e2 = cmp["env_ng"], cmp["env_w27"]
    out = [f"# Performance campaign, whoosh-NG vs Whoosh 2.7 ({cmp['date']})", ""]
    out.append(
        f"- Machine: {e1['cpu']}, {e1['cpu_count']} threads, {e1['ram_gb']} GB RAM, {e1['os']}"
    )
    out.append(f"- Python: whoosh-NG {e1['python']}, Whoosh 2.7 {e2['python']}")
    out.append(f"- whoosh-NG: version {e1['whoosh_version']} (git {str(e1['git_commit'])[:10]})")
    out.append(f"- Whoosh: version {e2['whoosh_version']} (PyPI)")
    out.append(f"- Config: {json.dumps(cmp['config'])}")
    out.append("")
    out.append("Median over the runs, with min-max in brackets. Ratio is whoosh-NG / Whoosh 2.7.")
    out.append(
        "For throughput a ratio above 1 favours whoosh-NG; for times, latencies and sizes a ratio below 1 does."  # noqa: E501
    )
    out.append("")
    out.append("| Measure | Unit | whoosh-NG | Whoosh 2.7 | Ratio NG/2.7 |")
    out.append("|---|---|---|---|---|")
    for r in cmp["rows"]:
        u = r["unit"]
        a, b = r["ng"], r["w27"]
        sa = f"{_fmt(a['median'], u)} [{_fmt(a['min'], u)}-{_fmt(a['max'], u)}]"
        sb = f"{_fmt(b['median'], u)} [{_fmt(b['min'], u)}-{_fmt(b['max'], u)}]"
        ratio = "" if r["ratio"] is None else f"{r['ratio']:.2f}"
        out.append(f"| {r['label']} | {u} | {sa} | {sb} | {ratio} |")
    out.append("")
    out.append("## Consistency checks")
    out.append("")
    if cmp["mismatches"]:
        out.extend(f"- MISMATCH: {m}" for m in cmp["mismatches"])
    else:
        out.append("Document counts and hit counts are identical in both engines for every query.")
    ex = cmp.get("ng_extras")
    if ex:
        out += ["", "## whoosh-NG extras (no Whoosh 2.7 equivalent)", ""]
        b = ex["batch_index_writer_docs_per_s"]
        out.append(
            f"- BatchIndexWriter, {ex['docs']} docs: {b['median']:,.0f} docs/s [{b['min']:,.0f}-{b['max']:,.0f}]"  # noqa: E501
        )
        c = ex["analyzer_cache"]
        out.append(
            f"- Analyzer cache, {c['values']} short values: off {c['off_s']['median']:.3f} s, "
            f"on {c['on_s']['median']:.3f} s (x{c['speedup']}, hit rate {ex['analyzer_cache_hit_rate']})"  # noqa: E501
        )
        s = ex["stemming_cache"]
        out.append(
            f"- StemmingAnalyzer, {s['texts']} bodies: cache off {s['cache_off_s']['median']:.3f} s, "  # noqa: E501
            f"on {s['cache_on_s']['median']:.3f} s (x{s['speedup']})"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default="20000,50000")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--runs-large", type=int, default=3)
    ap.add_argument("--ng-python", default=sys.executable, help="interpreter with whoosh-NG deps")
    ap.add_argument(
        "--w27-venv", default=str(REPO / ".bench-whoosh27"), help="isolated Whoosh 2.7 venv"
    )
    ap.add_argument("--w27-base-python", default="3.12", help="Python for `uv venv`")
    ap.add_argument("--timeout", type=int, default=7200, help="per-engine timeout in seconds")
    ap.add_argument("--out-dir", default=str(RESULTS))
    ap.add_argument("--compare-only", nargs=2, metavar=("NG_JSON", "W27_JSON"))
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    if args.compare_only:
        ng_path, w27_path = (Path(p) for p in args.compare_only)
    else:
        common = [
            "--sizes",
            args.sizes,
            "--runs",
            str(args.runs),
            "--runs-large",
            str(args.runs_large),
        ]
        ng_path = run_engine(
            Path(args.ng_python), {"PYTHONPATH": str(REPO / "src")}, common, out_dir, args.timeout
        )
        py27 = ensure_whoosh27_venv(Path(args.w27_venv), args.w27_base_python)
        w27_path = run_engine(py27, {}, common, out_dir, args.timeout)
    ng = json.loads(ng_path.read_text(encoding="utf-8"))
    w27 = json.loads(w27_path.read_text(encoding="utf-8"))
    cmp = compare(ng, w27)
    date = cmp["date"]
    (out_dir / f"perf_campaign_compare_{date}.json").write_text(
        json.dumps(cmp, indent=2), encoding="utf-8", newline="\n"
    )
    md = out_dir / f"perf_campaign_compare_{date}.md"
    md.write_text(to_markdown(cmp), encoding="utf-8", newline="\n")
    print(f"wrote {md}")
    if cmp["mismatches"]:
        print("MISMATCHES:", *cmp["mismatches"], sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
