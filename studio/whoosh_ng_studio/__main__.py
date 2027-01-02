"""Command line: ``whoosh-ng-studio INDEX_DIR [INDEX_DIR ...]``.

Binds to 127.0.0.1 only. To serve Studio on a network, call
:func:`whoosh_ng_studio.run` from Python with an ``auth`` check.
"""

from __future__ import annotations

import argparse
from typing import Any

from whoosh_modern.datasets import DatasetError
from whoosh_ng_studio.app import run
from whoosh_ng_studio.backend import LocalBackend
from whoosh_ng_studio.workspace import Workspace


def _named(parser: argparse.ArgumentParser, option: str, items: list[str]) -> dict[str, str]:
    """Read repeated ``NAME=VALUE`` arguments."""
    found = {}
    for item in items:
        name, equal, value = item.partition("=")
        if not (name and equal and value):
            parser.error(f"{option} expects NAME=VALUE")
        found[name] = value
    return found


def _auth(text: str) -> dict[str, str] | None:
    """Read the value of ``--api-auth``."""
    kind, _, rest = text.partition(":")
    if kind == "bearer" and rest:
        return {"type": "bearer", "token": rest}
    first, colon, secret = rest.partition(":")
    if kind == "basic" and colon:
        return {"type": "basic", "username": first, "password": secret}
    if kind == "header" and first and secret:
        return {"type": "api_key", "header": first, "api_key": secret}
    return None


def main(argv: list[str] | None = None) -> None:
    """Open the given index directories and start Search Studio.

    Args:
        argv: Command line arguments (default ``sys.argv[1:]``).
    """
    parser = argparse.ArgumentParser(
        prog="whoosh-ng-studio", description="Search Studio for whoosh-ng indexes."
    )
    parser.add_argument(
        "paths", nargs="*", help="index directory, or a directory of index directories"
    )
    parser.add_argument(
        "--datasets", metavar="DIR", help="directory of dataset definitions (FileDatasetStore)"
    )
    parser.add_argument(
        "--workspace",
        metavar="DIR",
        help="directory where Studio creates datasets and their indexes (off without it)",
    )
    parser.add_argument(
        "--source-root",
        metavar="DIR",
        action="append",
        default=[],
        help="directory whose files may be indexed in place (repeatable, with --workspace)",
    )
    parser.add_argument(
        "--connection",
        metavar="NAME=URL",
        action="append",
        default=[],
        help="database whose tables may be indexed (repeatable, with --workspace); "
        "no password in clear: NAME=env:VARIABLE or ${env:VARIABLE} inside the URL",
    )
    parser.add_argument(
        "--api",
        metavar="NAME=URL",
        action="append",
        default=[],
        help="web API whose JSON documents may be indexed (repeatable, with --workspace)",
    )
    parser.add_argument(
        "--api-auth",
        metavar="NAME=AUTH",
        action="append",
        default=[],
        help="how to sign in to an API: NAME=bearer:env:TOKEN, NAME=basic:USER:env:PASSWORD "
        "or NAME=header:X-API-Key:env:KEY",
    )
    parser.add_argument(
        "--eval-root",
        metavar="DIR",
        action="append",
        default=[],
        help="directory evaluation query files may be read from (repeatable)",
    )
    parser.add_argument(
        "--data-dir",
        metavar="DIR",
        default=".whoosh-ng-studio",
        help="where Studio keeps its data, such as evaluation runs (default ./.whoosh-ng-studio)",
    )
    parser.add_argument("--port", type=int, default=8080, help="TCP port (default 8080)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args(argv)
    if args.source_root and args.workspace is None:
        parser.error("--source-root needs --workspace")
    if args.connection and args.workspace is None:
        parser.error("--connection needs --workspace")
    if (args.api or args.api_auth) and args.workspace is None:
        parser.error("--api needs --workspace")
    connections = _named(parser, "--connection", args.connection)
    apis: dict[str, dict[str, Any]] = {
        name: {"url": url} for name, url in _named(parser, "--api", args.api).items()
    }
    for name, text in _named(parser, "--api-auth", args.api_auth).items():
        auth = _auth(text)
        if name not in apis or auth is None:
            parser.error("--api-auth expects the NAME of an --api, then bearer:, basic: or header:")
        apis[name]["auth"] = auth
    workspace = None
    if args.workspace:
        try:
            workspace = Workspace(
                args.workspace,
                source_roots=args.source_root,
                connections=connections,
                apis=apis,
            )
        except DatasetError:  # its message must not repeat what was typed
            parser.error(
                "--connection, --api: no password or key in clear, use env:VARIABLE "
                "(or ${env:VARIABLE} inside the URL of a database)"
            )
        except ValueError as exc:
            parser.error(f"--api: {exc}")
    run(
        LocalBackend.from_paths(args.paths, args.datasets, workspace=workspace),
        port=args.port,
        show=not args.no_browser,
        eval_roots=args.eval_root,
        data_dir=args.data_dir,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
