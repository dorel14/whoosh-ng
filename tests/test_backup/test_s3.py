"""Tests for ``S3Destination`` with an in-memory fake client (BKP-4)."""

from __future__ import annotations

import io
import os
import time
from datetime import UTC, datetime, timezone
from pathlib import Path

import pytest

from whoosh import fields
from whoosh.index import create_in
from whoosh_modern.backup import (
    DestinationError,
    S3Destination,
    apply_retention,
    backup_index,
    list_backups,
    restore_index,
    verify_backup,
)
from whoosh_modern.backup.app_state import resolve_destination

SCHEMA = fields.Schema(id=fields.ID(stored=True), body=fields.TEXT(stored=True))


class _FakeError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """Dict-backed subset of the boto3 S3 client."""

    def __init__(self) -> None:
        self.objs: dict[str, tuple[bytes, datetime]] = {}
        self.uploads: list[str] = []
        self.page_size = 3

    def _put(self, key: str, data: bytes) -> None:
        self.objs[key] = (data, datetime.now(UTC))

    def upload_fileobj(self, fh, Bucket, Key):  # noqa: N803
        self.uploads.append(Key)
        self._put(Key, fh.read())

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None):  # noqa: N803
        if IfNoneMatch == "*" and Key in self.objs:
            raise _FakeError("PreconditionFailed")
        self._put(Key, Body)

    def get_object(self, Bucket, Key):  # noqa: N803
        if Key not in self.objs:
            raise _FakeError("NoSuchKey")
        return {"Body": io.BytesIO(self.objs[Key][0])}

    def head_object(self, Bucket, Key):  # noqa: N803
        if Key not in self.objs:
            raise _FakeError("404")
        return {"LastModified": self.objs[Key][1]}

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.objs.pop(Key, None)

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):  # noqa: N803
        keys = sorted(k for k in self.objs if k.startswith(Prefix))
        for i in range(0, max(len(keys), 1), self.page_size):
            yield {"Contents": [{"Key": k} for k in keys[i : i + self.page_size]]}


@pytest.fixture
def s3() -> FakeS3:
    return FakeS3()


@pytest.fixture
def dest(s3: FakeS3) -> S3Destination:
    return S3Destination("bkt", "pre/fix/", client=s3)


def _commit(ix, tag: str) -> None:
    with ix.writer() as w:
        for i in range(10):
            w.add_document(id=f"{tag}-{i}", body=f"hello {tag} {i}")


def _ix(tmp_path: Path):
    p = tmp_path / "src"
    p.mkdir()
    return create_in(str(p), SCHEMA)


def test_basic_ops(dest: S3Destination, s3: FakeS3) -> None:
    with dest.open_write("a/b.bin") as fh:
        fh.write(b"hello")
    assert "pre/fix/a/b.bin" in s3.objs
    assert dest.exists("a/b.bin")
    assert not dest.exists("a/zz")
    assert dest.open_read("a/b.bin").read() == b"hello"
    assert dest.mtime("a/b.bin") == pytest.approx(time.time(), abs=5)
    dest.delete("a/b.bin")
    dest.delete("a/b.bin")
    assert not dest.exists("a/b.bin")
    with pytest.raises(DestinationError):
        dest.open_read("a/b.bin")
    with pytest.raises(DestinationError):
        dest.mtime("a/b.bin")
    with pytest.raises(DestinationError):
        dest.exists("../x")


def test_failed_write_leaves_nothing(dest: S3Destination, s3: FakeS3) -> None:
    with pytest.raises(RuntimeError), dest.open_write("k"):  # noqa: PT012
        raise RuntimeError
    assert not s3.objs


def test_upload_error_wrapped(dest: S3Destination, s3: FakeS3, monkeypatch) -> None:
    monkeypatch.setattr(
        s3, "upload_fileobj", lambda *a, **k: (_ for _ in ()).throw(OSError("boom"))
    )
    with pytest.raises(DestinationError), dest.open_write("k") as fh:
        fh.write(b"x")


def test_list_paginated(dest: S3Destination) -> None:
    for i in range(8):
        with dest.open_write(f"k/{i}") as fh:
            fh.write(b"x")
    with dest.open_write("other") as fh:
        fh.write(b"x")
    assert dest.list("k/") == [f"k/{i}" for i in range(8)]
    assert len(dest.list()) == 9


def test_lock(dest: S3Destination, s3: FakeS3) -> None:
    with dest.lock():
        assert "pre/fix/.lock" in s3.objs
        assert ".lock" not in dest.list()
        with pytest.raises(DestinationError), dest.lock(timeout=0.3):
            pass
    assert not s3.objs
    s3.objs["pre/fix/.lock"] = (b"", datetime.fromtimestamp(time.time() - 600, UTC))
    with dest.lock(timeout=1):
        pass


def test_roundtrip_incremental_and_failure(
    tmp_path: Path, dest: S3Destination, s3: FakeS3, monkeypatch
) -> None:
    ix = _ix(tmp_path)
    _commit(ix, "a")
    m1 = backup_index(ix, dest)
    first = set(s3.uploads)
    _commit(ix, "b")
    s3.uploads.clear()
    m2 = backup_index(ix, dest)
    new_objects = [k for k in s3.uploads if "/objects/" in k]
    assert 0 < len(new_objects) < len(m2.files)
    assert not first & set(new_objects)
    verify_backup(dest, m1.backup_id)
    out = tmp_path / "out"
    restore_index(dest, m2.backup_id, out)
    assert (out / "MAIN_1.toc").exists() or any(out.iterdir())

    # a failure while uploading leaves no manifest of the new backup
    _commit(ix, "c")
    before = set(s3.objs)
    real = s3.upload_fileobj

    def flaky(fh, Bucket, Key):  # noqa: N803
        if "/objects/" in Key:
            raise OSError("net down")
        real(fh, Bucket, Key)

    monkeypatch.setattr(s3, "upload_fileobj", flaky)
    with pytest.raises(Exception):  # noqa: B017, PT011
        backup_index(ix, dest)
    assert {k for k in s3.objs if k.endswith("manifest.json")} == {
        k for k in before if k.endswith("manifest.json")
    }
    assert len(list_backups(dest)) == 2
    verify_backup(dest, m2.backup_id)


def test_retention_gc(tmp_path: Path, dest: S3Destination, s3: FakeS3) -> None:
    ix = _ix(tmp_path)
    _commit(ix, "a")
    m1 = backup_index(ix, dest)
    _commit(ix, "b")
    m2 = backup_index(ix, dest)
    apply_retention(dest, keep_last=1, grace=0)
    assert [m.backup_id for m in list_backups(dest)] == [m2.backup_id]
    verify_backup(dest, m2.backup_id)
    assert m1.backup_id not in {k.split("/")[2] for k in s3.objs if "manifest" in k}


def test_resolve_s3_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    import whoosh_modern.backup.s3 as mod

    seen = {}
    monkeypatch.setattr(mod.S3Destination, "__init__", lambda self, b, p="": seen.update(b=b, p=p))
    resolve_destination("s3://my-bucket/a/b", None)
    assert seen == {"b": "my-bucket", "p": "a/b"}


@pytest.mark.skipif(os.environ.get("WHOOSH_NG_RUN_S3_TESTS") != "1", reason="real S3 opt-in")
def test_real_s3_roundtrip(tmp_path: Path) -> None:
    # Endpoint and credentials come from the boto3 chain (AWS_ENDPOINT_URL for MinIO).
    bucket = os.environ["WHOOSH_NG_S3_BUCKET"]
    d = S3Destination(bucket, f"whoosh-ng-test/{time.time_ns()}")
    try:
        with d.open_write("k") as fh:
            fh.write(b"x")
        assert d.open_read("k").read() == b"x"
        assert d.mtime("k") > 0
        d.delete("k")
        assert not d.exists("k")

        # the conditional put refuses a second lock
        with d.lock(timeout=5), pytest.raises(DestinationError), d.lock(timeout=0.5):
            pass

        ix = _ix(tmp_path)
        _commit(ix, "a")
        m1 = backup_index(ix, d)
        _commit(ix, "b")
        m2 = backup_index(ix, d)
        verify_backup(d, m2.backup_id)
        restore_index(d, m2.backup_id, tmp_path / "out")
        assert [m.backup_id for m in list_backups(d)] == [m1.backup_id, m2.backup_id]
        assert apply_retention(d, keep_last=1, grace=0) == [m1.backup_id]
        verify_backup(d, m2.backup_id)
    finally:
        for key in d.list():
            d.delete(key)
