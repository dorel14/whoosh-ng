"""Search Studio: a NiceGUI workbench for whoosh-ng indexes.

Uses only the public whoosh-ng API; the engine never imports this package::

    from whoosh_ng_studio import LocalBackend, run

    run(LocalBackend.from_paths(["indexes/"]))
"""

from whoosh_ng_studio.app import AuthMiddleware, build_root, run
from whoosh_ng_studio.backend import IndexSummary, LocalBackend, StudioBackend

__all__ = [
    "AuthMiddleware",
    "IndexSummary",
    "LocalBackend",
    "StudioBackend",
    "build_root",
    "run",
]
