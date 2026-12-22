"""Backup of ``enrichment.sqlite`` with a restore-time consistency check.

``enrichment_state_store`` returns a ``SQLiteStore`` that is captured in the
same backup (same snapshot) as the lexical index. After restore, the check
refuses the restore if a live vector refers to a document absent from the
restored index or to a generation the restored outbox never recorded.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from whoosh.index import open_dir
from whoosh_modern.backup.stores import SQLiteStore
from whoosh_modern.enrichment.sqlite_store import SqliteEnrichmentStore, SqliteVectorStore

if TYPE_CHECKING:
    from whoosh_modern.backup.manifest import BackupManifest

__all__ = ["enrichment_state_store"]


def enrichment_state_store(
    path: str | Path, *, index_id: str, id_field: str = "id", name: str = "enrichment"
) -> SQLiteStore:
    """Build the backup store of an enrichment database.

    Args:
        path: The ``enrichment.sqlite`` file.
        index_id: Identifier of the index in the outbox.
        id_field: Stored unique field of the index.
        name: Store name in the backup.

    Returns:
        A ``SQLiteStore`` whose restore check raises ``ValueError`` on orphan vectors.
    """
    path = Path(path)

    def check(index_dir: Path, store_dir: Path, manifest: BackupManifest) -> None:
        db = store_dir / path.name
        if not db.is_file():
            return
        outbox, vectors = SqliteEnrichmentStore(db), SqliteVectorStore(db)
        index = open_dir(str(index_dir), indexname=manifest.index_name)
        try:
            with index.searcher() as searcher:

                def exists(iid: str, doc_id: str, kind: str, generation: int) -> bool:
                    return searcher.document(
                        **{id_field: doc_id}
                    ) is not None and outbox.has_generation(iid, doc_id, kind, generation)

                orphans = vectors.find_orphans(exists)
        finally:
            index.close()
        if orphans:
            sample = ", ".join(f"{o.doc_id}@{o.generation}" for o in orphans[:5])
            raise ValueError(
                f"{len(orphans)} vector(s) refer to a missing document or generation ({sample})"
            )

    return SQLiteStore(name, path, check=check)
