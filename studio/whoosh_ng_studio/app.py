"""Search Studio application: pages, authentication and launcher.

``build_root(backend)`` returns the NiceGUI root function; ``run(backend)``
applies the theme, adds the authentication middleware and starts the server.
Outside the loopback interface an ``auth`` check is required.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from nicegui import app, ui
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend
from whoosh_ng_studio.codes_page import code_page, codes_page, new_code_page
from whoosh_ng_studio.create_page import create_page, edit_page
from whoosh_ng_studio.evaluate import EvalSettings
from whoosh_ng_studio.evaluate_page import evaluate_page
from whoosh_ng_studio.pages import (
    dataset_page,
    datasets_page,
    home,
    index_page,
    operations_page,
)
from whoosh_ng_studio.query import Scenario
from whoosh_ng_studio.query_page import compare_page, query_page

__all__ = ["AuthMiddleware", "build_root", "is_loopback", "run"]


#: Returns ``True`` when the request (HTTP or WebSocket) may use Studio.
AuthCheck = Callable[[HTTPConnection], bool]


class AuthMiddleware:
    """ASGI middleware that refuses HTTP and WebSocket requests failing ``auth``.

    Pure ASGI, unlike ``BaseHTTPMiddleware``, so the NiceGUI WebSocket is
    guarded too.

    Args:
        app: The wrapped ASGI application.
        auth: Fast synchronous check, called on every request.
    """

    def __init__(self, app: ASGIApp, auth: AuthCheck) -> None:
        self.app = app
        self.auth = auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Forward the request, or answer 401 (HTTP) / close 1008 (WebSocket)."""
        if scope["type"] in ("http", "websocket") and not self.auth(HTTPConnection(scope)):
            if scope["type"] == "http":
                await PlainTextResponse("Unauthorized", status_code=401)(scope, receive, send)
            else:
                await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)


def is_loopback(host: str) -> bool:
    """Tell whether ``host`` only accepts connections from this machine.

    Args:
        host: Host name or IP address the server binds to.

    Returns:
        ``True`` for ``localhost`` and loopback addresses.
    """
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def build_root(
    backend: StudioBackend,
    settings: EvalSettings | None = None,
    *,
    images: bool = False,
    scenarios: Mapping[str, Sequence[Scenario]] | None = None,
    labels: Mapping[str, Mapping[str, str]] | None = None,
) -> Callable[[], None]:
    """Return the NiceGUI root function of Search Studio.

    Args:
        backend: Engine access used by every page.
        settings: Evaluation roots and data directory (defaults: no root,
            ``./.whoosh-ng-studio``).
        images: Show the pictures of the documents (see :func:`run`).
        scenarios: Ready-made searches by index name (see :func:`run`).
        labels: Names to show for the fields, by index name (see :func:`run`).

    Returns:
        The root function, for ``ui.run(root)`` or ``user_simulation(root)``.
    """

    eval_settings = settings or EvalSettings()

    def compare_route(
        name: str | None = None, q: str | None = None, a: str | None = None, b: str | None = None
    ) -> None:
        compare_page(backend, name, q, a, b)

    def query_route(name: str | None = None, q: str | None = None) -> None:
        query_page(backend, name, q, images=images, scenarios=scenarios, labels=labels)

    def root() -> None:
        router = ui.context.client.sub_pages_router

        @ui.refreshable
        def menu() -> None:
            theme.navigation(router.current_path)

        with theme.header("Search Studio") as header:
            toggle = ui.button(icon="menu").props("flat dense round color=white")
            toggle.props["aria-label"] = "Ouvrir ou fermer le menu"
            toggle.move(header, 0)
        with ui.left_drawer().props("width=256 breakpoint=1023").classes("p-3") as drawer:
            menu()
            side = theme.SidePanel(drawer, ui.element("div").classes("wng-side"))
        toggle.on_click(drawer.toggle)

        def path_changed(path: str) -> None:
            menu.refresh()
            if not path.startswith("/query"):  # the query page fills the panel, and empties it
                side.content.clear()

        router.on_path_changed(path_changed)
        ui.sub_pages(
            {
                "/": lambda: home(backend),
                "/index/{name}": lambda name: index_page(backend, name),
                "/query": query_route,
                "/query/{name}": query_route,
                "/compare": compare_route,
                "/evaluate": lambda: evaluate_page(backend, eval_settings),
                "/evaluate/{name}": lambda name: evaluate_page(backend, eval_settings, name),
                "/operations": lambda: operations_page(backend),
                "/compare/{name}": compare_route,
                "/codes": lambda: codes_page(backend),
                "/codes/new": lambda: new_code_page(backend),
                "/code/{name}": lambda name: code_page(backend, name),
                "/datasets": lambda: datasets_page(backend),
                "/datasets/new": lambda: create_page(backend),
                "/dataset/{name}": lambda name: dataset_page(backend, name),
                "/dataset/{name}/edit": lambda name: edit_page(backend, name),
            }
        ).classes("w-full")

    return root


def run(
    backend: StudioBackend,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    auth: AuthCheck | None = None,
    show: bool = True,
    eval_roots: Iterable[str | Path] = (),
    data_dir: str | Path = ".whoosh-ng-studio",
    images: bool = False,
    scenarios: Mapping[str, Sequence[Scenario]] | None = None,
    labels: Mapping[str, Mapping[str, str]] | None = None,
) -> None:
    """Start Search Studio (blocks until the server stops).

    Args:
        backend: Engine access used by every page; closed on shutdown.
        host: Interface to bind.
        port: TCP port.
        auth: Check run on every HTTP and WebSocket request. Required when
            ``host`` is not a loopback address.
        show: Open a browser tab on start.
        eval_roots: Directories evaluation query files may be read from on the
            server; with none, only uploads are offered.
        data_dir: Directory where evaluation runs are saved (``evaluations/``).
        images: Show the picture of a result whose stored ``image_url`` is an
            https address. Off by default: the browser then asks the picture
            to the site that holds it, which learns what is looked at.
        scenarios: Ready-made searches offered on the query page, by index
            name. Those an index cannot run (no vectors, unknown language)
            are left out.
        labels: Names shown on the query page in place of the field names, by
            index name, then field name. Labelled fields come first, in the
            order given; the others keep their name.

    Raises:
        ValueError: If ``host`` is not loopback and ``auth`` is ``None``.
    """
    if auth is None and not is_loopback(host):
        raise ValueError(
            f"Search Studio on {host!r} needs auth=...: without it anyone on the network "
            "can read the indexes. Bind to 127.0.0.1 or pass an auth check."
        )
    if auth is not None:
        app.add_middleware(AuthMiddleware, auth=auth)
    app.on_shutdown(backend.close)
    theme.apply()
    ui.run(
        build_root(
            backend,
            EvalSettings(tuple(Path(r) for r in eval_roots), Path(data_dir)),
            images=images,
            scenarios=scenarios,
            labels=labels,
        ),
        host=host,
        port=port,
        title="Search Studio",
        dark=True,
        reload=False,
        show=show,
    )
