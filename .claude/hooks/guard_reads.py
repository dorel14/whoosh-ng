"""PreToolUse hook on Read/Grep/Glob: block large generated files."""

import json
import re
import sys

BLOCKED = re.compile(
    r"(^|[\\/])(llms-full\.txt|\.coverage|coverage\.xml)$"
    r"|(^|[\\/])(website[\\/]build|htmlcov|node_modules)([\\/]|$)"
)
inp = json.load(sys.stdin).get("tool_input") or {}
for key in ("file_path", "path", "pattern"):
    value = str(inp.get(key) or "")
    if value and BLOCKED.search(value):
        print(
            f"Blocked: '{value}' is a large generated file. "
            "Read the sources instead.",
            file=sys.stderr,
        )
        sys.exit(2)
