"""Search application templates, ready to configure for a business domain.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from whoosh_modern.application import SearchApplication
from whoosh_modern.apps.documentation import DocumentationSearchApplication
from whoosh_modern.apps.ecommerce import EcommerceSearchApplication
from whoosh_modern.apps.logs import LogSearchApplication

#: Template name -> class. Add an entry to offer a new template.
TEMPLATES: dict[str, type[SearchApplication]] = {
    "documentation": DocumentationSearchApplication,
    "ecommerce": EcommerceSearchApplication,
    "logs": LogSearchApplication,
}

__all__ = [
    "TEMPLATES",
    "DocumentationSearchApplication",
    "EcommerceSearchApplication",
    "LogSearchApplication",
]
