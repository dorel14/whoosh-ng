"""Command line: ``whoosh-ng-studio INDEX_DIR [INDEX_DIR ...]``.

Binds to 127.0.0.1 only. To serve Studio on a network, call
:func:`whoosh_ng_studio.run` from Python with an ``auth`` check.
"""

from __future__ import annotations

import argparse

from whoosh_modern.datasets import DatasetError
from whoosh_ng_studio.app import run
from whoosh_ng_studio.backend import LocalBackend
from whoosh_ng_studio.workspace import Workspace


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
    connections = {}
    for item in args.connection:
        name, equal, value = item.partition("=")
        if not (name and equal and value):
            parser.error("--connection expects NAME=URL")
        connections[name] = value
    workspace = None
    if args.workspace:
        try:
            workspace = Workspace(
                args.workspace, source_roots=args.source_root, connections=connections
            )
        except DatasetError:  # its message must not repeat what was typed
            parser.error("--connection: no password in clear, use env:VARIABLE or ${env:VARIABLE}")
    run(
        LocalBackend.from_paths(args.paths, args.datasets, workspace=workspace),
        port=args.port,
        show=not args.no_browser,
        eval_roots=args.eval_root,
        data_dir=args.data_dir,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
