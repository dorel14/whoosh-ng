"""Check that modules not needing vectors import without the optional numpy.

numpy belongs to the ``vector`` extra, so ``whoosh_modern.indexing`` and
``whoosh_modern.enrichment`` must load when it is missing.
"""

import subprocess
import sys

_CODE = (
    "import sys; sys.modules['numpy'] = None; "
    "import whoosh_modern.indexing, whoosh_modern.enrichment"
)


def test_indexing_and_enrichment_import_without_numpy() -> None:
    """Import both packages in a fresh interpreter where numpy is blocked."""
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _CODE], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
