"""Tests for LibEmbeddingProvider."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from whoosh_modern.embeddings.libembedding_provider import LibEmbeddingProvider


def test_libembedding_provider_init_defaults() -> None:
    """Test LibEmbeddingProvider initializes with default preset."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.from_mode.return_value.model_name = "BAAI/bge-small-en-v1.5"
        mock_cls.return_value.embed.return_value = np.array([[0.0] * 384])
        provider = LibEmbeddingProvider()
        assert provider.model_name == "BAAI/bge-small-en-v1.5"
        assert provider.dimension == 384


def test_libembedding_provider_init_with_preset() -> None:
    """Test LibEmbeddingProvider resolves 'fast' preset via from_mode."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.from_mode.return_value.model_name = "fast-model"
        mock_cls.return_value.embed.return_value = np.array([[0.0] * 384])
        provider = LibEmbeddingProvider(model_name="fast")
        assert provider.model_name == "fast-model"
        mock_cls.from_mode.assert_called_once_with(mode="fast")


def test_libembedding_provider_init_with_model_name() -> None:
    """Test LibEmbeddingProvider uses model name directly when not a preset."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.embed.return_value = np.array([[0.0] * 256])
        provider = LibEmbeddingProvider(model_name="custom/model")
        assert provider.model_name == "custom/model"
        mock_cls.assert_called_once_with(
            model_name="custom/model",
            pooling="mean",
            quantization="auto",
            show_download_progress=False,
        )


def test_libembedding_provider_quantization_none_defers_to_library() -> None:
    """quantization=None forwards no quantization argument to libembedding."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.embed.return_value = np.array([[0.0] * 256])
        LibEmbeddingProvider(model_name="custom/model", quantization=None)
        mock_cls.assert_called_once_with(
            model_name="custom/model",
            pooling="mean",
            show_download_progress=False,
        )


def test_libembedding_provider_embed() -> None:
    """Test embed returns a list of floats with the correct dimension."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_model = MagicMock()
        mock_model.embed.return_value = np.array([[0.1, 0.2, 0.3, 0.4]])
        mock_cls.return_value = mock_model
        provider = LibEmbeddingProvider.__new__(LibEmbeddingProvider)
        provider._model = mock_model
        provider._model_name = "test-model"
        provider._dimension = 4
        vector = provider.embed("hello world")
        assert isinstance(vector, list)
        assert len(vector) == 4
        assert all(isinstance(v, float) for v in vector)


def test_libembedding_provider_embed_batch() -> None:
    """Test embed_batch returns one vector per input text."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_model = MagicMock()
        mock_model.embed.return_value = np.array([[0.1, 0.2], [0.3, 0.4]])
        mock_cls.return_value = mock_model
        provider = LibEmbeddingProvider.__new__(LibEmbeddingProvider)
        provider._model = mock_model
        provider._model_name = "test-model"
        provider._dimension = 2
        vectors = provider.embed_batch(["hello", "world"])
        assert len(vectors) == 2
        assert all(len(v) == 2 for v in vectors)
        assert all(isinstance(x, float) for v in vectors for x in v)


def test_libembedding_provider_embed_batch_empty() -> None:
    """Test embed_batch with empty input returns an empty list."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value = MagicMock()
        provider = LibEmbeddingProvider.__new__(LibEmbeddingProvider)
        provider._model = mock_cls.return_value
        provider._model_name = "test-model"
        provider._dimension = 4
        assert provider.embed_batch([]) == []


def test_libembedding_provider_repr() -> None:
    """Test the string representation of the provider."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.embed.return_value = np.array([[0.0] * 384])
        provider = LibEmbeddingProvider(model_name="balanced")
        r = repr(provider)
        assert "LibEmbeddingProvider" in r
        assert "dimension=384" in r


def test_libembedding_provider_invalid_preset() -> None:
    """Test that an invalid preset raises ValueError from _load_from_mode."""
    with pytest.raises(ValueError, match="Unsupported libembedding preset"):
        LibEmbeddingProvider._load_from_mode("invalid-preset")


def test_libembedding_provider_missing_libembedding() -> None:
    """Test that ImportError is raised when libembedding is not installed."""
    with (
        patch.dict("sys.modules", {"libembedding": None}),
        pytest.raises(ImportError, match="requires libembedding"),
    ):
        LibEmbeddingProvider(model_name="balanced")


def test_libembedding_provider_forwards_new_options() -> None:
    """New keyword-only options are forwarded to TextEmbedding."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.dim = 128
        LibEmbeddingProvider(
            model_name="custom/model",
            truncate_dim=128,
            cache_dir="/tmp/models",
            offline=True,
            max_length=256,
            backend="cpu",
            show_download_progress=True,
            preferred_quantization="fp16",
        )
        mock_cls.assert_called_once_with(
            model_name="custom/model",
            pooling="mean",
            quantization="auto",
            truncate_dim=128,
            cache_dir="/tmp/models",
            offline=True,
            max_length=256,
            backend="cpu",
            show_download_progress=True,
            preferred_quantization="fp16",
        )


def test_libembedding_provider_dimension_from_dim_without_probe() -> None:
    """``dimension`` uses the model ``dim`` and does not embed a probe text."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.dim = 128
        provider = LibEmbeddingProvider(model_name="custom/model")
        assert provider.dimension == 128
        mock_cls.return_value.embed.assert_not_called()


def test_libembedding_provider_close_and_context_manager() -> None:
    """close() is idempotent and the context manager closes the model."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.dim = 8
        with LibEmbeddingProvider(model_name="custom/model") as provider:
            assert provider.dimension == 8
        provider.close()
        provider.__del__()
        mock_cls.return_value.close.assert_called_once_with()


def test_libembedding_provider_del_never_raises() -> None:
    """A failing close() must not propagate from the finalizer."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.dim = 8
        mock_cls.return_value.close.side_effect = RuntimeError("boom")
        provider = LibEmbeddingProvider(model_name="custom/model")
        provider.__del__()


def test_workers_uses_text_embedding_pool() -> None:
    """workers loads a TextEmbeddingPool with per-worker threads and cache."""
    with (
        patch("libembedding.TextEmbedding") as single_cls,
        patch("libembedding.TextEmbeddingPool") as pool_cls,
    ):
        pool_cls.return_value.dim = 384
        pool_cls.return_value.embed.return_value = [np.array([1.0, 2.0])]
        provider = LibEmbeddingProvider(
            model_name="custom/model", workers=3, threads=2, cache_size=128
        )
        single_cls.assert_not_called()
        pool_cls.assert_called_once_with(
            model_name="custom/model",
            workers=3,
            autotune=False,
            pooling="mean",
            quantization="auto",
            cache_size=128,
            show_download_progress=False,
            threads_per_worker=2,
        )
        assert provider.dimension == 384
        assert provider.embed_batch(["a"]) == [[1.0, 2.0]]
        provider.close()
        pool_cls.return_value.close.assert_called_once()


def test_workers_zero_enables_pool_autotune() -> None:
    """workers=0 delegates the worker count to libembedding's autotune."""
    with patch("libembedding.TextEmbeddingPool") as pool_cls:
        pool_cls.return_value.dim = 384
        LibEmbeddingProvider(model_name="custom/model", workers=0)
        assert pool_cls.call_args.kwargs["workers"] == 0
        assert pool_cls.call_args.kwargs["autotune"] is True


@pytest.mark.parametrize("workers", [-1, True, "2", 1.5])
def test_workers_invalid_value_raises(workers: int) -> None:
    """Negative, boolean or non-int workers is rejected before loading anything."""
    with (
        patch("libembedding.TextEmbeddingPool") as pool_cls,
        pytest.raises(ValueError, match="workers"),
    ):
        LibEmbeddingProvider(model_name="custom/model", workers=workers)
    pool_cls.assert_not_called()


def test_workers_forwards_backend_and_preferred_quantization() -> None:
    """TextEmbeddingPool (libembedding-ng >= 2.1) receives backend and preferred_quantization."""
    with patch("libembedding.TextEmbeddingPool") as pool_cls:
        pool_cls.return_value.dim = 384
        LibEmbeddingProvider(
            model_name="custom/model",
            workers=2,
            backend="onnx",
            preferred_quantization="int8",
        )
    kwargs = pool_cls.call_args.kwargs
    assert kwargs["workers"] == 2
    assert kwargs["backend"] == "onnx"
    assert kwargs["preferred_quantization"] == "int8"


@pytest.mark.parametrize("cache_size", [-1, True, "100", 1.5])
def test_invalid_cache_size_raises(cache_size: object) -> None:
    """A negative, boolean or non-int native cache size is rejected."""
    with (
        patch("libembedding.TextEmbedding") as mock_cls,
        pytest.raises(ValueError, match="cache_size"),
    ):
        LibEmbeddingProvider(model_name="custom/model", cache_size=cache_size)  # type: ignore[arg-type]
    mock_cls.assert_not_called()


def _selection(batch_size: int = 32) -> MagicMock:
    selection = MagicMock()
    selection.model_code = "Xenova/all-MiniLM-L6-v2"
    selection.dim = 384
    selection.batch_size = batch_size
    return selection


def test_auto_model_uses_auto_select_model() -> None:
    """model_name='auto' loads the model and batch size libembedding picks."""
    with (
        patch("libembedding.auto_select_model", return_value=_selection()) as select,
        patch("libembedding.TextEmbedding") as mock_cls,
    ):
        mock_cls.return_value.dim = 384
        provider = LibEmbeddingProvider(model_name="auto", profile="speed")
        select.assert_called_once_with(use_case="speed")
        assert provider.model_name == "Xenova/all-MiniLM-L6-v2"
        assert provider.selection is select.return_value
        assert mock_cls.call_args.kwargs["batch_size"] == 32


def test_auto_model_keeps_explicit_batch_size() -> None:
    """An explicit batch_size wins over the auto-selected one."""
    with (
        patch("libembedding.auto_select_model", return_value=_selection()),
        patch("libembedding.TextEmbedding") as mock_cls,
    ):
        mock_cls.return_value.dim = 384
        LibEmbeddingProvider(model_name="auto", batch_size=8)
        assert mock_cls.call_args.kwargs["batch_size"] == 8


def test_auto_model_invalid_profile_raises() -> None:
    """An unknown auto profile is rejected without benchmarking."""
    with (
        patch("libembedding.auto_select_model") as select,
        pytest.raises(ValueError, match="profile"),
    ):
        LibEmbeddingProvider(model_name="auto", profile="fast")
    select.assert_not_called()


def test_auto_model_failure_is_wrapped() -> None:
    """A libembedding selection error surfaces as RuntimeError."""
    with (
        patch("libembedding.auto_select_model", side_effect=OSError("no hw")),
        pytest.raises(RuntimeError, match="auto_select_model"),
    ):
        LibEmbeddingProvider(model_name="auto")


def test_explicit_model_has_no_selection() -> None:
    """selection stays None unless model_name='auto'."""
    with patch("libembedding.TextEmbedding") as mock_cls:
        mock_cls.return_value.dim = 384
        assert LibEmbeddingProvider(model_name="custom/model").selection is None
