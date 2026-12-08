"""Gemini pull request review for GitHub Actions.

Builds the review input from the per-file patches of the pull request instead
of the whole ``.diff`` media type, which GitHub refuses (HTTP 406) once a diff
is too large (for example the long-lived ``dev`` -> ``master`` PR). On a
``synchronize`` event only the files changed by the new push are reviewed
(``compare/before...after``), so each push gets a focused review. Generated
files are skipped and listed in the comment. The patch budget is bounded.

Environment:
    GEMINI_API_KEY, GITHUB_TOKEN, REPOSITORY, PR_NUMBER: required.
    EVENT_ACTION: ``opened`` or ``synchronize``.
    BEFORE_SHA, AFTER_SHA: push range for ``synchronize``.
    GEMINI_MODEL: model name (default ``gemini-2.5-flash``).
    REVIEW_MAX_CHARS: patch budget (default 60000).

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import fnmatch
import os
import random
import sys
import time
from collections.abc import Callable
from typing import Any

API = "https://api.github.com"

SKIP_PATTERNS: tuple[str, ...] = (
    "uv.lock",
    "*.lock",
    "llms*.txt",
    "CHANGELOG*.md",
    "website/build/*",
    "tests/fixtures/*",
    "*.min.js",
    "*.svg",
    "*.png",
    "*.jpg",
    "*.npz",
    "*.toc",
    "*.seg",
)

# Review source before tests, tests before docs/config.
_PRIORITY: tuple[str, ...] = ("src/", "scripts/", ".github/", "tests/", "perf/")


def is_skipped(path: str) -> bool:
    """Return True for generated or binary files that are not worth reviewing.

    Args:
        path: Repository-relative file path.

    Returns:
        Whether the file is excluded from the review input.
    """
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(name, p) for p in SKIP_PATTERNS)


def _rank(path: str) -> int:
    for i, prefix in enumerate(_PRIORITY):
        if path.startswith(prefix):
            return i
    return len(_PRIORITY)


def build_review_input(
    files: list[dict[str, Any]], max_chars: int
) -> tuple[str, list[str], list[str]]:
    """Concatenate per-file patches within a character budget.

    Args:
        files: GitHub file entries (``filename``, ``status``, optional ``patch``).
        max_chars: Maximum total length of the returned patch text.

    Returns:
        ``(patch_text, reviewed, omitted)``: omitted lists skipped, binary or
        over-budget files with the reason.
    """
    reviewed: list[str] = []
    omitted: list[str] = []
    chunks: list[str] = []
    used = 0
    for f in sorted(files, key=lambda f: (_rank(f["filename"]), f["filename"])):
        path = f["filename"]
        patch = f.get("patch")
        if is_skipped(path):
            omitted.append(f"{path} (generated)")
            continue
        if not patch:
            omitted.append(f"{path} (binary or too large for the API)")
            continue
        chunk = f"--- {path} ({f.get('status', 'modified')})\n{patch}\n"
        if used + len(chunk) > max_chars:
            omitted.append(f"{path} (review budget exceeded)")
            continue
        chunks.append(chunk)
        reviewed.append(path)
        used += len(chunk)
    return "".join(chunks), reviewed, omitted


def is_transient(exc: Exception) -> bool:
    """Return True for API errors worth retrying (rate limit, 5xx overload).

    Args:
        exc: Exception raised by the Gemini client.

    Returns:
        Whether a retry may succeed.
    """
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code == 429 or (isinstance(code, int) and 500 <= code < 600)


def with_retries(
    call: Callable[[], Any],
    attempts: int = 4,
    base_delay: float = 10.0,
    max_delay: float = 60.0,
    jitter: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Call ``call`` and retry transient API errors with exponential backoff.

    Args:
        call: Zero-argument function performing the API request.
        attempts: Total number of tries.
        base_delay: Delay before the first retry; doubled each time.
        max_delay: Upper bound of the exponential part of the delay.
        jitter: Random extra delay in ``[0, jitter)`` seconds, so parallel
            runners do not retry in lockstep.
        sleep: Sleep function (injected in tests).

    Returns:
        The value returned by ``call``.

    Raises:
        Exception: The last error, or the first non-transient one.
    """
    for attempt in range(attempts):
        try:
            return call()
        except Exception as exc:
            if attempt == attempts - 1 or not is_transient(exc):
                raise
            delay = min(max_delay, base_delay * 2**attempt) + random.uniform(0, jitter)
            print(f"Transient API error ({exc}); retrying in {delay:.0f}s", file=sys.stderr)
            sleep(delay)
    raise AssertionError("unreachable")


def _get_all(session: Any, url: str, key: str | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while url:
        resp = session.get(url, params={"per_page": 100} if "?" not in url else None)
        resp.raise_for_status()
        data = resp.json()
        out.extend(data[key] if key else data)
        if key:  # compare API: files are not paginated past 300
            break
        url = resp.links.get("next", {}).get("url", "")
    return out


def _fetch_files(session: Any, repo: str, pr: str) -> tuple[list[dict[str, Any]], str]:
    before = os.environ.get("BEFORE_SHA", "")
    after = os.environ.get("AFTER_SHA", "")
    if os.environ.get("EVENT_ACTION") == "synchronize" and before and after:
        try:
            files = _get_all(session, f"{API}/repos/{repo}/compare/{before}...{after}", "files")
            return files, f"changes pushed in {before[:8]}..{after[:8]}"
        except Exception as exc:  # force-push: before may be unreachable
            print(f"compare failed ({exc}); falling back to full PR", file=sys.stderr)
    return _get_all(session, f"{API}/repos/{repo}/pulls/{pr}/files"), "whole pull request"


PROMPT = """Tu es un expert senior en revue de code Python (moteur de recherche plein texte).
Analyse ces patchs de Pull Request ({scope}).

Fournis une revue claire et structurée :
1. **Résumé des changements**
2. **Bugs potentiels, problèmes de concurrence, de sécurité ou de performance,
   doublons de code ou de fonctionnalités** (cite fichier et ligne)
3. **Suggestions de corrections concrètes** (blocs de code Markdown)

Ne commente que ce qui est dans les patchs. Pas de compliments.

{patches}
"""


def main() -> int:
    """Run the review and post it as a PR comment.

    Returns:
        Process exit code.
    """
    import requests
    from google import genai

    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        print("GEMINI_API_KEY missing (fork PR?): skipping review.")
        return 0
    repo = os.environ["REPOSITORY"]
    pr = os.environ["PR_NUMBER"]
    max_chars = int(os.environ.get("REVIEW_MAX_CHARS", "60000"))

    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
        }
    )
    files, scope = _fetch_files(session, repo, pr)
    patches, reviewed, omitted = build_review_input(files, max_chars)
    if not reviewed:
        print(f"Nothing reviewable in {len(files)} files; skipping.")
        return 0

    client = genai.Client(api_key=api_key)
    response = with_retries(
        lambda: client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=PROMPT.format(scope=scope, patches=patches),
        )
    )
    if not response.text:
        print("Gemini returned no text.", file=sys.stderr)
        return 1

    body = "### 🤖 Revue automatique par Gemini\n\n"
    body += f"_Portée : {scope}, {len(reviewed)} fichier(s) revu(s)._\n\n"
    body += response.text
    if omitted:
        shown = "\n".join(f"- `{o}`" for o in omitted[:50])
        more = f"\n- … et {len(omitted) - 50} autres" if len(omitted) > 50 else ""
        body += f"\n\n<details><summary>Fichiers non revus ({len(omitted)})</summary>\n\n"
        body += f"{shown}{more}\n</details>"
    resp = session.post(f"{API}/repos/{repo}/issues/{pr}/comments", json={"body": body})
    resp.raise_for_status()
    print(f"Review posted ({len(reviewed)} files, {len(omitted)} omitted).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
