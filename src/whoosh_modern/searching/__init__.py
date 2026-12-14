"""Modern searching utilities for Whoosh-NG.

``HybridSearcher`` and ``VectorSearcher`` need numpy (an optional
dependency), so they are imported on first access. The other modules of the
package (``multi``, ``hub``, ``parsing``) import without numpy.

Author: dorel14
Version: 1.1.0
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from whoosh_modern.searching.hybrid import HybridSearcher
    from whoosh_modern.searching.vector_searcher import VectorSearcher

__all__ = ["HybridSearcher", "VectorSearcher"]


def __getattr__(name: str) -> Any:
    """Import ``HybridSearcher`` and ``VectorSearcher`` on first access."""
    if name == "HybridSearcher":
        from whoosh_modern.searching.hybrid import HybridSearcher

        return HybridSearcher
    if name == "VectorSearcher":
        from whoosh_modern.searching.vector_searcher import VectorSearcher

        return VectorSearcher
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
