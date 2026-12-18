"""Tests that ``ConfigEngine.build()`` wires the engines into a working application."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from whoosh_modern.config.engine import ConfigEngine
from whoosh_modern.config.engines import embedding as embedding_module


class _FakeEmbedder:
    """Deterministic 3-d embedder: cats and dogs point in different directions."""

    dimension = 3

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, text: str) -> list[float]:
        self.calls += 1
        lowered = text.lower()
        return [float("cat" in lowered), float("dog" in lowered), 0.1]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


@pytest.fixture
def csv_path(tmp_path: Path) -> Path:
    path = tmp_path / "docs.csv"
    path.write_text(
        "id,title,content\n1,a,the cat sleeps\n2,b,the dog barks\n3,c,a cat and a dog\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> _FakeEmbedder:
    fake = _FakeEmbedder()
    monkeypatch.setattr(embedding_module.EmbeddingEngine, "build", lambda self: fake)
    return fake


def _config(tmp_path: Path, csv_path: Path, **extra: Any) -> dict[str, Any]:
    return {
        "data_source": {"type": "csv", "path": str(csv_path), "id_field": "id"},
        "storage": {"type": "file", "path": str(tmp_path / "index")},
        "fields": {
            "id": {"type": "id", "stored": True},
            "content": {"type": "text", "stored": True},
        },
        "embedding": {"provider": "onnx"},
        **extra,
    }


def _build(config: dict[str, Any]) -> Any:
    (Path(config["storage"]["path"])).mkdir(parents=True, exist_ok=True)
    engine = ConfigEngine()
    engine.merge(config)
    return engine.build().build()


class TestVectorEngineWiring:
    def test_no_vector_block_means_no_provider(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path))
        assert app.vector_provider is None
        with pytest.raises(RuntimeError, match="vector provider"):
            app.hybrid_search("cat")

    def test_provider_is_filled_and_used(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path, vector={"provider": "numpy"}))
        provider = app.vector_provider
        assert provider is not None
        hits = provider.search([1.0, 0.0, 0.1], k=3)
        assert {h.doc_id for h in hits} == {"1", "2", "3"}

        # A text query for "dog" and a query vector pointing at "cat": the
        # fused ranking contains documents from both sides.
        results = app.hybrid_search("dog", limit=3, query_vector=[1.0, 0.0, 0.1])
        ids = [r.doc_id for r in results]
        assert "2" in ids
        assert "1" in ids

    def test_rebuild_does_not_duplicate_vectors(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path, vector={"provider": "numpy"}))
        app.build()  # a second build reloads the vectors
        hits = app.vector_provider.search([1.0, 0.0, 0.1], k=10)
        ids = [h.doc_id for h in hits]
        assert sorted(ids) == ["1", "2", "3"]  # each document once

    def test_query_vector_defaults_to_embedding_of_query(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path, vector={"provider": "numpy"}))
        before = embedder.calls
        app.hybrid_search("cat", limit=3)
        assert embedder.calls == before + 1


class TestPluginEngineWiring:
    def test_components_are_registered_on_the_plugin_manager(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path, vector={"provider": "numpy"}))
        manager = app.plugin_manager
        assert manager is not None
        assert manager.get_vector_provider("default") is app.vector_provider
        assert manager.get_embedding("default") is embedder

    def test_manager_is_empty_without_components(self, tmp_path: Path, csv_path: Path) -> None:
        config = _config(tmp_path, csv_path)
        del config["embedding"]
        app = _build(config)
        assert app.plugin_manager is not None
        assert app.plugin_manager.list_vector_providers() == []
        assert app.plugin_manager.list_embeddings() == []


class TestSearcherEngineWiring:
    def test_configured_weighting_is_applied(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        for name in ("BM25F", "TFIDF"):
            config = _config(tmp_path / name, csv_path)
            config["search"] = {"searcher": {"weighting": name}}
            app = _build(config)
            assert app._searcher is not None  # pyright: ignore[reportPrivateUsage]
            assert app._searcher.weighting == name  # pyright: ignore[reportPrivateUsage]
            assert len(app.search("cat")) == 2
            searcher = app._current_searcher()  # pyright: ignore[reportPrivateUsage]
            assert type(searcher.weighting).__name__.replace("_", "") == name


class TestAPIEngineWiring:
    def test_build_api_serves_the_configured_index(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        pytest.importorskip("fastapi")
        pytest.importorskip("httpx")
        from fastapi.testclient import TestClient

        engine = ConfigEngine()
        engine.merge(_config(tmp_path, csv_path))
        (tmp_path / "index").mkdir()
        api = engine.build_api(max_limit=5)
        assert api.state.search_application is engine.build()
        client = TestClient(api)
        assert client.get("/api/v1/health").status_code == 200
        response = client.post("/api/v1/search", json={"q": "cat", "limit": 3})
        assert response.status_code == 200
        assert response.json()["total"] == 2
        # The max_limit option reached create_app.
        assert client.post("/api/v1/search", json={"q": "cat", "limit": 50}).status_code == 422


class TestQueryExpansionBlock:
    @pytest.fixture
    def synonym_csv(self, tmp_path: Path) -> Path:
        path = tmp_path / "syn.csv"
        path.write_text(
            "id,title,content\n1,a,the cat sleeps\n2,b,a feline naps\n3,c,dogs bark\n",
            encoding="utf-8",
        )
        return path

    def _app(self, tmp_path: Path, csv: Path, **expansion: Any) -> Any:
        return _build(
            _config(
                tmp_path,
                csv,
                query_expansion={"enabled": True, "synonyms": {"cat": ["feline"]}, **expansion},
            )
            | {"embedding": None}
        )

    def test_expand_true_adds_synonyms(self, tmp_path: Path, synonym_csv: Path) -> None:
        app = self._app(tmp_path, synonym_csv)
        assert {h["id"] for h in app.search("cat")} == {"1"}
        results = app.search("cat", expand=True)
        assert {h["id"] for h in results} >= {"1", "2"}
        assert results.expansion is not None

    @pytest.mark.parametrize("preset", ["fast", "precise", "semantic", "aggressive"])
    def test_every_preset_builds(self, tmp_path: Path, synonym_csv: Path, preset: str) -> None:
        app = self._app(tmp_path / preset, synonym_csv, preset=preset)
        assert len(app.search("cat", expand=True)) >= 1

    def test_default_true_expands_without_the_keyword(
        self, tmp_path: Path, synonym_csv: Path
    ) -> None:
        app = self._app(tmp_path, synonym_csv, default=True)
        assert {h["id"] for h in app.search("cat")} >= {"1", "2"}
        assert {h["id"] for h in app.search("cat", expand=False)} == {"1"}

    def test_without_block_expand_is_not_accepted(self, tmp_path: Path, synonym_csv: Path) -> None:
        app = _build(_config(tmp_path, synonym_csv) | {"embedding": None})
        with pytest.raises(TypeError):
            app.search("cat", expand=True)

    def test_disabled_block_does_nothing(self, tmp_path: Path, synonym_csv: Path) -> None:
        app = _build(
            _config(tmp_path, synonym_csv, query_expansion={"enabled": False}) | {"embedding": None}
        )
        assert app._expansion is None  # pyright: ignore[reportPrivateUsage]

    def test_semantic_preset_needs_synonyms(self) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError, match="synonyms"):
            ConfigEngine().merge({"query_expansion": {"enabled": True, "preset": "semantic"}})

    def test_unknown_field_is_rejected_at_build(self, tmp_path: Path, synonym_csv: Path) -> None:
        with pytest.raises(ValueError, match="not in the index schema"):
            self._app(tmp_path, synonym_csv, field="nope")

    def test_non_text_field_is_rejected_at_build(self, tmp_path: Path, synonym_csv: Path) -> None:
        with pytest.raises(ValueError, match="must be a TEXT field"):
            self._app(tmp_path, synonym_csv, field="id")

    def test_yaml_block(self, tmp_path: Path, synonym_csv: Path) -> None:
        pytest.importorskip("yaml")
        index = tmp_path / "index"
        index.mkdir()
        cfg = tmp_path / "whoosh-ng.yml"
        cfg.write_text(
            f"""
data_source: {{type: csv, path: '{synonym_csv.as_posix()}', id_field: id}}
storage: {{type: file, path: '{index.as_posix()}'}}
fields:
  id: {{type: id, stored: true}}
  content: {{type: text, stored: true}}
query_expansion:
  enabled: true
  preset: precise
  synonyms:
    cat: [feline]
""",
            encoding="utf-8",
        )
        engine = ConfigEngine()
        engine.load(cfg)
        app = engine.build().build()
        assert {h["id"] for h in app.search("cat", expand=True)} >= {"1", "2"}


class TestCacheBlock:
    def test_memory_cache_wraps_the_embedding_provider(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        from whoosh_modern.cache import MemoryCacheBackend
        from whoosh_modern.embeddings.caching import CachingEmbeddingProvider

        app = _build(
            _config(tmp_path, csv_path, cache={"backend": "memory", "maxsize": 10, "ttl": 60})
        )
        provider = app._embedding_provider  # pyright: ignore[reportPrivateUsage]
        assert isinstance(provider, CachingEmbeddingProvider)
        assert isinstance(provider._backend, MemoryCacheBackend)  # pyright: ignore[reportPrivateUsage]
        assert provider.dimension == 3
        # Indexing 3 documents embedded them once each; the cache is filled.
        assert provider.stats()["size"] == 3
        calls = embedder.calls
        provider.embed("the cat sleeps")
        assert embedder.calls == calls  # served from the cache

    def test_namespace_is_applied(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path, cache={"namespace": "tenant-a"}))
        assert app._embedding_provider._namespace == "tenant-a"  # pyright: ignore[reportPrivateUsage]

    def test_without_block_the_provider_is_not_wrapped(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        app = _build(_config(tmp_path, csv_path))
        assert app._embedding_provider is embedder  # pyright: ignore[reportPrivateUsage]

    def test_cache_block_without_embedding_is_harmless(
        self, tmp_path: Path, csv_path: Path
    ) -> None:
        config = _config(tmp_path, csv_path, cache={"backend": "memory"})
        del config["embedding"]
        app = _build(config)
        assert app._embedding_provider is None  # pyright: ignore[reportPrivateUsage]

    def test_redis_block_without_embedding_needs_no_redis(
        self, tmp_path: Path, csv_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(__import__("sys").modules, "redis", None)
        config = _config(tmp_path, csv_path, cache={"backend": "redis"})
        del config["embedding"]
        assert _build(config)._embedding_provider is None  # pyright: ignore[reportPrivateUsage]

    def test_redis_without_package_names_the_extra(
        self,
        tmp_path: Path,
        csv_path: Path,
        embedder: _FakeEmbedder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setitem(__import__("sys").modules, "redis", None)
        with pytest.raises(ImportError, match=r"whoosh-ng\[redis\]"):
            _build(_config(tmp_path, csv_path, cache={"backend": "redis"}))

    def test_invalid_values_are_rejected(self) -> None:
        from pydantic import ValidationError

        for bad in ({"backend": "disk"}, {"maxsize": 0}, {"ttl": -1}):
            with pytest.raises(ValidationError):
                ConfigEngine().merge({"cache": bad})

    def test_redis_backend_from_config(
        self, tmp_path: Path, csv_path: Path, embedder: _FakeEmbedder
    ) -> None:
        import os

        url = os.environ.get("WHOOSH_NG_REDIS_URL")
        if not url:
            pytest.skip("WHOOSH_NG_REDIS_URL is not set")
        pytest.importorskip("redis")
        from whoosh_modern.cache import RedisCacheBackend

        namespace = f"cfg-test-{tmp_path.name}"
        app = _build(
            _config(
                tmp_path,
                csv_path,
                cache={"backend": "redis", "redis_url": url, "namespace": namespace},
            )
        )
        provider = app._embedding_provider  # pyright: ignore[reportPrivateUsage]
        try:
            assert isinstance(provider._backend, RedisCacheBackend)  # pyright: ignore[reportPrivateUsage]
            assert embedder.calls >= 3
            calls = embedder.calls
            provider.embed("the cat sleeps")
            assert embedder.calls == calls
        finally:
            provider._backend.clear()  # pyright: ignore[reportPrivateUsage]


def test_concurrent_build_returns_one_application(tmp_path: Path, csv_path: Path) -> None:
    import threading

    config = _config(tmp_path, csv_path)
    del config["embedding"]
    engine = ConfigEngine()
    engine.merge(config)
    apps: list[Any] = []
    threads = [threading.Thread(target=lambda: apps.append(engine.build())) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({id(app) for app in apps}) == 1
