"""Search Studio application: pages, authentication and launcher.

``build_root(backend)`` returns the NiceGUI root function; ``run(backend)``
applies the theme, adds the authentication middleware and starts the server.
Outside the loopback interface an ``auth`` check is required.
"""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Callable

from nicegui import app, ui
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from whoosh_ng_studio import theme
from whoosh_ng_studio.backend import StudioBackend

__all__ = ["AuthMiddleware", "build_root", "is_loopback", "run"]

logger = logging.getLogger(__name__)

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


def _home(backend: StudioBackend) -> None:
    """Home page: one card per index."""
    with ui.column().classes("w-full p-6 gap-4"):
        ui.label("Index").classes("h2")
        try:
            summaries = backend.indexes()
        except Exception as exc:  # any backend failure must show, not break the page
            logger.warning("Search Studio could not list the indexes", exc_info=True)
            ui.label(f"Impossible de lire les index : {exc}").classes("body").props(
                "role=alert"
            ).mark("error")
            return
        if not summaries:
            ui.label(
                "Aucun index. Lancez « whoosh-ng-studio DOSSIER » avec un dossier d'index."
            ).classes("body").mark("empty")
            return
        with ui.row().classes("gap-4"):
            for summary in summaries:
                with ui.card().mark(f"index-{summary.name}"):
                    ui.label(summary.name).classes("h4")
                    ui.label(f"{theme.fr_count(summary.doc_count)} documents").classes("body-sm")
                    ui.label(", ".join(summary.fields)).classes("caption")


def build_root(backend: StudioBackend) -> Callable[[], None]:
    """Return the NiceGUI root function of Search Studio.

    Args:
        backend: Engine access used by every page.

    Returns:
        The root function, for ``ui.run(root)`` or ``user_simulation(root)``.
    """

    def root() -> None:
        theme.header("Search Studio")
        ui.sub_pages({"/": lambda: _home(backend)})

    return root


def run(
    backend: StudioBackend,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    auth: AuthCheck | None = None,
    show: bool = True,
) -> None:
    """Start Search Studio (blocks until the server stops).

    Args:
        backend: Engine access used by every page; closed on shutdown.
        host: Interface to bind.
        port: TCP port.
        auth: Check run on every HTTP and WebSocket request. Required when
            ``host`` is not a loopback address.
        show: Open a browser tab on start.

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
        build_root(backend),
        host=host,
        port=port,
        title="Search Studio",
        dark=True,
        reload=False,
        show=show,
    )
