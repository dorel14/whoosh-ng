"""List the least-covered modules, skipping those touched by open PRs.

Usage: python cov_targets.py [N]  (default N=15). Reads the existing .coverage file.
"""

import json
import subprocess
import sys

top = int(sys.argv[1]) if len(sys.argv) > 1 else 15


def run(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True, encoding="utf-8").stdout


taken: set[str] = set()
prs = json.loads(run("gh", "pr", "list", "--state", "open", "--json", "number,files"))
for pr in prs:
    taken |= {f["path"] for f in pr.get("files") or []}

report = json.loads(run(sys.executable, "-m", "coverage", "json", "-q", "-o", "-"))
rows = []
for path, info in report["files"].items():
    path = path.replace("\\", "/")
    s = info["summary"]
    test_hint = path.split("/")[-1].removesuffix(".py")
    if path in taken or any(test_hint in t and t.startswith("tests/") for t in taken):
        continue
    rows.append((s["missing_lines"], s["percent_covered"], path))

rows.sort(reverse=True)
print(f"total={report['totals']['percent_covered']:.1f}%  excluded_by_open_PRs={len(taken)} files")
for miss, pct, path in rows[:top]:
    print(f"{miss:5d} miss  {pct:5.1f}%  {path}")
