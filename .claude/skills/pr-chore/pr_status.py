"""One line per open PR: CI state, Kilo/Gemini last verdict, unanswered bot threads."""

import json
import subprocess
import sys


def gh(*args: str):
    out = subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=True, encoding="utf-8"
    )
    return json.loads(out.stdout or "null")


def ci_state(checks) -> str:
    states = {
        (c.get("conclusion") or c.get("state") or c.get("status") or "?").upper()
        for c in checks or []
    }
    if not states:
        return "none"
    for bad in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT"):
        if bad in states:
            return "FAIL"
    if states & {"IN_PROGRESS", "QUEUED", "PENDING", "EXPECTED"}:
        return "running"
    return "ok"


def bot_summary(reviews, comments, key: str, issue_comments=()) -> str:
    revs = [r for r in reviews if key in r["author"]["login"].lower()]
    revs += [{"state": "summary"} for c in issue_comments if key in c["author"]["login"].lower()][
        -1:
    ]
    n_comments = sum(1 for c in comments if key in c["user"]["login"].lower())
    if not revs and not n_comments:
        return "-"
    last = revs[-1]["state"] if revs else "comment"
    return f"{last.lower()}/{n_comments}c"


def main() -> None:
    prs = gh(
        "pr",
        "list",
        "--state",
        "open",
        "--json",
        "number,title,headRefName,statusCheckRollup,reviews,comments,mergeable",
    )
    if not prs:
        print("no open PR")
        return
    for pr in prs:
        n = pr["number"]
        comments = gh("api", f"repos/{{owner}}/{{repo}}/pulls/{n}/comments", "--paginate")
        unresolved_bot = [
            c
            for c in comments
            if "[bot]" in c["user"]["login"]
            and not c.get("in_reply_to_id")
            and not any(r.get("in_reply_to_id") == c["id"] for r in comments)
        ]
        print(
            f"#{n} {pr['headRefName'][:30]:30} CI={ci_state(pr['statusCheckRollup']):7} "
            f"kilo={bot_summary(pr['reviews'], comments, 'kilo', pr['comments']):14} "
            f"gemini={bot_summary(pr['reviews'], comments, 'gemini', pr['comments']):14} "
            f"bot_threads_unanswered={len(unresolved_bot)} merge={pr['mergeable']}"
        )


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"gh failed: {e.stderr.strip()[:300]}")
