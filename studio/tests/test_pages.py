"""Studio pages, driven by NiceGUI's simulated user (no browser)."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui
from nicegui.testing import user_simulation

from whoosh_ng_studio import IndexSummary, LocalBackend, build_root, theme


async def test_home_lists_indexes_with_counts(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        theme.apply()
        await user.open("/")
        await user.should_see("Search Studio")
        await user.should_see(marker="index-books")
        with user.scope(marker="index-news"):
            await user.should_see("1\u202f200 documents")
            await user.should_see("id, title")
    backend.close()


async def test_home_without_index_explains_how_to_start() -> None:
    class Empty:
        def indexes(self) -> list[IndexSummary]:
            return []

        def close(self) -> None:
            pass

    async with user_simulation(build_root(Empty())) as user:
        await user.open("/")
        await user.should_see(marker="empty")
        await user.should_not_see(kind=ui.card)


async def test_backend_error_is_shown_not_raised() -> None:
    class Broken:
        def indexes(self) -> list[IndexSummary]:
            raise OSError("disk gone")

        def close(self) -> None:
            pass

    async with user_simulation(build_root(Broken())) as user:
        await user.open("/")
        await user.should_see("Impossible de lire les index : disk gone")
