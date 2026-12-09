"""LibEmbedding-based embedding provider.

Author: dorel14
Version: 2.2.0

Wraps ``libembedding.TextEmbedding`` (or ``libembedding.TextEmbeddingPool``
when ``workers`` is set) behind the ``EmbeddingProvider`` protocol. Models
are downloaded automatically on first use and cached by libembedding.

Model names:
- ``"fast"`` → ``TextEmbedding.from_mode("fast")``
- ``"balanced"`` → ``TextEmbedding.from_mode("balanced")``
- ``"quality"`` → ``TextEmbedding.from_mode("quality")``
- ``"auto"`` → ``libembedding.auto_select_model(profile)``, which
  benchmarks candidate models on this machine (slow: about two minutes).
"""

from __future__ import annotations

import contextlib
import logging
import os
from types import TracebackType
from typing import Any

logger = logging.getLogger(__name__)

LIBEMBEDDING_MODE_PRESETS = {"fast", "balanced", "quality"}
LIBEMBEDDING_AUTO = "auto"
LIBEMBEDDING_AUTO_PROFILES = {"speed", "balanced", "quality"}


class LibEmbeddingProvider:
    """Embedding provider backed by libembedding (CPU-only, zero PyTorch).

    Wraps ``libembedding.TextEmbedding`` behind the ``EmbeddingProvider``
    protocol. Models are downloaded automatically on first use and cached
    by libembedding.

    Attributes:
        _model: The underlying libembedding ``TextEmbedding`` instance, or a
            ``TextEmbeddingPool`` when ``workers`` is set.
        _model_name: The resolved libembedding model identifier.
        _dimension: Expected embedding dimension, inferred from the model.
        selection: The ``ModelSelectionResult`` returned by
            ``auto_select_model`` when ``model_name="auto"``, else None.
    """

    def __init__(
        self,
        model_name: str = "balanced",
        pooling: str = "mean",
        batch_size: int | None = None,
        cache_size: int | None = None,
        threads: int | None = None,
        quantization: str | None = None,
        *,
        truncate_dim: int | None = None,
        cache_dir: str | os.PathLike[str] | None = None,
        offline: bool = False,
        max_length: int | None = None,
        backend: str | None = None,
        show_download_progress: bool = False,
        preferred_quantization: str | None = None,
        workers: int | None = None,
        profile: str = "balanced",
    ) -> None:
        """Initialize the libembedding provider.

        Args:
            model_name: libembedding model identifier or preset name
                (default: ``"balanced"``). Supported presets are
                ``"fast"``, ``"balanced"``, and ``"quality"``, resolved
                via ``TextEmbedding.from_mode()``. ``"auto"`` picks the
                model with ``libembedding.auto_select_model(profile)``,
                which benchmarks models on this machine (about two
                minutes, once per provider).
            pooling: Pooling strategy forwarded to libembedding
                (``"mean"`` or ``"cls"``).
            batch_size: Optional inference batch size. ``None`` keeps
                libembedding's default.
            cache_size: Optional size of libembedding's native LRU embedding
                cache (per worker with ``workers``). ``None`` disables
                caching. Do not also put whoosh-NG's ``EmbeddingCache``
                in front of this provider.
            threads: Optional number of threads for ONNX Runtime. When
                provided, ``OMP_NUM_THREADS`` and ``ORT_NUM_THREADS`` are
                set before loading the model. ``None`` leaves the default.
                With ``workers``, it is the thread count of each worker.
            quantization: Optional quantization mode forwarded to
                libembedding (``"none"``, ``"static"``, ``"dynamic"``,
                ``"fp16"``, ``"auto"``).
            truncate_dim: Optional Matryoshka truncation: keep only the
                first ``truncate_dim`` components of each vector.
            cache_dir: Optional model cache directory.
            offline: If True, never touch the network (model must be cached).
            max_length: Optional maximum token length. ``None`` keeps the
                model default.
            backend: Optional libembedding backend (``"auto"`` by default).
            show_download_progress: Show the model download progress bar.
                Defaults to False because a library should not write to the
                console of the host application (libembedding itself
                defaults to True).
            preferred_quantization: Optional preferred quantization used when
                ``quantization`` selects automatically.
            workers: Optional number of worker sessions. When set, the
                provider uses ``libembedding.TextEmbeddingPool``, which
                spreads ``embed_batch`` over several model sessions for
                bulk indexing throughput. ``0`` lets libembedding pick the
                count with its autotune. ``None`` (default) uses a single
                ``TextEmbedding``. Not combinable with ``backend`` or
                ``preferred_quantization``.
            profile: Use case passed to ``auto_select_model`` when
                ``model_name="auto"``: ``"speed"``, ``"balanced"``
                (default) or ``"quality"``. Ignored otherwise.

        Raises:
            ImportError: If ``libembedding`` is not installed.
            ValueError: If ``model_name`` is an unsupported preset, if
                ``profile``, ``workers`` or ``cache_size`` is invalid, or if
                ``workers`` is combined with ``backend`` or
                ``preferred_quantization``.
        """
        if workers is not None:
            if not isinstance(workers, int) or isinstance(workers, bool) or workers < 0:
                raise ValueError(f"workers must be None or an int >= 0, got {workers!r}")
            unsupported = [
                name
                for name, value in (
                    ("backend", backend),
                    ("preferred_quantization", preferred_quantization),
                )
                if value is not None
            ]
            if unsupported:
                raise ValueError(
                    f"{', '.join(unsupported)} cannot be combined with workers: "
                    "libembedding.TextEmbeddingPool does not support it"
                )
        if cache_size is not None and (
            not isinstance(cache_size, int) or isinstance(cache_size, bool) or cache_size < 0
        ):
            raise ValueError(f"cache_size must be None or an int >= 0, got {cache_size!r}")
        self.selection: Any = None
        resolved = model_name
        if model_name == LIBEMBEDDING_AUTO:
            self.selection = self._auto_select(profile)
            resolved = self.selection.model_code
            if batch_size is None and self.selection.batch_size > 0:
                batch_size = self.selection.batch_size
        elif model_name in LIBEMBEDDING_MODE_PRESETS:
            resolved = self._load_from_mode(model_name)
        self._model_name = resolved
        if threads is not None:
            os.environ["OMP_NUM_THREADS"] = str(threads)
            os.environ["ORT_NUM_THREADS"] = str(threads)
        kwargs: dict[str, Any] = {}
        if pooling:
            kwargs["pooling"] = pooling
        if batch_size is not None:
            kwargs["batch_size"] = batch_size
        if cache_size is not None:
            kwargs["cache_size"] = cache_size
        if quantization is not None:
            kwargs["quantization"] = quantization
        if truncate_dim is not None:
            kwargs["truncate_dim"] = truncate_dim
        if cache_dir is not None:
            kwargs["cache_dir"] = str(cache_dir)
        if offline:
            kwargs["offline"] = True
        if max_length is not None:
            kwargs["max_length"] = max_length
        if backend is not None:
            kwargs["backend"] = backend
        if preferred_quantization is not None:
            kwargs["preferred_quantization"] = preferred_quantization
        kwargs["show_download_progress"] = show_download_progress
        if workers is None:
            self._model = self._load_model(resolved, **kwargs)
        else:
            if threads is not None:
                kwargs["threads_per_worker"] = threads
            self._model = self._load_pool(resolved, workers=workers, **kwargs)
        self._dimension = self._infer_dimension()

    @staticmethod
    def _auto_select(profile: str) -> Any:
        """Pick a model for this machine with ``auto_select_model``.

        Args:
            profile: One of ``"speed"``, ``"balanced"``, ``"quality"``.

        Returns:
            The libembedding ``ModelSelectionResult``.

        Raises:
            ImportError: If ``libembedding`` is not installed.
            ValueError: If ``profile`` is not supported.
            RuntimeError: If libembedding fails to select a model.
        """
        if profile not in LIBEMBEDDING_AUTO_PROFILES:
            raise ValueError(
                f"Unsupported libembedding auto profile: {profile!r}. "
                f"Choose from {sorted(LIBEMBEDDING_AUTO_PROFILES)}."
            )
        try:
            from libembedding import auto_select_model
        except ImportError as exc:
            raise ImportError(
                "LibEmbeddingProvider requires libembedding. "
                "Install with: pip install whoosh-ng[libembedding]"
            ) from exc
        try:
            selection = auto_select_model(use_case=profile)
        except Exception as exc:
            raise RuntimeError(f"libembedding auto_select_model failed: {exc}") from exc
        logger.info(
            "libembedding auto-selected %s (profile=%s, dim=%d)",
            selection.model_code,
            profile,
            selection.dim,
        )
        return selection

    @staticmethod
    def _load_pool(model_name: str, *, workers: int, **kwargs: Any) -> Any:
        """Load a libembedding TextEmbeddingPool.

        Args:
            model_name: libembedding model identifier.
            workers: Number of worker sessions (``0`` = autotune).
            **kwargs: Additional keyword arguments forwarded to
                ``TextEmbeddingPool``.

        Returns:
            A libembedding ``TextEmbeddingPool`` instance.

        Raises:
            ImportError: If ``libembedding`` is not installed.
        """
        try:
            from libembedding import TextEmbeddingPool
        except ImportError as exc:
            raise ImportError(
                "LibEmbeddingProvider requires libembedding. "
                "Install with: pip install whoosh-ng[libembedding]"
            ) from exc
        return TextEmbeddingPool(
            model_name=model_name, workers=workers, autotune=workers == 0, **kwargs
        )

    @staticmethod
    def _load_from_mode(mode: str) -> str:
        """Resolve a preset mode to a model identifier via libembedding.

        Args:
            mode: One of ``"fast"``, ``"balanced"``, ``"quality"``.

        Returns:
            The resolved model identifier string.

        Raises:
            ImportError: If ``libembedding`` is not installed.
            ValueError: If ``mode`` is not a supported preset.
        """
        if mode not in LIBEMBEDDING_MODE_PRESETS:
            raise ValueError(
                f"Unsupported libembedding preset: {mode!r}. "
                f"Choose from {sorted(LIBEMBEDDING_MODE_PRESETS)}."
            )
        try:
            from libembedding import TextEmbedding
        except ImportError as exc:
            raise ImportError(
                "LibEmbeddingProvider requires libembedding. "
                "Install with: pip install whoosh-ng[libembedding]"
            ) from exc
        try:
            return TextEmbedding.from_mode(mode=mode).model_name
        except Exception as exc:
            raise RuntimeError(f"Failed to resolve libembedding preset {mode!r}: {exc}") from exc

    @staticmethod
    def _load_model(model_name: str, **kwargs: Any) -> Any:
        """Load a libembedding TextEmbedding model.

        Args:
            model_name: libembedding model identifier.
            **kwargs: Additional keyword arguments forwarded to
                ``TextEmbedding``.

        Returns:
            A libembedding ``TextEmbedding`` instance.

        Raises:
            ImportError: If ``libembedding`` is not installed.
        """
        try:
            from libembedding import TextEmbedding
        except ImportError as exc:
            raise ImportError(
                "LibEmbeddingProvider requires libembedding. "
                "Install with: pip install whoosh-ng[libembedding]"
            ) from exc
        return TextEmbedding(model_name=model_name, **kwargs)

    def _infer_dimension(self) -> int:
        """Return the embedding dimension.

        Prefers the model's ``dim`` property (already reflects
        ``truncate_dim``); falls back to probing with a short text.

        Returns:
            The embedding dimension.
        """
        dim = getattr(self._model, "dim", None)
        if isinstance(dim, int) and not isinstance(dim, bool) and dim > 0:
            return dim
        try:
            result = self._model.embed(["__whoosh_dim_probe__"])
            first = result[0] if isinstance(result, list) else next(iter(result))
            return len(first.tolist())
        except Exception as exc:
            logger.debug("Failed to infer dimension from libembedding model: %s", exc)
            raise RuntimeError(
                f"Could not infer embedding dimension for model {self._model_name!r}"
            ) from exc

    @property
    def dimension(self) -> int:
        """Return the embedding dimension."""
        return self._dimension

    @property
    def model_name(self) -> str:
        """Return the resolved model name."""
        return self._model_name

    def embed(self, text: str) -> list[float]:
        """Embed a single text.

        Args:
            text: Input text to embed.

        Returns:
            A list of floats representing the embedding vector.
        """
        result = self._model.embed([text])
        first = result[0] if isinstance(result, list) else next(iter(result))
        return [float(x) for x in first.tolist()]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts.

        Args:
            texts: List of input texts to embed.

        Returns:
            A list of embedding vectors.
        """
        if not texts:
            return []
        result = self._model.embed(texts)
        return [[float(x) for x in vec.tolist()] for vec in result]

    def close(self) -> None:
        """Release the underlying native resources. Safe to call repeatedly."""
        model = getattr(self, "_model", None)
        if model is None or getattr(self, "_closed", False):
            return
        self._closed = True
        model.close()

    def __enter__(self) -> LibEmbeddingProvider:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def __del__(self) -> None:
        # Never raise from a finalizer (interpreter shutdown, half-built object).
        with contextlib.suppress(Exception):
            self.close()

    def __repr__(self) -> str:
        return f"LibEmbeddingProvider(model_name={self._model_name!r}, dimension={self._dimension})"
