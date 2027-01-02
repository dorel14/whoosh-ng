"""Remove worktrees and local branches already merged into origin/dev.

Dry run by default; pass --apply to delete. Only touches worktrees under ../whoosh-NG-wt,
skips dirty worktrees, uses safe deletes (git worktree remove, git branch -d).
"""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
wt_dir = (root.parent / "whoosh-NG-wt").resolve()
apply = "--apply" in sys.argv
KEEP = {"dev", "master", "main"}


def git(*args: str, cwd: Path = root, check: bool = True) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if check and res.returncode:
        sys.exit(f"git {' '.join(args)} failed: {res.stderr.strip()[:300]}")
    return res.stdout


git("fetch", "-q", "--prune", "origin")
merged = {b.strip(" *+") for b in git("branch", "--merged", "origin/dev").splitlines()} - KEEP

worktrees: dict[str, Path] = {}
path = None
for line in git("worktree", "list", "--porcelain").splitlines():
    if line.startswith("worktree "):
        path = Path(line[9:]).resolve()
    elif line.startswith("branch refs/heads/") and path is not None:
        worktrees[line[18:]] = path

for branch in sorted(merged):
    wt = worktrees.get(branch)
    if wt is not None:
        if wt_dir not in wt.parents:
            print(f"skip   {branch}: worktree outside {wt_dir}")
            continue
        if git("status", "--porcelain", cwd=wt).strip():
            print(f"skip   {branch}: worktree {wt.name} has uncommitted changes")
            continue
    action = f"remove worktree {wt.name} + " if wt else ""
    print(f"{'DO' if apply else 'would'}   {action}branch -d {branch}")
    if apply:
        if wt:
            git("worktree", "remove", str(wt))
        git("branch", "-d", branch)

unmerged = sorted(set(worktrees) - merged - KEEP)
print(f"kept (not merged): {', '.join(unmerged) or '-'}")
if not apply:
    print("dry run: rerun with --apply to delete")
