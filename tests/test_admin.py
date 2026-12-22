"""Tests for whoosh_admin plugin."""

import os
import tempfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
import httpx  # noqa: E402

from whoosh import fields  # noqa: E402
from whoosh.index import create_in, open_dir  # noqa: E402
from whoosh_admin import create_admin_app  # noqa: E402


def _build_index() -> str:
    schema = fields.Schema(title=fields.TEXT(stored=True), content=fields.TEXT(stored=True))
    tmp = tempfile.mkdtemp()
    ix = create_in(tmp, schema)
    with ix.writer() as w:
        w.add_document(title="Hello", content="world one")
        w.add_document(title="Foo", content="bar two")
    return tmp


@pytest.fixture
def app():
    tmp = _build_index()
    with pytest.warns(UserWarning, match="without authentication"):
        application = create_admin_app(open_dir(tmp))
    yield application
    application.state.searchers.close()  # release index files (Windows)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)


@pytest.mark.asyncio
async def test_admin_index_page(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/admin/")
        assert resp.status_code == 200
        assert "Whoosh-NG Admin" in resp.text


@pytest.mark.asyncio
async def test_admin_stats_endpoint(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/admin/stats")
        assert resp.status_code == 200
        body = resp.json()
        assert "index_stats" in body


@pytest.mark.asyncio
async def test_admin_explore_endpoint(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/admin/explore")
        assert resp.status_code == 200
        body = resp.json()
        assert "documents" in body


def _client(index_dir: str, **kwargs):
    from fastapi.testclient import TestClient

    return TestClient(create_admin_app(open_dir(index_dir), **kwargs))


def _deny() -> None:
    from fastapi import HTTPException

    raise HTTPException(status_code=401, detail="nope")


def test_admin_warns_without_auth() -> None:
    tmp = _build_index()
    with pytest.warns(UserWarning, match="without authentication"):
        create_admin_app(open_dir(tmp))


def test_admin_no_warning_with_auth() -> None:
    import warnings

    tmp = _build_index()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        create_admin_app(open_dir(tmp), auth=lambda: None)


@pytest.mark.parametrize("path", ["/admin/", "/admin/stats", "/admin/schema", "/admin/synonyms"])
def test_admin_auth_rejects_get(path: str) -> None:
    client = _client(_build_index(), auth=_deny)
    assert client.get(path).status_code == 401


def test_admin_auth_rejects_post() -> None:
    client = _client(_build_index(), auth=_deny, allow_write=True)
    assert client.post("/admin/query", json={"q": "x"}).status_code == 401
    assert client.post("/admin/synonyms", json={"word": "a", "synonyms": ["b"]}).status_code == 401


def test_admin_auth_accepts() -> None:
    client = _client(_build_index(), auth=lambda: None)
    assert client.get("/admin/stats").status_code == 200


def test_admin_write_forbidden_by_default() -> None:
    client = _client(_build_index(), auth=lambda: None)
    resp = client.post("/admin/synonyms", json={"word": "a", "synonyms": ["b"]})
    assert resp.status_code == 403


def test_admin_allow_write() -> None:
    client = _client(_build_index(), auth=lambda: None, allow_write=True)
    resp = client.post("/admin/synonyms", json={"word": "a", "synonyms": ["b"]})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_admin_bodies_validated() -> None:
    client = _client(_build_index(), auth=lambda: None, allow_write=True)
    assert client.post("/admin/synonyms", json={"synonyms": ["b"]}).status_code == 422
    assert client.post("/admin/query", json={"q": "x", "limit": 0}).status_code == 422
    assert client.post("/admin/query", json={"q": "hello"}).status_code == 200


def test_admin_synonyms_persist_across_requests() -> None:
    client = _client(_build_index(), auth=lambda: None, allow_write=True)
    resp = client.post("/admin/synonyms", json={"word": "test", "synonyms": ["exam", "trial"]})
    assert resp.status_code == 200
    got = client.get("/admin/synonyms").json()
    assert {"exam", "trial"} <= set(got["synonyms"])


def test_admin_uses_injected_synonym_manager() -> None:
    from whoosh_modern.linguistics.synonyms.manager import SynonymManager

    manager = SynonymManager()
    client = _client(_build_index(), auth=lambda: None, allow_write=True, synonym_manager=manager)
    client.post("/admin/synonyms", json={"word": "k", "synonyms": ["v"]})
    assert "v" in manager.get_synonyms("k")


def test_index_routes_run_off_the_event_loop(monkeypatch):
    import asyncio

    from whoosh.searching.thread_local import ThreadLocalSearchers

    original = ThreadLocalSearchers.get
    loops = []

    def spy(self):
        try:
            loops.append(asyncio.get_running_loop())
        except RuntimeError:
            loops.append(None)  # worker thread: no event loop here
        return original(self)

    monkeypatch.setattr(ThreadLocalSearchers, "get", spy)
    client = _client(_build_index(), auth=lambda: None)
    assert client.get("/admin/explore").status_code == 200
    assert client.post("/admin/query", json={"q": "hello"}).status_code == 200
    assert loops == [None, None]


def _backup_app(tmp_path, auth):
    from whoosh_modern.config.models import BackupConfig

    ix = open_dir(_build_index())
    cfg = BackupConfig(destination=str(tmp_path / "bkp"))
    if auth is None:
        with pytest.warns(UserWarning, match="without authentication"):
            return create_admin_app(ix, backup_config=cfg)
    return create_admin_app(ix, auth=auth, backup_config=cfg)


@pytest.mark.asyncio
async def test_backup_routes_refused_without_auth(tmp_path) -> None:
    app = _backup_app(tmp_path, None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        assert (await c.post("/admin/backups")).status_code == 403
        assert (await c.get("/admin/backups")).status_code == 403
        assert (await c.post("/admin/backups/verify")).status_code == 403
    app.state.searchers.close()


@pytest.mark.asyncio
async def test_backup_routes_with_auth(tmp_path) -> None:
    from fastapi import Header, HTTPException

    async def auth(x_token: str = Header(default="")) -> None:
        if x_token != "ok":
            raise HTTPException(status_code=401)

    app = _backup_app(tmp_path, auth)
    transport = httpx.ASGITransport(app=app)
    h = {"x-token": "ok"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        assert (await c.post("/admin/backups")).status_code == 401
        created = await c.post("/admin/backups", headers=h)
        assert created.status_code == 200
        bid = created.json()["backup_id"]
        listed = await c.get("/admin/backups", headers=h)
        assert [b["backup_id"] for b in listed.json()["backups"]] == [bid]
        verified = await c.post("/admin/backups/verify", headers=h)
        assert verified.json() == {"status": "ok", "backup_id": bid}
    app.state.searchers.close()
