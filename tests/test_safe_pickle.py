"""Tests for restricted unpickling of index schema and TOC files.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import io
import os
import pickle
from pathlib import Path

import pytest

from whoosh import fields, index
from whoosh.analysis import (
    FancyAnalyzer,
    KeywordAnalyzer,
    LanguageAnalyzer,
    NgramAnalyzer,
    SimpleAnalyzer,
    StandardAnalyzer,
    StemmingAnalyzer,
    Tokenizer,
)
from whoosh.util import safe_pickle
from whoosh.util.safe_pickle import UnsafePickleError, register_safe_module, safe_loads


class _Evil:
    """Harmless payload: unpickling would call os.getcwd."""

    def __reduce__(self):
        return (os.getcwd, ())


class _PrintEvil:
    def __reduce__(self):
        return (print, ("pwned",))


def _full_schema() -> fields.Schema:
    return fields.Schema(
        a=fields.TEXT(analyzer=StemmingAnalyzer(), stored=True),
        b=fields.TEXT(analyzer=LanguageAnalyzer("fr")),
        c=fields.TEXT(analyzer=NgramAnalyzer(2, 4)),
        d=fields.KEYWORD(commas=True, scorable=True),
        e=fields.ID(stored=True),
        f=fields.NUMERIC(int, stored=True),
        g=fields.NUMERIC(float),
        h=fields.DATETIME,
        i=fields.BOOLEAN,
        j=fields.STORED,
        k=fields.NGRAMWORDS(2, 3),
        m=fields.TEXT(analyzer=FancyAnalyzer()),
        n=fields.TEXT(analyzer=SimpleAnalyzer()),
        o=fields.TEXT(analyzer=StandardAnalyzer()),
        p=fields.TEXT(analyzer=KeywordAnalyzer()),
    )


def test_roundtrip_all_field_types(tmp_path: Path) -> None:
    schema = _full_schema()
    ix = index.create_in(str(tmp_path), schema)
    with ix.writer() as w:
        w.add_document(a="hello worlds", e="1", f=3)
    ix2 = index.open_dir(str(tmp_path))
    assert sorted(ix2.schema.names()) == sorted(schema.names())
    with ix2.searcher() as s:
        assert s.doc_count() == 1


def test_roundtrip_modern_fields(tmp_path: Path) -> None:
    from whoosh_modern.fields import SEARCH_AS_YOU_TYPE

    schema = fields.Schema(id=fields.ID(stored=True), t=SEARCH_AS_YOU_TYPE())
    index.create_in(str(tmp_path), schema)
    assert "t" in index.open_dir(str(tmp_path)).schema.names()


def test_rejects_malicious_pickle() -> None:
    for payload in (_Evil(), _PrintEvil()):
        with pytest.raises(UnsafePickleError, match="register_safe_module"):
            safe_loads(pickle.dumps(payload))


def test_rejects_reexported_stdlib_via_whoosh_module() -> None:
    data = pickle.dumps(os.getcwd)  # builtin os function: posix.getcwd
    with pytest.raises(UnsafePickleError):
        safe_loads(data)
    # dotted attribute walk through a trusted module is refused too
    crafted = b"\x80\x04\x8c\x0cwhoosh.index\x94\x8c\x07os.path\x94\x93."
    with pytest.raises(UnsafePickleError):
        safe_loads(crafted)


def test_open_dir_rejects_crafted_schema(tmp_path: Path, monkeypatch) -> None:
    schema = fields.Schema(id=fields.ID(stored=True))
    index.create_in(str(tmp_path), schema)
    toc = next(tmp_path.glob("_MAIN_*.toc"))
    good = pickle.dumps(schema)
    evil = pickle.dumps(_Evil())
    raw = toc.read_bytes()
    # The schema is stored as varint-length + bytes; same-length payload not needed
    # when we rewrite the length prefix, so just locate and replace the pickle.
    assert good in raw
    idx = raw.index(good)
    # varint length prefix sits right before the pickle (lengths < 16384 -> 1-2 bytes)
    for n in (1, 2):
        prefix = raw[idx - n : idx]
        if _varint(len(good)) == prefix:
            new = raw[: idx - n] + _varint(len(evil)) + evil + raw[idx + len(good) :]
            break
    else:  # pragma: no cover
        pytest.fail("could not locate schema length prefix")
    toc.write_bytes(new)
    with pytest.raises(UnsafePickleError, match="getcwd"):
        index.open_dir(str(tmp_path))


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


class _CustomTokenizer(Tokenizer):
    def __call__(self, value, **kwargs):  # pragma: no cover - never run
        return iter(())


def test_register_safe_module_allows_custom_class(monkeypatch) -> None:
    monkeypatch.setattr(safe_pickle, "_SAFE_PREFIXES", list(safe_pickle._SAFE_PREFIXES))
    data = pickle.dumps(_CustomTokenizer())
    with pytest.raises(UnsafePickleError):
        safe_loads(data)
    register_safe_module(__name__)
    assert isinstance(safe_loads(data), _CustomTokenizer)


def test_register_safe_module_refuses_dangerous() -> None:
    with pytest.raises(ValueError, match="refusing|non-empty"):
        register_safe_module("os")
    with pytest.raises(ValueError, match="refusing|non-empty"):
        register_safe_module("")


def test_env_opt_out(monkeypatch, caplog) -> None:
    data = pickle.dumps(_Evil())
    with pytest.raises(UnsafePickleError):
        safe_loads(data)
    monkeypatch.setenv("WHOOSH_NG_UNSAFE_PICKLE", "1")
    monkeypatch.setattr(safe_pickle, "_warned_unsafe", False)
    with caplog.at_level("WARNING"):
        assert safe_loads(data) == os.getcwd()
        safe_pickle.safe_load(io.BytesIO(data))
    assert sum("WITHOUT restrictions" in r.message for r in caplog.records) == 1


@pytest.mark.parametrize(
    ("module", "name"),
    [("whoosh.index", "create_in"), ("whoosh_modern.application", "SearchApplication.build")],
)
def test_rejects_function_outside_text_packages(module: str, name: str) -> None:
    """Built-in trusted packages only expose classes and text-processing functions.

    ``whoosh.index.create_in`` writes to disk: REDUCE must not be able to call it.
    """
    payload = b"\x80\x04c" + f"{module}\n{name}\n".encode() + b"."
    with pytest.raises(UnsafePickleError):
        safe_loads(payload)


def test_allows_stemmer_function_reference() -> None:
    """Stemmer functions referenced by analyzers stay loadable."""
    from whoosh.lang.porter import stem

    assert safe_loads(pickle.dumps(stem)) is stem


def test_python2_builtin_names_are_remapped() -> None:
    """Whoosh 2.7 pickles (protocol 2) reference ``__builtin__.long``."""
    payload = b"\x80\x02c__builtin__\nlong\nq\x00."
    assert safe_loads(payload) is int
    with pytest.raises(UnsafePickleError):
        safe_loads(b"\x80\x02c__builtin__\neval\nq\x00.")
    with pytest.raises(UnsafePickleError):
        safe_loads(b"\x80\x02cos\nsystem\nq\x00.")


def test_numpy_arrays_and_scalars_allowed() -> None:
    """Arrays and scalars stored in STORED/VECTOR fields stay loadable."""
    np = pytest.importorskip("numpy")
    for obj in (np.array([1.0, 2.0], dtype="float32"), np.array([[1, 2]], dtype="uint8")):
        for proto in (2, 4, 5):
            out = safe_loads(pickle.dumps(obj, proto))
            assert out.dtype == obj.dtype
            assert (out == obj).all()
    assert safe_loads(pickle.dumps(np.float32(1.5))) == np.float32(1.5)


class _StoredObject:
    """Custom object stored in a STORED field (module not trusted)."""

    def __init__(self, value: int) -> None:
        self.value = value


def test_stored_fields_use_restricted_unpickler(monkeypatch) -> None:
    """Stored values go through the allowlist: NumPy and stdlib load, custom types need opt-in."""
    import datetime

    np = pytest.importorskip("numpy")
    from whoosh.filedb.filestore import RamStorage

    monkeypatch.setattr(safe_pickle, "_SAFE_PREFIXES", list(safe_pickle._SAFE_PREFIXES))
    schema = fields.Schema(id=fields.ID(stored=True), raw=fields.STORED)
    ix = RamStorage().create_index(schema)
    with ix.writer() as w:
        w.add_document(
            id="1", raw={"v": np.array([1.0], dtype="float32"), "d": datetime.date(2020, 1, 1)}
        )
        w.add_document(id="2", raw=_StoredObject(7))
    with ix.searcher() as s:
        assert s.stored_fields(0)["raw"]["d"] == datetime.date(2020, 1, 1)
        with pytest.raises(UnsafePickleError):
            s.stored_fields(1)
        register_safe_module(__name__)
        assert s.stored_fields(1)["raw"].value == 7
