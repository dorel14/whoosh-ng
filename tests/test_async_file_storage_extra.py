"""Extra tests for AsyncFileStorage edge cases.

Complements ``tests/test_async_storage.py`` with error paths, nested keys,
concurrent access and root-directory handling. Uses ``tmp_path`` so no
state leaks between tests.

Auteur: SoniqueBay Team
Version: 1.0.0
"""

from __future__ import annotations

import asyncio
import os

import pytest

from whoosh_modern.storage.async_file import AsyncFileStorage


@pytest.fixture
def storage(tmp_path) -> AsyncFileStorage:
    return AsyncFileStorage(str(tmp_path / "root"))


class TestInitialisation:
    def test_root_is_stored_as_absolute_path(self, tmp_path, monkeypatch) -> None:
        monkeypatch.chdir(tmp_path)
        provider = AsyncFileStorage("relative_root")
        assert os.path.isabs(provider._root)
        assert provider._root == os.path.abspath("relative_root")

    @pytest.mark.asyncio
    async def test_missing_root_is_created_on_first_write(self, storage: AsyncFileStorage) -> None:
        assert not os.path.exists(storage._root)
        await storage.awrite("first.bin", b"x")
        assert os.path.isdir(storage._root)


class TestReadErrors:
    @pytest.mark.asyncio
    async def test_read_missing_key_raises_file_not_found(self, storage: AsyncFileStorage) -> None:
        with pytest.raises(FileNotFoundError):
            await storage.aread("does/not/exist.bin")

    @pytest.mark.asyncio
    async def test_read_empty_payload_round_trip(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("empty.bin", b"")
        assert await storage.aread("empty.bin") == b""
        assert await storage.aexists("empty.bin") is True


class TestWriteOverwriteAndNesting:
    @pytest.mark.asyncio
    async def test_overwrite_replaces_content(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("k.txt", b"first")
        await storage.awrite("k.txt", b"second and longer")
        assert await storage.aread("k.txt") == b"second and longer"

    @pytest.mark.asyncio
    async def test_nested_key_creates_parent_directories(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("a/b/c/deep.bin", b"deep")
        assert await storage.aread("a/b/c/deep.bin") == b"deep"
        assert await storage.alist_keys() == ["a/b/c/deep.bin"]

    @pytest.mark.asyncio
    async def test_backslash_key_is_normalised(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("dir\\file.bin", b"win")
        assert await storage.aread("dir/file.bin") == b"win"
        assert await storage.aexists("dir\\file.bin") is True

    @pytest.mark.asyncio
    async def test_binary_payload_with_all_byte_values(self, storage: AsyncFileStorage) -> None:
        payload = bytes(range(256)) * 4
        await storage.awrite("bin.dat", payload)
        assert await storage.aread("bin.dat") == payload


class TestDelete:
    @pytest.mark.asyncio
    async def test_delete_missing_key_is_noop(self, storage: AsyncFileStorage) -> None:
        await storage.adelete("never_written.txt")
        assert await storage.aexists("never_written.txt") is False

    @pytest.mark.asyncio
    async def test_delete_nested_key_keeps_siblings(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("d/one.bin", b"1")
        await storage.awrite("d/two.bin", b"2")
        await storage.adelete("d/one.bin")
        assert await storage.alist_keys() == ["d/two.bin"]

    @pytest.mark.asyncio
    async def test_delete_twice_is_safe(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("twice.bin", b"x")
        await storage.adelete("twice.bin")
        await storage.adelete("twice.bin")
        assert await storage.aexists("twice.bin") is False


class TestListKeys:
    @pytest.mark.asyncio
    async def test_list_keys_on_missing_root_returns_empty(self, tmp_path) -> None:
        provider = AsyncFileStorage(str(tmp_path / "absent"))
        assert await provider.alist_keys() == []

    @pytest.mark.asyncio
    async def test_list_keys_is_sorted(self, storage: AsyncFileStorage) -> None:
        for key in ("z.txt", "a.txt", "m/b.txt"):
            await storage.awrite(key, b"v")
        assert await storage.alist_keys() == ["a.txt", "m/b.txt", "z.txt"]


class TestConcurrency:
    @pytest.mark.asyncio
    async def test_concurrent_writes_to_distinct_keys(self, storage: AsyncFileStorage) -> None:
        keys = [f"part_{i:02d}.bin" for i in range(20)]
        await asyncio.gather(*(storage.awrite(k, k.encode()) for k in keys))
        results = await asyncio.gather(*(storage.aread(k) for k in keys))
        assert results == [k.encode() for k in keys]
        assert await storage.alist_keys() == sorted(keys)

    @pytest.mark.asyncio
    async def test_concurrent_reads_of_same_key(self, storage: AsyncFileStorage) -> None:
        await storage.awrite("shared.bin", b"same")
        results = await asyncio.gather(*(storage.aread("shared.bin") for _ in range(10)))
        assert set(results) == {b"same"}
