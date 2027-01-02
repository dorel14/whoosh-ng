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
        workspace = None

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


NNBSP = "\u202f"


async def test_index_page_shows_schema_stats_and_documents(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/index/news")
        schema = user.find(marker="schema").elements.pop()
        assert [row["name"] for row in schema.rows] == ["id", "title"]
        assert schema.rows[0]["traits"] == "indexé, stocké, unique"
        stats = user.find(marker="stats").elements.pop()
        assert [row["name"] for row in stats.rows] == ["id", "title"]
        # "document" + 1200 numbers, minus 0-9: the analyzer drops one-letter terms
        assert stats.rows[1]["distinct"] == f"1{NNBSP}191"
        documents = user.find(marker="documents").elements.pop()
        assert [row["id"] for row in documents.rows] == [str(i) for i in range(20)]
        await user.should_see(f"1–20 sur 1{NNBSP}200")
    backend.close()


async def test_frequent_terms_are_computed_on_demand(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/index/books")
        await user.should_not_see(marker="top-button-id")  # unique key: no button
        await user.should_not_see("document (3)")
        user.find(marker="top-button-title").click()
        with user.scope(marker="top-title"):
            await user.should_see("document (3)")
    assert backend.top_terms("books", "title", limit=1) == [("document", 3.0)]
    backend.close()


async def test_documents_tab_pages_forward_and_back(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/index/news")
        user.find(marker="next").click()
        await user.should_see(f"21–40 sur 1{NNBSP}200")
        rows = user.find(marker="documents").elements.pop().rows
        assert rows[0]["id"] == "20"
        user.find(marker="previous").click()
        await user.should_see(f"1–20 sur 1{NNBSP}200")
    backend.close()


async def test_unknown_index_says_so(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/index/nope")
        await user.should_see(marker="not-found")
        await user.should_not_see(marker="schema")
    backend.close()


async def test_home_card_links_to_the_index_page(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        links = [el for el in user.find(ui.link).elements if el.props.get("href") == "/index/books"]
        assert len(links) == 1
    backend.close()


async def test_datasets_page_lists_datasets_with_their_state(
    indexes_dir: Path, datasets_dir: Path
) -> None:
    backend = LocalBackend.from_paths([indexes_dir], datasets_dir)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/datasets")
        with user.scope(marker="dataset-books"):
            await user.should_see("Valide")
            await user.should_see("csv")
        with user.scope(marker="dataset-broken"):
            await user.should_see("1 problème(s)")
    backend.close()


async def test_dataset_page_shows_source_issues_and_mapping(
    indexes_dir: Path, datasets_dir: Path
) -> None:
    backend = LocalBackend.from_paths([indexes_dir], datasets_dir)
    async with user_simulation(build_root(backend)) as user:
        await user.open("/dataset/books")
        await user.should_see(marker="no-issues")
        await user.should_see("Connecteur : csv")
        mapping = user.find(marker="mapping").elements.pop()
        assert [(r["source"], r["role"]) for r in mapping.rows] == [("id", "id"), ("title", "text")]
        await user.open("/dataset/broken")
        await user.should_see("id_not_in_mapping : id field 'id' is not mapped")
    backend.close()


async def test_unknown_dataset_and_empty_store(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/datasets")
        await user.should_see(marker="empty")
        await user.open("/dataset/nope")
        await user.should_see(marker="not-found")
    backend.close()


async def test_header_links_to_both_sections(indexes_dir: Path) -> None:
    backend = LocalBackend.from_paths([indexes_dir])
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        await user.should_see(marker="nav-indexes")
        await user.should_see(marker="nav-datasets")
    backend.close()
