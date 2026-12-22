"""Declarative enrichment profiles (ENR-6).

An :class:`EnrichmentProfile` says, for one source, which kinds are enriched
(``dense``, ``sparse``), with which model, on which fields and in which batch
size. ``name@version`` is recorded in the outbox ``profile_version`` column, so
queued work stays reproducible. Profiles load from the ``enrichment:`` section
of the configuration (one profile per source name).

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from whoosh.index import Index
from whoosh_modern.enrichment.protocols import EnrichmentDispatcher, EnrichmentStore
from whoosh_modern.enrichment.writer import EnrichingBatchWriter

__all__ = ["EnrichmentProfile", "KindSettings", "profile_writer_factory", "reenrich"]


class KindSettings(BaseModel):
    """Settings of one enrichment kind.

    Attributes:
        enabled: Whether the kind is requested for each document.
        model: Model id, recorded as the job's ``model_revision``.
        batch_size: Documents per runner batch.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    model: str = ""
    batch_size: int = Field(default=32, ge=1)

    @model_validator(mode="after")
    def _model_when_enabled(self) -> KindSettings:
        if self.enabled and not self.model:
            raise ValueError("an enabled kind needs a model id")
        return self


class EnrichmentProfile(BaseModel):
    """What to enrich for one source, and how.

    Attributes:
        name: Profile name.
        version: Bump it to re-enrich with the same models after a change of fields.
        fields: Fields whose text is enriched and hashed (shared by all kinds).
        dense: Dense settings, or ``None`` to skip the kind.
        sparse: Sparse settings, or ``None`` to skip the kind.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = "default"
    version: int = Field(default=1, ge=1)
    fields: list[str] = Field(min_length=1)
    dense: KindSettings | None = None
    sparse: KindSettings | None = None

    @field_validator("name")
    @classmethod
    def _no_at(cls, value: str) -> str:
        if not value or "@" in value:
            raise ValueError("name must be non-empty and must not contain '@'")
        return value

    def settings(self, kind: str) -> KindSettings | None:
        """Return the settings of ``kind`` if it is enabled, else ``None``."""
        found: KindSettings | None = {"dense": self.dense, "sparse": self.sparse}.get(kind)
        return found if found is not None and found.enabled else None

    @property
    def kinds(self) -> tuple[str, ...]:
        """Enabled kinds, dense first."""
        return tuple(k for k in ("dense", "sparse") if self.settings(k))

    @property
    def profile_version(self) -> str:
        """The ``name@version`` string stored in the outbox."""
        return f"{self.name}@{self.version}"

    @property
    def model_revisions(self) -> dict[str, str]:
        """Model id of each enabled kind."""
        return {k: s.model for k in self.kinds if (s := self.settings(k))}


def profile_writer_factory(
    store: EnrichmentStore,
    profile: EnrichmentProfile,
    *,
    index_id: str,
    dispatcher: EnrichmentDispatcher | None = None,
    **writer_kwargs: Any,
) -> Callable[[Index, str], EnrichingBatchWriter]:
    """Return a ``writer_factory`` for ``SyncManager`` that enqueues with ``profile``.

    Synced adds, updates and deletes then feed the outbox with the profile's
    kinds, models and ``profile_version``.
    """

    def factory(index: Index, id_field: str) -> EnrichingBatchWriter:
        return EnrichingBatchWriter(
            index,
            store,
            index_id=index_id,
            fields=profile.fields,
            unique_field=id_field,
            kinds=profile.kinds,
            dispatcher=dispatcher,
            model_revision=profile.model_revisions,
            profile_version=profile.profile_version,
            **writer_kwargs,
        )

    return factory


def reenrich(
    store: Any,
    index_id: str,
    profile: EnrichmentProfile,
    *,
    kind: str | None = None,
    batch: int = 1000,
) -> int:
    """Requeue the documents enriched under another model or profile version.

    Calls ``store.reprocess`` per enabled kind (or only ``kind``), ``batch``
    documents at a time, until nothing is left. The text is not reindexed.
    Idempotent: a repeated or interrupted call resumes where it stopped.
    Only ``DONE`` documents are requeued; a job still queued keeps its profile.

    Returns:
        The number of jobs created.
    """
    total = 0
    for k in (kind,) if kind else profile.kinds:
        if (cfg := profile.settings(k)) is None:
            raise ValueError(f"kind {k!r} is not enabled in profile {profile.name!r}")
        while n := store.reprocess(
            index_id, cfg.model, kind=k, limit=batch, profile_version=profile.profile_version
        ):
            total += n
    return total
