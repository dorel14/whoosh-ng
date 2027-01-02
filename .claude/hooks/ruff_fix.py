"""PostToolUse hook: ruff format + ruff check --fix, then pyright on typed src files."""

import json
import subprocess
import sys
from pathlib import Path

data = json.load(sys.stdin)
path = (data.get("tool_input") or {}).get("file_path", "")
if not path.endswith(".py") or not Path(path).exists():
    sys.exit(0)
root = Path(__file__).resolve().parents[2]
scripts = root / ".venv" / "Scripts"


def tool(name: str) -> list[str]:
    exe = scripts / f"{name}.exe"
    return [str(exe)] if exe.exists() else [sys.executable, "-m", name]


errors = []
subprocess.run([*tool("ruff"), "format", "-q", path], cwd=root, check=False)
res = subprocess.run(
    [*tool("ruff"), "check", "--fix", "-q", path],
    cwd=root,
    capture_output=True,
    text=True,
    check=False,
)
if res.returncode:
    errors.append(res.stdout[-1500:])

# pyright only on typed packages of this checkout (legacy src/whoosh is "# type: ignore").
rel = Path(path).resolve()
typed = [root / "src" / p for p in ("whoosh_modern", "whoosh_fastapi", "whoosh_admin")]
if any(rel.is_relative_to(t) for t in typed):
    res = subprocess.run(
        [*tool("pyright"), path], cwd=root, capture_output=True, text=True, check=False
    )
    if res.returncode:
        errors.append(res.stdout[-1500:])

if errors:
    print("\n".join(errors), file=sys.stderr)
    sys.exit(2)
