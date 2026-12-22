"""Declarative enrichment profiles and re-enrichment on change (ENR-6)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.enrichment import (
    EnrichmentProfile,
    JobStatus,
    profile_writer_factory,
    reenrich,
)

from .test_runner import Env

CONFIG = {
    "enrichment": {
        "shop": {
            "name": "shop",
            "version": 2,
            "fields": ["body"],
            "dense": {"model": "m1", "batch_size": 16},
            "sparse": {"model": "s1"},
        },
        "logs": {"fields": ["body"], "dense": {"model": "m1"}, "sparse": {"enabled": False}},
    }
}


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = Env(tmp_path)
    yield e
    e.app.close()


def _profile(**kw: object) -> EnrichmentProfile:
    data = {"name": "shop", "fields": ["body"], "dense": {"model": "m1"}, **kw}
    return EnrichmentProfile.model_validate(data)


def test_config_section_loads_and_validates() -> None:
    cfg = WhooshNGConfig.model_validate(CONFIG)
    shop, logs = cfg.enrichment["shop"], cfg.enrichment["logs"]
    assert shop.kinds == ("dense", "sparse")
    assert shop.profile_version == "shop@2"
    assert shop.model_revisions == {"dense": "m1", "sparse": "s1"}
    assert shop.dense is not None
    assert shop.dense.batch_size == 16
    assert logs.kinds == ("dense",)
    assert WhooshNGConfig().enrichment == {}
    for bad in ({"fields": []}, {"fields": ["a"], "name": "a@b"}, {"fields": ["a"], "x": 1},
                {"fields": ["a"], "dense": {"batch_size": 0}}):  # fmt: skip
        with pytest.raises(ValidationError):
            EnrichmentProfile.model_validate(bad)


def test_writer_records_profile_and_model_per_kind(env: Env) -> None:
    p = EnrichmentProfile.model_validate(CONFIG["enrichment"]["shop"])
    w = profile_writer_factory(env.outbox, p, index_id="ix")(env.app.index, "id")
    with w:
        w.add_document({"id": "a", "body": "alpha"})
    tasks = [t for s in JobStatus for t in env.outbox.list_by_status(s)]
    assert {(t.key.kind, t.key.model_revision, t.key.profile_version) for t in tasks} == {
        ("dense", "m1", "shop@2"),
        ("sparse", "s1", "shop@2"),
    }


def test_reenrich_on_model_change_without_reindex(env: Env) -> None:
    p = _profile()
    with profile_writer_factory(env.outbox, p, index_id="ix")(env.app.index, "id") as w:
        w.add_batch([{"id": k, "body": k * 3} for k in "abc"])
    env.runner(model_id="m1").run_until_idle()
    assert reenrich(env.outbox, "ix", p) == 0  # nothing changed
    new = _profile()
    assert new.dense is not None
    new.dense.model = "m2"
    assert reenrich(env.outbox, "ix", new, batch=2) == 3  # batched
    assert reenrich(env.outbox, "ix", new) == 0  # resumable
    env.runner(model_id="m2").run_until_idle()
    rec = env.vectors.get("ix", "a", "dense")
    assert rec is not None
    assert (rec.model_id, rec.generation) == ("m2", 2)
    with pytest.raises(ValueError, match="not enabled"):
        reenrich(env.outbox, "ix", new, kind="sparse")


def test_reenrich_on_profile_version_change(env: Env) -> None:
    p = _profile(version=1)
    with profile_writer_factory(env.outbox, p, index_id="ix")(env.app.index, "id") as w:
        w.add_document({"id": "a", "body": "alpha"})
    env.runner(model_id="m1").run_until_idle()
    p2 = _profile(version=2)
    assert reenrich(env.outbox, "ix", p2) == 1
    (task,) = env.outbox.list_by_status(JobStatus.READY)
    assert (task.key.profile_version, task.key.generation) == ("shop@2", 2)
    env.runner(model_id="m1").run_until_idle()
    assert reenrich(env.outbox, "ix", p2) == 0


def test_enabled_kind_needs_model() -> None:
    import pydantic

    from whoosh_modern.enrichment.profile import KindSettings

    with pytest.raises(pydantic.ValidationError):
        KindSettings()
    assert KindSettings(enabled=False).model == ""
