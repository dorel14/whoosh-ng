"""Search Studio: a NiceGUI workbench for whoosh-ng indexes.

Uses only the public whoosh-ng API; the engine never imports this package::

    from whoosh_ng_studio import LocalBackend, run

    run(LocalBackend.from_paths(["indexes/"]))
"""

from whoosh_ng_studio.app import AuthMiddleware, build_root, run
from whoosh_ng_studio.backend import (
    IndexSummary,
    LocalBackend,
    Operations,
    OperationUnavailableError,
    StudioBackend,
    UnknownDatasetError,
    UnknownIndexError,
)
from whoosh_ng_studio.query import Scenario
from whoosh_ng_studio.workspace import Workspace

__all__ = [
    "AuthMiddleware",
    "IndexSummary",
    "LocalBackend",
    "OperationUnavailableError",
    "Operations",
    "Scenario",
    "StudioBackend",
    "UnknownDatasetError",
    "UnknownIndexError",
    "Workspace",
    "build_root",
    "run",
]
