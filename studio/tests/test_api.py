"""Creating a dataset from a web API: the workspace, the page, the command line."""

from __future__ import annotations

import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from nicegui.testing import user_simulation

from whoosh_modern.datasets import DatasetError
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import LocalBackend, Workspace, build_root
from whoosh_ng_studio.__main__ import main
from whoosh_ng_studio.query import QueryRequest

PRODUCTS = [
    {"ref": f"P{n}", "nom": f"Lampe numéro {n}", "marque": {"nom": "Acme"}} for n in range(230)
]


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        body: object = {"error": "clé refusée"}
        status = 401
        if self.headers.get("X-Key") == "s3cret":
            status, size = 200, int(query.get("par_page", 50))
            if parts.path.endswith("/gros"):
                size = 1200
            start = (int(query.get("p", 1)) - 1) * size
            body = {
                "total": 5000 if size == 1200 else len(PRODUCTS),
                "produits": [{"ref": n} for n in range(1200)]
                if size == 1200
                else PRODUCTS[start : start + size],
                "rayons": [{"x": 1}],
            }
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


@pytest.fixture
def backend(tmp_path: Path, url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalBackend]:
    monkeypatch.setenv("SHOP_KEY", "s3cret")
    auth = {"type": "api_key", "header": "X-Key", "api_key": "env:SHOP_KEY"}
    apis = {"shop": {"url": url, "auth": auth}, "closed": {"url": url}}
    made = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws", apis=apis))
    yield made
    made.close()


def test_a_path_stays_under_the_api(backend: LocalBackend, url: str) -> None:
    workspace = backend.workspace
    assert workspace is not None

    def built(path: str) -> str:
        return workspace.api_ref("shop", path).options["url"]

    assert built("produits?actif=1&q=été") == f"{url}/produits?actif=1&q=%C3%A9t%C3%A9"
    assert built("/a/b") == f"{url}/a/b"
    assert built("") == url
    for path in (
        "../admin",
        "a/../../admin",
        "%2e%2e/admin",
        "%252e%252e/admin",
        "..%2fadmin",
        "//evil.test/x",
        "http://evil.test/x",
        "a\\..\\b",
        "a\r\nX: y",
        "a#b",
    ):
        with pytest.raises(ValueError, match="sous l'adresse"):
            built(path)


def test_keys_in_clear_are_refused(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="references"):
        Workspace(
            tmp_path, apis={"a": {"url": "https://h", "auth": {"type": "bearer", "token": "abc"}}}
        )
    with pytest.raises(ValueError, match="http"):
        Workspace(tmp_path, apis={"a": {"url": "file:///etc"}})


async def test_a_large_response_may_still_be_partial(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:
        await user.open("/datasets/new")
        next(iter(user.find(marker="origin").elements)).value = "api"
        await user.should_see(marker="api-path")
        user.find(marker="api-path").type("gros")
        user.find(marker="read-api").click()
        await user.should_see("5\u202f000 documents, et 1\u202f200 seulement sont lus", retries=20)


async def test_create_from_the_page(backend: LocalBackend, tmp_path: Path) -> None:
    async with user_simulation(build_root(backend)) as user:

        def widget(marker: str):
            return next(iter(user.find(marker=marker).elements))

        await user.open("/datasets/new")
        widget("origin").value = "api"
        await user.should_see(marker="api-path")
        user.find(marker="api-path").type("produits")
        widget("api").value = "closed"
        user.find(marker="read-api").click()
        await user.should_see("401", retries=20)
        widget("api").value = "shop"
        user.find(marker="read-api").click()
        await user.should_see("L'API annonce 230 documents, et 50 seulement sont lus.")
        await user.should_see("produits : 3 champs, décrits à partir de 50 lignes", retries=20)
        widget("api-pagination").value = "page"
        await user.should_see("Vérifiez les noms des paramètres", retries=20)
        for marker, value in (("api-page_param", "p"), ("api-size_param", "par_page")):
            widget(marker).value = value
            user.find(marker=marker).trigger("blur")
        await user.should_see("décrits à partir de 230 lignes", retries=30)
        await user.should_not_see(marker="api-more", retries=20)
        assert widget("id-columns").value == ["ref"]
        assert widget("name").value == "produits"
        user.find(marker="create").click()
        await user.should_see("230 documents dans l'index « produits ».", retries=50)
        await user.open("/dataset/produits/edit")
        await user.should_see("décrits à partir de 230 lignes", retries=30)
    assert backend.query("produits", QueryRequest("lampe")).total == 230
    hit = backend.query("produits", QueryRequest("numéro")).hits[0]
    assert hit.fields["marque_nom"] == "Acme"
    assert "s3cret" not in (tmp_path / "ws" / "datasets" / "produits.json").read_text()


def test_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[LocalBackend] = []
    monkeypatch.setattr("whoosh_ng_studio.__main__.run", lambda backend, **_: seen.append(backend))
    base = ["--workspace", str(tmp_path / "ws"), "--api", "crm=https://h/v1"]
    for given, auth in (
        ("bearer:env:T", {"type": "bearer", "token": "env:T"}),
        ("basic:bob:env:P", {"type": "basic", "username": "bob", "password": "env:P"}),
        ("header:X-Key:env:K", {"type": "api_key", "header": "X-Key", "api_key": "env:K"}),
    ):
        main([*base, "--api-auth", f"crm={given}"])
        workspace = seen[-1].workspace
        assert workspace is not None
        assert workspace.apis == {"crm": {"url": "https://h/v1", "auth": auth}}
    for wrong in (
        ["--api", "crm=https://h"],
        [*base, "--api-auth", "other=bearer:env:T"],
        [*base, "--api-auth", "crm=hunter2"],
        [*base, "--api-auth", "crm=bearer:hunter2"],
        [*base[:2], "--api", "crm=ftp://h"],
    ):
        with pytest.raises(SystemExit):
            main(wrong)
    assert "hunter2" not in capsys.readouterr().err
