"""Command line: ``whoosh-ng-studio INDEX_DIR [INDEX_DIR ...]``.

Binds to 127.0.0.1 only. To serve Studio on a network, call
:func:`whoosh_ng_studio.run` from Python with an ``auth`` check.
"""

from __future__ import annotations

import argparse

from whoosh_ng_studio.app import run
from whoosh_ng_studio.backend import LocalBackend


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
    parser.add_argument("--port", type=int, default=8080, help="TCP port (default 8080)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args(argv)
    run(
        LocalBackend.from_paths(args.paths, args.datasets), port=args.port, show=not args.no_browser
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
