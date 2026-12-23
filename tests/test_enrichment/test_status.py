"""ENR-7: queue status, pause/resume, metrics and HTTP routes."""

from __future__ import annotations

import pytest

from whoosh_modern.enrichment import (
    EnrichmentMetrics,
    JobIdempotencyKey,
    SqliteEnrichmentStore,
)

T = [1000.0]


@pytest.fixture
def store(tmp_path):
    T[0] = 1000.0
    return SqliteEnrichmentStore(tmp_path / "e.sqlite", clock=lambda: T[0])


def _job(store, doc, kind="dense", index="ix"):
    task = store.enqueue(JobIdempotencyKey(index, doc, 1, kind, "m", "p"), "h")
    store.reconcile(lambda _i, _d: "h", index)
    return task


def test_status_counts_age_progress(store):
    a, _b = _job(store, "a"), _job(store, "b")
    (c,) = store.claim("w", 1)
    store.complete(c.job_id, "w")
    T[0] += 30
    (q,) = store.status("ix")
    assert (q.kind, q.depth, q.failed, q.progress, q.paused) == ("dense", 1, 0, 0.5, False)
    assert q.counts == {"done": 1, "ready": 1}
    assert q.total == 2
    assert q.oldest_ready_age == 30
    assert q.report().state == "running"
    assert q.report().type == "enrichment.dense"
    assert store.status("other") == []
    assert a is not None


def test_pause_blocks_claim_not_enqueue(store):
    _job(store, "a")
    store.pause("ix", "sparse")
    assert not store.is_paused("ix", "dense")
    assert store.is_paused("ix", "sparse")
    store.pause("ix")
    _job(store, "b")
    assert store.claim("w", 5) == []
    assert store.status("ix")[0].paused
    assert store.status("ix")[0].report().state == "paused"
    store.resume("ix", "sparse")
    assert store.is_paused("ix", "dense")
    store.resume("ix")
    assert len(store.claim("w", 5)) == 2


def test_failed_errors_and_retry(store):
    _job(store, "a")
    (c,) = store.claim("w", 1)
    store.fail(c.job_id, "w", "boom", retry=False)
    (q,) = store.status()
    assert q.failed == 1
    assert q.errors == ("boom",)
    assert q.report().state == "failed"
    assert q.report().to_dict()["errors"] == ["boom"]
    assert store.requeue_failed("ix") == 1
    assert store.status()[0].depth == 1


def test_metrics_noop_and_registry():
    prom = pytest.importorskip("prometheus_client")
    reg = prom.CollectorRegistry()
    m = EnrichmentMetrics(reg)
    m.record("ix", "dense", {"claimed": 3, "done": 2, "retried": 1}, 0.5, 4)
    EnrichmentMetrics(reg)  # same registry twice must not raise
    assert (
        reg.get_sample_value("whoosh_enrichment_completed_total", {"index": "ix", "kind": "dense"})
        == 2
    )
    assert (
        reg.get_sample_value("whoosh_enrichment_queue_depth", {"index": "ix", "kind": "dense"}) == 4
    )
    assert (
        reg.get_sample_value("whoosh_enrichment_batch_size_count", {"index": "ix", "kind": "dense"})
        == 1
    )
    off = EnrichmentMetrics(reg)
    off.enabled = False
    off.record("ix", "dense", {"claimed": 1}, 0.1, 0)  # no-op


def test_runner_updates_metrics(tmp_path, store):
    prom = pytest.importorskip("prometheus_client")
    from whoosh.fields import ID, TEXT, Schema
    from whoosh.filedb.filestore import RamStorage
    from whoosh_modern.enrichment import EnrichmentRunner, SqliteVectorStore

    ix = RamStorage().create_index(
        Schema(id=ID(stored=True, unique=True), t=TEXT(stored=True), enr_hash=ID(stored=True))
    )
    with ix.writer() as w:
        w.add_document(id="a", t="x", enr_hash="h")

    class P:
        dimension = 2
        model_name = "m"

        def embed(self, _t):
            return [0.0, 1.0]

    _job(store, "a")
    reg = prom.CollectorRegistry()
    r = EnrichmentRunner(
        ix,
        store,
        SqliteVectorStore(store.path),
        P(),
        index_id="ix",
        fields=["t"],
        metrics=EnrichmentMetrics(reg),
        backoff_base=0,
    )
    r.run_until_idle()
    lab = {"index": "ix", "kind": "dense"}
    assert reg.get_sample_value("whoosh_enrichment_requests_total", lab) == 1
    assert reg.get_sample_value("whoosh_enrichment_completed_total", lab) == 1
    assert reg.get_sample_value("whoosh_enrichment_queue_depth", lab) == 0


def test_http_routes(store):
    pytest.importorskip("fastapi")
    from fastapi import Header, HTTPException
    from fastapi.testclient import TestClient

    from whoosh.fields import ID, Schema
    from whoosh.filedb.filestore import RamStorage
    from whoosh_fastapi import create_app

    def auth(x_key=Header(None)):  # noqa: B008
        if x_key != "k":
            raise HTTPException(401)

    ix = RamStorage().create_index(Schema(id=ID(stored=True)))
    _job(store, "a")
    base = "/api/v1/enrichment"
    c = TestClient(create_app(ix, enrichment=store, auth=auth))
    assert c.get(f"{base}/status").status_code == 401
    h = {"x-key": "k"}
    body = c.get(f"{base}/status", headers=h).json()
    assert body["queues"][0]["depth"] == 1
    assert body["jobs"][0]["state"] == "running"
    assert c.post(f"{base}/pause", params={"index_id": "ix"}, headers=h).json()["paused"] is True
    assert c.get(f"{base}/status", headers=h).json()["jobs"][0]["state"] == "paused"
    assert c.post(f"{base}/resume", params={"index_id": "ix"}, headers=h).json()["paused"] is False
    assert (
        c.post(f"{base}/retry-failed", params={"index_id": "ix"}, headers=h).json()["requeued"] == 0
    )
    assert TestClient(create_app(ix)).get(f"{base}/status").status_code == 404
