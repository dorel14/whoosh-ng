"""PreToolUse hook on Bash: block git/gh commands that break repo rules."""

import json
import re
import subprocess
import sys

raw = (json.load(sys.stdin).get("tool_input") or {}).get("command", "")
# Ignore quoted text (commit messages, PR bodies) and heredoc bodies.
cmd = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?.*?^\1$", "", raw, flags=re.S | re.M)
cmd = re.sub(r"'[^']*'|\"[^\"]*\"", "''", cmd)

RULES = [
    (r"\bgit\s+push\b[^|;&]*(\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+\S)", "No force-push."),
    (r"\bgit\s+push\b[^|;&]*(\s|:)master(\s|$)", "Never push to master."),
    (r"--no-verify\b", "Never skip hooks (--no-verify)."),
    (r"\bgit\s+commit\b[^|;&]*\s-n\b", "Never skip hooks (git commit -n)."),
    (
        r"\bgh\s+issue\s+close\b",
        "Close issues with 'Closes #N' in commits/PRs, not gh issue close.",
    ),
]
for pattern, reason in RULES:
    if re.search(pattern, cmd):
        print(f"Blocked by git_guard: {reason}", file=sys.stderr)
        sys.exit(2)

m = re.search(r"\bgh\s+pr\s+merge\s+(\d+)", cmd)
if m:
    base = subprocess.run(
        ["gh", "pr", "view", m.group(1), "--json", "baseRefName", "-q", ".baseRefName"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if base != "dev":
        print(
            f"Blocked by git_guard: PR #{m.group(1)} targets '{base}'. Only merges into dev.",
            file=sys.stderr,
        )
        sys.exit(2)
