"""Datasets: a persistable mapping from a source to an index (DSM-5).

``MappingSpec`` describes how source fields become index fields, ``Dataset``
bundles it with a secret-free source reference, and ``FileDatasetStore``
keeps datasets as JSON files.
"""

from whoosh_modern.datasets.dataset import Dataset, DatasetError, DatasetIssue, SourceRef
from whoosh_modern.datasets.mapping import FieldMapping, MappingError, MappingSpec
from whoosh_modern.datasets.store import DatasetConflictError, DatasetStore, FileDatasetStore

__all__ = [
    "Dataset",
    "DatasetError",
    "DatasetIssue",
    "DatasetStore",
    "DatasetConflictError",
    "FieldMapping",
    "FileDatasetStore",
    "MappingError",
    "MappingSpec",
    "SourceRef",
]
