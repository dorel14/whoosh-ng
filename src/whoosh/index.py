# type: ignore
# Copyright 2007 Matt Chaput. All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
#    1. Redistributions of source code must retain the above copyright notice,
#       this list of conditions and the following disclaimer.
#
#    2. Redistributions in binary form must reproduce the above copyright
#       notice, this list of conditions and the following disclaimer in the
#       documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY MATT CHAPUT ``AS IS'' AND ANY EXPRESS OR
# IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF
# MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO
# EVENT SHALL MATT CHAPUT OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA,
# OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
# LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
# NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE,
# EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
# The views and conclusions contained in the software and documentation are
# those of the authors and should not be interpreted as representing official
# policies, either expressed or implied, of Matt Chaput.

"""Contains the main functions/classes for creating, maintaining, and using
an index.
"""

import asyncio
import logging
import os.path
import pickle
import re
import struct
import sys
import weakref
from time import sleep, time
from typing import Any

from whoosh import __version__, __version_string__
from whoosh.fields import ensure_schema
from whoosh.legacy import toc_loaders
from whoosh.system import _FLOAT_SIZE, _INT_SIZE, _LONG_SIZE
from whoosh.util.safe_pickle import UnsafePickleError, safe_load, safe_loads

_log = logging.getLogger(__name__)

_DEF_INDEX_NAME = "MAIN"
_CURRENT_TOC_VERSION = -111


# Exceptions


class LockError(Exception):
    pass


class IndexError(Exception):
    """Generic index error."""


class IndexVersionError(IndexError):
    """Raised when you try to open an index using a format that the current
    version of Whoosh cannot read. That is, when the index you're trying to
    open is either not backward or forward compatible with this version of
    Whoosh.
    """

    def __init__(self, msg, version, release=None):
        Exception.__init__(self, msg)
        self.version = version
        self.release = release


class OutOfDateError(IndexError):
    """Raised when you try to commit changes to an index which is not the
    latest generation.
    """


class EmptyIndexError(IndexError):
    """Raised when you try to work with an index that has no indexed terms."""


class IndexCorruptedError(IndexError):
    """Raised when an index is detected to be corrupted, for example when a
    segment file is missing, empty, or unreadable."""


# Convenience functions


def create_in(dirname, schema, indexname=None):
    """Convenience function to create an index in a directory. Takes care of
    creating a FileStorage object for you.

    :param dirname: the path string of the directory in which to create the
        index.
    :param schema: a :class:`whoosh.fields.Schema` object describing the
        index's fields.
    :param indexname: the name of the index to create; you only need to specify
        this if you are creating multiple indexes within the same storage
        object.
    :returns: :class:`Index`
    """

    from whoosh.filedb.filestore import FileStorage

    if not indexname:
        indexname = _DEF_INDEX_NAME
    storage = FileStorage(dirname)
    return FileIndex.create(storage, schema, indexname)


def open_dir(dirname, indexname=None, readonly=False, schema=None, recover=False):
    """Convenience function for opening an index in a directory. Takes care of
    creating a FileStorage object for you. dirname is the filename of the
    directory in containing the index. indexname is the name of the index to
    create; you only need to specify this if you have multiple indexes within
    the same storage object.

    :param dirname: the path string of the directory in which to create the
        index.
    :param indexname: the name of the index to create; you only need to specify
        this if you have multiple indexes within the same storage object.
    :param recover: if ``True`` and the latest TOC file is corrupted, fall back
        to the newest older generation whose TOC and segment files are still
        readable, and log a warning. The next commit writes a new generation on
        top of it. Default ``False``: a corrupted TOC raises
        :class:`IndexCorruptedError`. Older generations usually survive only
        when a commit was interrupted before cleanup, so recovery is not
        guaranteed.

    .. warning::
        Security: index files are trusted input. The schema, TOC, postings
        and stored fields are unpickled with a restricted unpickler that only
        resolves ``whoosh`` / ``whoosh_modern`` classes and a few harmless
        stdlib and NumPy types; anything
        else raises ``whoosh.util.safe_pickle.UnsafePickleError``. Custom
        analyzers or fields from your own package must be allowed with
        ``whoosh.util.safe_pickle.register_safe_module("mypackage")``. Setting
        ``WHOOSH_NG_UNSAFE_PICKLE=1`` disables the check (unsafe). The
        allowlist does not bound memory use: never open an index directory
        from an untrusted source.
    """

    from whoosh.filedb.filestore import FileStorage

    if indexname is None:
        indexname = _DEF_INDEX_NAME
    storage = FileStorage(dirname, readonly=readonly)
    return FileIndex(storage, schema=schema, indexname=indexname, recover=recover)


def exists_in(dirname, indexname=None):
    """Returns True if dirname contains a Whoosh index.

    :param dirname: the file path of a directory.
    :param indexname: the name of the index. If None, the default index name is
        used.
    """

    if os.path.exists(dirname):
        try:
            ix = open_dir(dirname, indexname=indexname)
            return ix.latest_generation() > -1
        except EmptyIndexError:
            pass

    return False


def exists(storage, indexname=None):
    """Deprecated; use ``storage.index_exists()``.

    :param storage: a store.Storage object.
    :param indexname: the name of the index. If None, the default index name is
        used.
    """

    return storage.index_exists(indexname)


def version_in(dirname, indexname=None):
    """Returns a tuple of (release_version, format_version), where
    release_version is the release version number of the Whoosh code that
    created the index -- e.g. (0, 1, 24) -- and format_version is the version
    number of the on-disk format used for the index -- e.g. -102.

    You should avoid attaching significance to the second number (the index
    version). This is simply a version number for the TOC file and probably
    should not have been exposed in a public interface. The best way to check
    if the current version of Whoosh can open an index is to actually try to
    open it and see if it raises a ``whoosh.index.IndexVersionError`` exception.

    Note that the release and format version are available as attributes on the
    Index object in Index.release and Index.version.

    :param dirname: the file path of a directory containing an index.
    :param indexname: the name of the index. If None, the default index name is
        used.
    :returns: ((major_ver, minor_ver, build_ver), format_ver)
    """

    from whoosh.filedb.filestore import FileStorage

    storage = FileStorage(dirname)
    return version(storage, indexname=indexname)


def version(storage, indexname=None):
    """Returns a tuple of (release_version, format_version), where
    release_version is the release version number of the Whoosh code that
    created the index -- e.g. (0, 1, 24) -- and format_version is the version
    number of the on-disk format used for the index -- e.g. -102.

    You should avoid attaching significance to the second number (the index
    version). This is simply a version number for the TOC file and probably
    should not have been exposed in a public interface. The best way to check
    if the current version of Whoosh can open an index is to actually try to
    open it and see if it raises a ``whoosh.index.IndexVersionError`` exception.

    Note that the release and format version are available as attributes on the
    Index object in Index.release and Index.version.

    :param storage: a store.Storage object.
    :param indexname: the name of the index. If None, the default index name is
        used.
    :returns: ((major_ver, minor_ver, build_ver), format_ver)
    """

    try:
        if indexname is None:
            indexname = _DEF_INDEX_NAME

        ix = storage.open_index(indexname)
        return (ix.release, ix.version)
    except IndexVersionError:
        e = sys.exc_info()[1]
        assert e is not None
        return (None, e.version)  # pyright: ignore[reportAttributeAccessIssue]


# Index base class


class Index:
    """Represents an indexed collection of documents."""

    schema: Any

    def close(self):
        """Closes any open resources held by the Index object itself. This may
        not close all resources being used everywhere, for example by a
        Searcher object.
        """
        pass

    def add_field(self, fieldname, fieldspec):
        """Adds a field to the index's schema.

        :param fieldname: the name of the field to add.
        :param fieldspec: an instantiated :class:`whoosh.fields.FieldType`
            object.
        """

        w = self.writer()
        w.add_field(fieldname, fieldspec)
        w.commit()

    def remove_field(self, fieldname):
        """Removes the named field from the index's schema. Depending on the
        backend implementation, this may or may not actually remove existing
        data for the field from the index. Optimizing the index should always
        clear out existing data for a removed field.
        """

        w = self.writer()
        w.remove_field(fieldname)
        w.commit()

    def latest_generation(self):
        """Returns the generation number of the latest generation of this
        index, or -1 if the backend doesn't support versioning.
        """
        return -1

    def refresh(self):
        """Returns a new Index object representing the latest generation
        of this index (if this object is the latest generation, or the backend
        doesn't support versioning, returns self).

        :returns: :class:`Index`
        """
        return self

    def up_to_date(self):
        """Returns True if this object represents the latest generation of
        this index. Returns False if this object is not the latest generation
        (that is, someone else has updated the index since you opened this
        object).
        """
        return True

    def last_modified(self):
        """Returns the last modified time of the index, or -1 if the backend
        doesn't support last-modified times.
        """
        return -1

    def is_empty(self):
        """Returns True if this index is empty (that is, it has never had any
        documents successfully written to it.
        """
        raise NotImplementedError

    def optimize(self):
        """Optimizes this index, if necessary."""
        pass

    def doc_count_all(self):
        """Returns the total number of documents, DELETED OR UNDELETED,
        in this index.
        """

        r = self.reader()
        try:
            return r.doc_count_all()
        finally:
            r.close()

    def doc_count(self):
        """Returns the total number of UNDELETED documents in this index."""

        r = self.reader()
        try:
            return r.doc_count()
        finally:
            r.close()

    def searcher(self, **kwargs):
        """Returns a Searcher object for this index. Keyword arguments are
        passed to the Searcher object's constructor.

        :rtype: :class:`whoosh.searching.Searcher`
        """

        from whoosh.searching import Searcher

        return Searcher(self.reader(), fromindex=self, **kwargs)

    async def asearch(self, query: Any, **kwargs: Any) -> Any:
        """Async equivalent of searching via ``searcher`` using ``asyncio.to_thread``.

        :param query: a :class:`whoosh.query.Query` object or a query string.
            If a string is provided, it is parsed using the index schema's first
            ``TEXT`` field as the default field.
        :param kwargs: ``weighting`` and ``closereader`` go to :meth:`searcher`;
            the rest (``limit``, ``filter``, ...) go to ``Searcher.search``.
        :returns: search results. Their searcher stays open, so hits can be
            read, and is closed when the results are garbage collected.
        """
        searcher_kwargs = {k: kwargs.pop(k) for k in ("weighting", "closereader") if k in kwargs}

        def run() -> Any:
            # Open, search and register the cleanup in one worker call: if the
            # awaiting task is cancelled, the thread still finishes and the
            # finalizer closes the searcher once the results are dropped.
            searcher = self.searcher(**searcher_kwargs)
            try:
                q = query
                if isinstance(q, str):
                    from whoosh.fields import TEXT
                    from whoosh.qparser import QueryParser

                    default_field = next(
                        (n for n, field in searcher.schema.items() if isinstance(field, TEXT)),
                        None,
                    )
                    if default_field is None:
                        raise ValueError("Schema has no TEXT field to parse query string")
                    q = QueryParser(default_field, schema=searcher.schema).parse(q)
                results = searcher.search(q, **kwargs)
            except BaseException:
                searcher.close()
                raise
            # Results read stored fields through the searcher: keep it open
            # as long as the results live.
            weakref.finalize(results, searcher.close)
            return results

        return await asyncio.to_thread(run)

    async def awriter(self, *args: Any, **kwargs: Any) -> "AsyncWriterContext":
        """Async context manager wrapper around :meth:`writer`.

        The underlying writer is obtained on a worker thread via
        ``asyncio.to_thread`` so the event loop is never blocked.
        """
        return AsyncWriterContext(self, args, kwargs)

    def field_length(self, fieldname):
        """Returns the total length of the field across all documents."""

        r = self.reader()
        try:
            return r.field_length(fieldname)
        finally:
            r.close()

    def max_field_length(self, fieldname):
        """Returns the maximum length of the field across all documents."""

        r = self.reader()
        try:
            return r.max_field_length(fieldname)
        finally:
            r.close()

    def reader(self, reuse=None):
        """Returns an IndexReader object for this index.

        :param reuse: an existing reader. Some implementations may recycle
            resources from this existing reader to create the new reader. Note
            that any resources in the "recycled" reader that are not used by
            the new reader will be CLOSED, so you CANNOT use it afterward.
        :rtype: :class:`whoosh.reading.IndexReader`
        """

        raise NotImplementedError

    def writer(self, **kwargs):
        """Returns an IndexWriter object for this index.

        :rtype: :class:`whoosh.writing.IndexWriter`
        """
        raise NotImplementedError

    def delete_by_term(self, fieldname, text, searcher=None):
        w = self.writer()
        w.delete_by_term(fieldname, text, searcher=searcher)
        w.commit()

    def delete_by_query(self, q, searcher=None):
        w = self.writer()
        w.delete_by_query(q, searcher=searcher)
        w.commit()


# Codec-based index implementation


def clean_files(storage, indexname, gen, segments):
    # Attempts to remove unused index files (called when a new generation
    # is created). If existing Index and/or reader objects have the files
    # open, they may not be deleted immediately (i.e. on Windows) but will
    # probably be deleted eventually by a later call to clean_files.

    current_segment_names = {s.segment_id() for s in segments}
    tocpattern = TOC._pattern(indexname)
    segpattern = TOC._segment_pattern(indexname)

    todelete = set()
    for filename in storage:
        if filename.startswith("."):
            continue
        tocm = tocpattern.match(filename)
        segm = segpattern.match(filename)
        if tocm:
            if int(tocm.group(1)) != gen:
                todelete.add(filename)
        elif segm:
            name = segm.group(1)
            if name not in current_segment_names:
                todelete.add(filename)

    for filename in todelete:
        try:
            storage.delete_file(filename)
        except OSError:
            # Another process still has this file open, I guess
            pass


#: Times FileIndex re-lists the TOC files when the latest one vanished.
_TOC_READ_ATTEMPTS = 10


class FileIndex(Index):
    def __init__(self, storage, schema=None, indexname=_DEF_INDEX_NAME, recover=False):
        from whoosh.filedb.filestore import Storage

        if not isinstance(storage, Storage):
            raise ValueError(f"{storage!r} is not a Storage object")
        if not isinstance(indexname, str):
            raise ValueError(f"indexname {indexname!r} is not a string")

        if schema:
            schema = ensure_schema(schema)

        self.storage = storage
        self._schema = schema
        self.indexname = indexname
        self._recover = bool(recover)
        self._recovered_from = None

        # Try reading the TOC to see if it's possible
        self._read_toc()

    @classmethod
    def create(cls, storage, schema, indexname=_DEF_INDEX_NAME):
        TOC.create(storage, schema, indexname)
        return cls(storage, schema, indexname)

    def __repr__(self):
        return f"{self.__class__.__name__}({self.storage!r}, {self.indexname!r})"

    def close(self):
        pass

    # add_field
    # remove_field

    def latest_generation(self) -> int:  # pyright: ignore[reportIncompatibleMethodOverride]
        return TOC._latest_generation(self.storage, self.indexname)

    # refresh
    # up_to_date

    def last_modified(self):
        gen = self.latest_generation()
        filename = TOC._filename(self.indexname, gen)
        return self.storage.file_modified(filename)

    def is_empty(self):
        return len(self._read_toc().segments) == 0

    def optimize(self, **kwargs):
        w = self.writer(**kwargs)
        w.commit(optimize=True)

    # searcher

    def writer(self, procs=1, **kwargs):
        if procs > 1:
            from whoosh.filedb.filestore import RamStorage

            if isinstance(self.storage, RamStorage):
                raise ValueError(
                    "procs > 1 is not supported with RamStorage (not shareable across processes)"
                )
            from whoosh.multiproc import MpWriter

            return MpWriter(self, procs=procs, **kwargs)
        else:
            from whoosh.writing import SegmentWriter

            return SegmentWriter(self, **kwargs)

    def lock(self, name):
        """Returns a lock object that you can try to call acquire() on to
        lock the index.
        """

        return self.storage.lock(self.indexname + "_" + name)

    def _read_toc(self):
        # A commit deletes the TOC files it supersedes, so the latest
        # generation listed by TOC.read can vanish before it is opened. The
        # file is then gone for good and a newer one exists: list again.
        for attempt in range(_TOC_READ_ATTEMPTS):
            try:
                return TOC.read(self.storage, self.indexname, schema=self._schema)
            except FileNotFoundError:
                if attempt == _TOC_READ_ATTEMPTS - 1:
                    raise
            except IndexCorruptedError:
                if not getattr(self, "_recover", False):
                    raise
                return self._recover_toc()
        raise AssertionError("unreachable")

    def _recover_toc(self):
        """Return the newest readable older generation, or re-raise."""
        latest = TOC._latest_generation(self.storage, self.indexname)
        pattern = TOC._pattern(self.indexname)
        gens = sorted(
            (int(m.group(1)) for m in map(pattern.match, self.storage) if m),
            reverse=True,
        )
        for gen in gens:
            if gen >= latest:
                continue
            try:
                toc = TOC.read(self.storage, self.indexname, gen=gen, schema=self._schema)
                for segment in toc.segments:
                    segment.validate(self.storage)
            except (IndexCorruptedError, OSError):
                continue
            if self._recovered_from != latest:
                self._recovered_from = latest
                _log.warning(
                    "Index %r: TOC generation %d is corrupted; recovered generation %d. "
                    "Commit to repair the index.",
                    self.indexname,
                    latest,
                    gen,
                )
            # Report the corrupted generation number so the next commit writes
            # latest + 1 instead of colliding with the damaged file.
            toc.generation = latest
            return toc
        raise IndexCorruptedError(
            f"Index {self.indexname!r}: TOC generation {latest} is corrupted and no "
            "older readable generation exists"
        )

    def _segments(self):
        return self._read_toc().segments

    def _current_schema(self) -> Any:
        return self._read_toc().schema

    @property
    def schema(self) -> Any:
        return self._current_schema()

    @property
    def release(self):
        return self._read_toc().release

    @property
    def version(self):
        return self._read_toc().version

    @classmethod
    def _reader(cls, storage, schema, segments, generation, reuse=None):
        # Returns a reader for the given segments, possibly reusing already
        # opened readers
        from whoosh.codec.memory import MemSegment
        from whoosh.reading import EmptyReader, MultiReader, SegmentReader

        # Keep only the in-memory segments of the reader being refreshed: they
        # hold a BufferedWriter's uncommitted docs, which are in no TOC yet.
        # On-disk segments missing from the new TOC were merged away and must
        # not be resurrected (double-counted docs, missing files). Reuse of
        # still-valid readers goes through the ``reusable`` dict below.
        if reuse:
            old_segments = reuse.segments() or []
            segments = list(segments) + [
                s for s in old_segments if isinstance(s, MemSegment) and s not in segments
            ]
        reusable = {}
        try:
            if len(segments) == 0:
                # This index has no segments! Return an EmptyReader object,
                # which simply returns empty or zero to every method
                return EmptyReader(schema)

            if reuse:
                # Put all atomic readers in a dictionary
                readers = [r for r, _ in reuse.leaf_readers()]
                reusable = {r.segment(): r for r in readers if r.segment() is not None}

            # Make a function to open readers, which reuses reusable readers.
            # It removes any readers it reuses from the "reusable" dictionary,
            # so later we can close any readers left in the dictionary.
            def segreader(segment):
                if segment in reusable:
                    r = reusable[segment]
                    del reusable[segment]
                    return r
                else:
                    return SegmentReader(storage, schema, segment, generation=generation)

            if len(segments) == 1:
                # This index has one segment, so return a SegmentReader object
                # for the segment
                return segreader(segments[0])
            else:
                # This index has multiple segments, so create a list of
                # SegmentReaders for the segments, then composite them with a
                # MultiReader

                readers = [segreader(segment) for segment in segments]
                return MultiReader(readers, generation=generation)
        finally:
            for r in reusable.values():
                r.close()

    def reader(self, reuse=None):
        retries = 10
        while retries > 0:
            # Read the information from the TOC file
            info = None
            try:
                info = self._read_toc()
                # Validate segment integrity before opening readers so that
                # corrupted indexes fail fast with a clear error (issue #481).
                for segment in info.segments:
                    segment.validate(self.storage)
                return self._reader(
                    self.storage,
                    info.schema,
                    info.segments,
                    info.generation,
                    reuse=reuse,
                )
            except IndexCorruptedError:
                # A concurrent commit may have deleted a segment of the TOC we
                # just read (merge + cleanup): that is not corruption if a newer
                # generation now exists, so re-read it. Genuine corruption of the
                # latest generation is persistent, so don't retry it.
                if info is not None and retries > 1 and self.latest_generation() > info.generation:
                    retries -= 1
                    continue
                raise
            except OSError:
                # Presume that we got a "file not found error" because a writer
                # deleted one of the files just as we were trying to open it,
                # and so retry a few times before actually raising the
                # exception
                e = sys.exc_info()[1]
                assert e is not None
                retries -= 1
                if retries <= 0:
                    raise e
                sleep(0.05)

    def is_corrupted(self):
        """Non-destructively checks whether any segment in the latest index
        generation fails integrity validation.

        :returns: ``True`` if the index is corrupted (a segment is missing,
            empty, or has an invalid block magic), ``False`` otherwise.
        :raises whoosh.index.IndexCorruptedError: if validation itself fails
            in an unexpected way (the index is still considered corrupted).
        """

        try:
            info = self._read_toc()
            for segment in info.segments:
                segment.validate(self.storage)
        except IndexCorruptedError:
            return True
        return False


# TOC class


class TOC:
    """Object representing the state of the index after a commit. Essentially
    a container for the index's schema and the list of segment objects.
    """

    schema: Any
    segments: list
    generation: int
    version: int
    release: str

    def __init__(
        self,
        schema,
        segments,
        generation,
        version=_CURRENT_TOC_VERSION,
        release=__version_string__,
    ):
        self.schema = schema
        self.segments = segments
        self.generation = generation
        self.version = version
        self.release = release

    @classmethod
    def _filename(cls, indexname, gen):
        return f"_{indexname}_{gen}.toc"

    @classmethod
    def _pattern(cls, indexname):
        return re.compile(f"^_{indexname}_([0-9]+).toc$")

    @classmethod
    def _segment_pattern(cls, indexname):
        return re.compile(f"({indexname}_[0-9a-z]+)[.][A-Za-z0-9_.]+")

    @classmethod
    def _latest_generation(cls, storage, indexname):
        pattern = cls._pattern(indexname)

        mx = -1
        for filename in storage:
            m = pattern.match(filename)
            if m:
                mx = max(int(m.group(1)), mx)
        return mx

    @classmethod
    def create(cls, storage, schema, indexname=_DEF_INDEX_NAME):
        schema = ensure_schema(schema)

        # Clear existing files
        prefix = f"_{indexname}_"
        for filename in storage:
            if filename.startswith(prefix):
                storage.delete_file(filename)

        # Write a TOC file with an empty list of segments
        toc = cls(schema, [], 0)
        toc.write(storage, indexname)

    @classmethod
    def read(cls, storage, indexname, gen=None, schema=None):
        if gen is None:
            gen = cls._latest_generation(storage, indexname)
            if gen < 0:
                raise EmptyIndexError(f"Index {indexname!r} does not exist in {storage!r}")

        # Read the content of this index from the .toc file.
        tocfilename = cls._filename(indexname, gen)
        stream = storage.open_file(tocfilename)
        try:
            return cls._read_stream(stream, indexname, gen, schema)
        except (IndexError, UnsafePickleError):
            # IndexError covers version/architecture errors; UnsafePickleError
            # is a security signal. Neither is corruption.
            raise
        except (
            TypeError,
            ValueError,
            EOFError,
            AssertionError,
            struct.error,
            pickle.UnpicklingError,
        ) as e:
            # Why: a TOC truncated or overwritten by a crash/disk fault made the
            # varint/pickle readers fail with opaque TypeError/UnpicklingError
            # deep in the parser. Whoosh never falls back to an older
            # generation, so report the damaged file clearly instead.
            raise IndexCorruptedError(
                f"Index TOC file {tocfilename!r} is corrupted or truncated: {e!r}"
            ) from e
        finally:
            stream.close()

    @classmethod
    def _read_stream(cls, stream, indexname, gen, schema):
        def check_size(name, target):
            sz = stream.read_varint()
            if sz != target:
                raise IndexError(
                    "Index was created on different architecture:"
                    " saved %s = %s, this computer = %s" % (name, sz, target)
                )

        check_size("int", _INT_SIZE)
        check_size("long", _LONG_SIZE)
        check_size("float", _FLOAT_SIZE)

        if stream.read_int() != -12345:
            raise IndexError("Number misread: byte order problem")

        version = stream.read_int()
        release = (stream.read_varint(), stream.read_varint(), stream.read_varint())

        if version != _CURRENT_TOC_VERSION:
            if version in toc_loaders:
                loader = toc_loaders[version]
                schema, segments = loader(stream, gen, schema, version)
            else:
                raise IndexVersionError(f"Can't read format {version}", version)
        else:
            # If the user supplied a schema object with the constructor, don't
            # load the pickled schema from the saved index.
            if schema:
                stream.skip_string()
            else:
                schema = safe_loads(stream.read_string())
            schema = ensure_schema(schema)

            # Generation
            index_gen = stream.read_int()
            assert gen == index_gen

            _ = stream.read_int()  # Unused
            segments = safe_load(stream.file)

        return cls(schema, segments, gen, version=version, release=release)  # pyright: ignore[reportArgumentType]

    def write(self, storage, indexname):
        schema = ensure_schema(self.schema)
        schema.clean()

        # Use a temporary file for atomic write.
        tocfilename = self._filename(indexname, self.generation)
        tempfilename = f"{tocfilename}.{time()}"
        stream = storage.create_file(tempfilename)

        stream.write_varint(_INT_SIZE)
        stream.write_varint(_LONG_SIZE)
        stream.write_varint(_FLOAT_SIZE)
        stream.write_int(-12345)

        stream.write_int(_CURRENT_TOC_VERSION)
        for num in __version__:
            stream.write_varint(num)

        try:
            stream.write_string(pickle.dumps(schema))
        except pickle.PicklingError:
            # Try to narrow down the error to a single field
            for fieldname, field in schema.items():
                try:
                    pickle.dumps(field)
                except pickle.PicklingError:
                    e = sys.exc_info()[1]
                    raise pickle.PicklingError(f"{e} {fieldname}={field!r}")
                except TypeError:
                    e = sys.exc_info()[1]
                    raise TypeError(f"{e} {fieldname}={field!r}")
            # Otherwise, re-raise the original exception
            raise

        stream.write_int(self.generation)
        stream.write_int(0)  # Unused
        stream.write_pickle(self.segments)
        stream.close()

        # Rename temporary file to the proper filename
        storage.rename_file(tempfilename, tocfilename, safe=True)


class AsyncWriterContext:
    """Async context manager wrapper around an :class:`whoosh.index.Index` writer.

    Bridges the synchronous :meth:`Index.writer` to an async ``with`` block
    using ``asyncio.to_thread`` so the event loop is never blocked.
    """

    def __init__(self, index: Index, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        self._index = index
        self._args = args
        self._kwargs = kwargs
        self._writer: Any = None

    async def __aenter__(self) -> Any:
        self._writer = await asyncio.to_thread(self._index.writer, *self._args, **self._kwargs)
        return self._writer

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._writer is not None:
            if exc_type is None:
                await asyncio.to_thread(self._writer.commit)
            else:
                await asyncio.to_thread(self._writer.cancel)
