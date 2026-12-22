"""Embedding provider protocols.

:class:`EmbeddingProvider` is the synchronous protocol every provider
implements. :class:`AsyncEmbeddingProvider` is its awaitable counterpart, and
:class:`AsyncEmbeddingAdapter` turns any synchronous provider into one by
running it in a worker thread, so an event loop is never blocked by a model.

Author: dorel14
Version: 1.2.0
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Sequence
from concurrent.futures import Executor
from typing import Any, Protocol, runtime_checkable

__all__ = ["AsyncEmbeddingAdapter", "AsyncEmbeddingProvider", "EmbeddingProvider", "embed_batch"]


class EmbeddingProvider(Protocol):
    """Protocol for embedding providers.

    Providers take a text string and return a vector embedding.
    """

    def embed(self, text: str) -> Sequence[float]:
        """Embed the given text into a vector.

        Args:
            text: The text to embed.

        Returns:
            A sequence of floats representing the embedding vector.
        """
        ...

    def embed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        """Embed several texts; the default loops over :meth:`embed`.

        Providers with a native batch API override it. Providers that only
        define ``embed`` and do not subclass this protocol are served by
        :func:`embed_batch`.

        Args:
            texts: The texts to embed.

        Returns:
            One embedding vector per text, in order.
        """
        return [self.embed(text) for text in texts]


def embed_batch(provider: Any, texts: Sequence[str]) -> list[Sequence[float]]:
    """Embed ``texts`` with ``provider.embed_batch``, or one ``embed`` call per text."""
    batch = getattr(provider, "embed_batch", None)
    if batch is not None:
        return list(batch(texts))
    return [provider.embed(text) for text in texts]


@runtime_checkable
class AsyncEmbeddingProvider(Protocol):
    """Awaitable counterpart of :class:`EmbeddingProvider`."""

    async def aembed(self, text: str) -> Sequence[float]:
        """Embed the given text into a vector.

        Args:
            text: The text to embed.

        Returns:
            A sequence of floats representing the embedding vector.
        """
        ...

    async def aembed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        """Embed several texts.

        Args:
            texts: The texts to embed.

        Returns:
            One embedding vector per text, in order.
        """
        ...


class AsyncEmbeddingAdapter:
    """Expose a synchronous embedding provider as an :class:`AsyncEmbeddingProvider`.

    Each call runs the provider in a worker thread. The provider must be safe
    to call from several threads when calls overlap; limit concurrency with a
    single-worker ``executor`` otherwise.

    Args:
        provider: The synchronous provider (anything with ``embed``; when it
            also has ``embed_batch`` that method serves :meth:`aembed_batch`).
        executor: Executor running the calls; default the event loop's
            default executor (``asyncio.to_thread``).
    """

    def __init__(self, provider: Any, executor: Executor | None = None) -> None:
        self._provider = provider
        self._executor = executor

    @property
    def provider(self) -> Any:
        """The wrapped synchronous provider."""
        return self._provider

    async def _run(self, func: Any, *args: Any) -> Any:
        if self._executor is None:
            return await asyncio.to_thread(func, *args)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, functools.partial(func, *args))

    async def aembed(self, text: str) -> Sequence[float]:
        """Embed ``text`` in a worker thread.

        Args:
            text: The text to embed.

        Returns:
            The embedding vector returned by the provider's ``embed``.
        """
        return await self._run(self._provider.embed, text)

    async def aembed_batch(self, texts: Sequence[str]) -> list[Sequence[float]]:
        """Embed ``texts`` in one worker-thread call.

        Args:
            texts: The texts to embed.

        Returns:
            One vector per text, in order (from ``embed_batch`` when the
            provider has it, else one ``embed`` call per text).
        """
        return await self._run(self._embed_batch_sync, list(texts))

    def _embed_batch_sync(self, texts: list[str]) -> list[Sequence[float]]:
        batch = getattr(self._provider, "embed_batch", None)
        if batch is not None:
            return list(batch(texts))
        return [self._provider.embed(text) for text in texts]
