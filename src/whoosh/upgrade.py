"""Upgrade an index written by an older Whoosh release to the current format.

The source index is opened read-only and never modified. Its live documents
are copied into a brand new index (current default codec) in ``dst`` and,
optionally, the result is compared against the source.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from typing import Any

from whoosh.index import IndexError as WhooshIndexError
from whoosh.index import create_in, open_dir

__all__ = ["UpgradeReport", "UpgradeVerificationError", "main", "upgrade_index"]


class UpgradeVerificationError(WhooshIndexError):
    """The upgraded index differs from the source index.

    Subclasses :class:`whoosh.index.IndexError` so callers that already catch
    index-level failures also catch a failed upgrade.
    """


@dataclass
class UpgradeReport:
    """Outcome of :func:`upgrade_index`.

    Attributes:
        src: Source index directory.
        dst: Destination index directory.
        source_version: TOC format version of the source index.
        source_release: Whoosh release tuple/string recorded in the source TOC.
        doc_count: Number of live documents copied.
        segments_before: Number of segments in the source index.
        segments_after: Number of segments in the destination index.
        elapsed: Wall-clock duration in seconds.
        verified: Whether the verification pass ran and succeeded.
    """

    src: str
    dst: str
    source_version: Any
    source_release: Any
    doc_count: int
    segments_before: int
    segments_after: int
    elapsed: float
    verified: bool


def _verify(src_ix: Any, dst_ix: Any) -> None:
    """Compare live documents, stored fields and lexicons of two indexes.

    Raises:
        UpgradeVerificationError: On the first difference found.
    """
    with src_ix.reader() as sr, dst_ix.reader() as dr:
        if sr.doc_count() != dr.doc_count():
            raise UpgradeVerificationError(
                f"doc_count mismatch: source has {sr.doc_count()}, "
                f"upgraded index has {dr.doc_count()}"
            )
        for pos, (a, b) in enumerate(
            zip(sr.all_stored_fields(), dr.all_stored_fields(), strict=True)
        ):
            if a != b:
                raise UpgradeVerificationError(
                    f"stored fields differ for live document #{pos}: {a!r} != {b!r}"
                )
        schema = src_ix.schema
        for fieldname in schema.names():
            if not schema[fieldname].indexed:
                continue
            src_terms = _live_terms(sr, fieldname)
            dst_terms = _live_terms(dr, fieldname)
            if src_terms != dst_terms:
                diff = sorted(src_terms ^ dst_terms)[:5]
                raise UpgradeVerificationError(
                    f"terms differ for field {fieldname!r} (e.g. {diff!r})"
                )


def _live_terms(reader: Any, fieldname: str) -> set[bytes]:
    """Terms of a field that still have at least one non-deleted posting.

    A lexicon keeps terms of deleted documents until a merge, so only terms
    with a live posting are comparable between source and upgraded index.
    """
    if fieldname not in set(reader.indexed_field_names()):
        return set()
    return {
        term
        for term in reader.lexicon(fieldname)
        if any(True for _ in reader.postings(fieldname, term).all_ids())
    }


def upgrade_index(
    src: str,
    dst: str,
    *,
    indexname: str | None = None,
    verify: bool = True,
) -> UpgradeReport:
    """Copy an index into a new directory using the current on-disk format.

    The source is opened read-only and is never modified. Deleted documents
    are not copied.

    Args:
        src: Directory of the existing index.
        dst: Directory to create. Must not exist or must be empty.
        indexname: Index name inside the directory (default index if None).
        verify: Reopen the result and compare it with the source.

    Returns:
        A report describing the upgrade.

    Raises:
        ValueError: If ``dst`` is the same as ``src`` or is not empty.
        whoosh.index.EmptyIndexError: If ``src`` holds no index.
        UpgradeVerificationError: If verification finds a difference.
    """
    if os.path.abspath(src) == os.path.abspath(dst) or (
        os.path.exists(dst) and os.path.exists(src) and os.path.samefile(src, dst)
    ):
        raise ValueError("destination must differ from the source index directory")
    if os.path.exists(dst) and (not os.path.isdir(dst) or os.listdir(dst)):
        raise ValueError(f"destination {dst!r} exists and is not an empty directory")

    start = time.perf_counter()
    src_ix: Any = open_dir(src, indexname=indexname, readonly=True)
    toc_version = src_ix.version
    toc_release = src_ix.release
    os.makedirs(dst, exist_ok=True)
    dst_ix: Any = create_in(dst, src_ix.schema, indexname=indexname)
    with src_ix.reader() as reader:
        segments_before = len(reader.leaf_readers())
        writer = dst_ix.writer()
        try:
            writer.add_reader(reader)
        except BaseException:
            writer.cancel()
            raise
        writer.commit(optimize=True)

    dst_ix = open_dir(dst, indexname=indexname, readonly=True)
    if verify:
        _verify(src_ix, dst_ix)
    with dst_ix.reader() as dr:
        doc_count = dr.doc_count()
        segments_after = len(dr.leaf_readers())
    return UpgradeReport(
        src=src,
        dst=dst,
        source_version=toc_version,
        source_release=toc_release,
        doc_count=doc_count,
        segments_before=segments_before,
        segments_after=segments_after,
        elapsed=time.perf_counter() - start,
        verified=verify,
    )


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point for ``whoosh-ng-upgrade-index``.

    Args:
        argv: Arguments (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code: 0 on success, 1 on error.
    """
    parser = argparse.ArgumentParser(
        prog="whoosh-ng-upgrade-index",
        description="Copy an old Whoosh index into a new directory in the current format.",
    )
    parser.add_argument("src", help="existing index directory (never modified)")
    parser.add_argument("dst", help="new index directory (must be absent or empty)")
    parser.add_argument("--indexname", default=None, help="index name (default: MAIN)")
    parser.add_argument("--no-verify", action="store_true", help="skip the post-upgrade comparison")
    args = parser.parse_args(argv)
    try:
        report = upgrade_index(
            args.src, args.dst, indexname=args.indexname, verify=not args.no_verify
        )
    except (ValueError, WhooshIndexError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"upgraded {report.src} (release {report.source_release}, "
        f"toc v{report.source_version}) -> {report.dst}: "
        f"{report.doc_count} docs, {report.segments_before} -> {report.segments_after} segments, "
        f"{'verified' if report.verified else 'not verified'}, {report.elapsed:.2f}s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
