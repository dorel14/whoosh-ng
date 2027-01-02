#!/usr/bin/env bash
# Run a hook with the project venv (Windows or Linux), else the system Python.
root="$(cd "$(dirname "$0")/../.." && pwd)"
for py in "$root/.venv/Scripts/python.exe" "$root/.venv/bin/python"; do
  [ -x "$py" ] && exec "$py" "$@"
done
exec python3 "$@"
