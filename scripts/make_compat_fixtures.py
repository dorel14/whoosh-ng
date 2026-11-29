"""Generate a tiny on-disk index used as a format-compatibility fixture.

This script is meant to be run BY the interpreter of the whoosh version
whose on-disk format is being captured (the current checkout, ``whoosh-ng``
from PyPI, or the original ``Whoosh==2.7.4``). It only uses APIs that exist in
all of them. The resulting index has two segments (merge disabled) and one
deleted document per segment so that tests can check deletions survive.

Usage:
    python scripts/make_compat_fixtures.py <target_dir>

Auteur: SoniqueBay Team
Version: 1.0.0
"""

import datetime
import os
import shutil
import sys

import whoosh
from whoosh import fields
from whoosh.analysis import StemmingAnalyzer
from whoosh.filedb.filestore import FileStorage
from whoosh.writing import NO_MERGE

DOCS_A = [
    {
        "id": "a1",
        "title": "Running quickly through forests",
        "tags": "alpha beta",
        "num": 10,
        "score": 1.5,
        "when": datetime.datetime(2020, 1, 1, 12, 0, 0),
        "flag": True,
        "body": "stored-a1",
        "name": "whoosh",
    },
    {
        "id": "a2",
        "title": "Runners ran races",
        "tags": "beta gamma",
        "num": 20,
        "score": 2.5,
        "when": datetime.datetime(2021, 6, 15, 8, 30, 0),
        "flag": False,
        "body": "stored-a2",
        "name": "search",
    },
    {
        "id": "a3",
        "title": "Deleted document about running",
        "tags": "gamma",
        "num": 30,
        "score": 3.5,
        "when": datetime.datetime(2022, 3, 3, 3, 3, 3),
        "flag": True,
        "body": "stored-a3",
        "name": "gone",
    },
]
DOCS_B = [
    {
        "id": "b1",
        "title": "Indexing libraries index documents",
        "tags": "delta alpha",
        "num": 40,
        "score": 4.5,
        "when": datetime.datetime(2023, 9, 9, 9, 9, 9),
        "flag": True,
        "body": "stored-b1",
        "name": "indexer",
    },
    {
        "id": "b2",
        "title": "Another deleted entry",
        "tags": "delta",
        "num": 50,
        "score": 5.5,
        "when": datetime.datetime(2024, 12, 31, 23, 59, 59),
        "flag": False,
        "body": "stored-b2",
        "name": "ghost",
    },
    {
        "id": "b3",
        "title": "Searching and searches",
        "tags": "epsilon",
        "num": 60,
        "score": 6.5,
        "when": datetime.datetime(2025, 5, 5, 5, 5, 5),
        "flag": False,
        "body": "stored-b3",
        "name": "searcher",
    },
]


def build_schema():
    """Return the schema shared by every fixture."""
    return fields.Schema(
        id=fields.ID(stored=True, unique=True),
        title=fields.TEXT(stored=True, analyzer=StemmingAnalyzer()),
        tags=fields.KEYWORD(stored=True, lowercase=True),
        num=fields.NUMERIC(stored=True, numtype=int),
        score=fields.NUMERIC(stored=True, numtype=float),
        when=fields.DATETIME(stored=True),
        flag=fields.BOOLEAN(stored=True),
        body=fields.STORED,
        name=fields.NGRAM(minsize=2, maxsize=4, stored=True),
    )


def main(target):
    """Create the fixture index in ``target`` (replaced if it exists)."""
    if os.path.exists(target):
        shutil.rmtree(target)
    os.makedirs(target)
    ix = FileStorage(target).create_index(build_schema())
    for docs, dead in ((DOCS_A, "a3"), (DOCS_B, "b2")):
        w = ix.writer()
        for d in docs:
            w.add_document(**d)
        w.commit(NO_MERGE)
        w = ix.writer()
        w.delete_by_term("id", dead)
        w.commit(NO_MERGE)
    print("whoosh", whoosh.versionstring(), "->", target, sorted(os.listdir(target)))


if __name__ == "__main__":
    main(sys.argv[1])
