"""The web server: FastAPI served by uvicorn. It answers /ping and passes pushes to a handler."""

import asyncio
import io
import ipaddress
import logging
import secrets
import socket
import threading
import webbrowser
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from email.errors import HeaderParseError
from email.header import decode_header
from http import HTTPStatus
from pathlib import Path
from typing import BinaryIO, TypedDict, Unpack

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect
from uvicorn.protocols.http.h11_impl import H11Protocol

from tfs.web import pairing, setup_page
from tfs.web.overview import Overview
from tfs.web.pairing import lan_address
from tfs.web.settings import Settings

PushHandler = Callable[[str, BinaryIO, Mapping[str, str]], tuple[int, dict]]

# A refused push may leave body bytes unread, so no reply keeps the connection open.
CLOSE = {"Connection": "close"}

DASHBOARD_DIR = Path(__file__).parent / "dashboard"
BUILD_HINT = "The dashboard is not built. Run: npm --prefix dashboard install && npm --prefix dashboard run build"
HOME_SCREEN_FILES = {
    "manifest.webmanifest": "application/manifest+json",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
    "sw.js": "text/javascript",
    "offline.html": "text/html",
}

logger = logging.getLogger(__name__)


class BrowserSignIn:
    """Hold one browser return in memory while terminal setup waits."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._state = ""
        self._code = ""

    def authorize(self, url: str, state: str) -> str:
        """Open the sign-in page and wait up to five minutes for its return."""
        with self._lock:
            if self._state or self._ready.is_set():
                raise ValueError("Finish the active sign-in before starting another.")
            self._state, self._code = state, ""
            self._ready.clear()
        try:
            if not webbrowser.open(url):
                raise ValueError(
                    "TFS could not open your browser. Check your default browser and run setup again."
                )
            if not self._ready.wait(300):
                raise ValueError("Sign-in timed out. Run setup again.")
            if not self._code:
                raise ValueError("Sign-in was canceled. Run setup again to connect.")
            return self._code
        finally:
            with self._lock:
                self._state, self._code = "", ""
                self._ready.clear()

    def receive(self, state: str, code: str) -> bool:
        """Accept a single return with the state for the active sign-in."""
        with self._lock:
            if not self._state or not secrets.compare_digest(state.encode(), self._state.encode()):
                return False
            self._state, self._code = "", code
            self._ready.set()
            return True


@dataclass
class ServeIdentity:
    """The local Tailscale login, filled in when start or setup reads status."""

    login: str | None = None

    def check(self, request: Request, host: str) -> bool:
        """Require the local login for requests forwarded by Serve. Say whether Serve sent it."""
        if not host.endswith(".ts.net") and "x-forwarded-host" not in request.headers:
            return False
        callers = request.headers.getlist("tailscale-user-login")
        login = self.login
        if login and len(callers) == 1:
            if login.isascii() and callers[0] == login:
                return True
            # Serve uses UTF-8 encoded words for non-ASCII logins.
            if not login.isascii():
                try:
                    if decode_header(callers[0]) == [(login.encode(), "utf-8")]:
                        return True
                except HeaderParseError:
                    pass
        raise HTTPException(403, "This dashboard requires your Tailscale login.")


@dataclass
class HomeWifi:
    """The pairing database and optional public setup link on this listener."""

    db: Path
    sign_in: BrowserSignIn = field(default_factory=BrowserSignIn, init=False)
    serve_identity: ServeIdentity = field(default_factory=ServeIdentity, init=False)
    setup: tuple[str, Callable[[], Response]] | None = None
    pairing_scan: tuple[str, threading.Event] | None = None
    upload_receipts: dict[tuple[str, str], tuple[threading.Event, set[str]]] = field(
        default_factory=dict
    )


class DashboardReaders(TypedDict, total=False):
    """The dashboard routes available on this listener."""

    overview: Callable[[], Overview]
    settings: Callable[[bool], Settings]
    routers: list[APIRouter]
    sign_in: BrowserSignIn
    serve_identity: ServeIdentity
    removed_device: Callable[[str], bool]


class DeviceRemovedError(HTTPException):
    """The computer removed the Tailscale device that sent this request."""

    def __init__(self) -> None:
        super().__init__(403, "The computer removed this device from TFS.")


def _serve_caller(request: Request) -> str | None:
    """The tailnet address Serve forwards. Only Serve on this computer can set it."""
    callers = request.headers.getlist("x-forwarded-for")
    if not request.client or request.client.host not in ("127.0.0.1", "::1") or len(callers) != 1:
        return None
    try:
        return str(ipaddress.ip_address(callers[0].strip()))
    except ValueError:
        return None


class _Body(io.RawIOBase):
    """The request body as a file. Reads run in a thread and pull chunks from the event loop."""

    def __init__(
        self,
        chunks: AsyncIterator[bytes],
        loop: asyncio.AbstractEventLoop,
        max_body: int,
        read_timeout_s: float,
    ) -> None:
        super().__init__()
        self._chunks = chunks
        self._loop = loop
        self._max_body = max_body
        self._read_timeout_s = read_timeout_s
        self._received = 0
        self._pending = b""

    def readable(self) -> bool:
        """Say that the body can be read."""
        return True

    def readinto(self, buffer: bytearray | memoryview) -> int:
        """Fill buffer with body bytes. Raise HTTPException if the body stops or grows too big."""
        if not self._pending:
            self._pending = self._next_chunk()
        count = min(len(buffer), len(self._pending))
        buffer[:count] = self._pending[:count]
        self._pending = self._pending[count:]
        return count

    def _next_chunk(self) -> bytes:
        async def pull() -> bytes:
            return await asyncio.wait_for(anext(self._chunks, b""), self._read_timeout_s)

        try:
            chunk = asyncio.run_coroutine_threadsafe(pull(), self._loop).result()
        except (TimeoutError, ClientDisconnect) as error:
            raise HTTPException(400, "The body stopped before all of it arrived.") from error
        self._received += len(chunk)
        if self._received > self._max_body:
            raise _too_large(self._max_body)
        return chunk


def _too_large(max_body: int) -> HTTPException:
    return HTTPException(413, f"The body is larger than the {max_body} bytes this server accepts.")


def _write_allowed(request: Request) -> bool:
    """Allow reads, and API writes that carry the write header from TFS's own origin."""
    if request.method in ("GET", "HEAD") or not request.url.path.startswith("/api/"):
        return True
    # A browser sends a custom header to another site only after a CORS preflight,
    # which TFS never answers, so other sites cannot send this one.
    origins = request.headers.getlist("origin")
    hosts = request.headers.getlist("host")
    if request.headers.getlist("x-tfs-write") != ["1"] or len(origins) != 1 or len(hosts) != 1:
        return False
    scheme, _, origin_host = origins[0].partition("://")
    return scheme in ("http", "https") and origin_host.lower() == hosts[0].lower()


def _add_dashboard(
    app: FastAPI,
    check_host: Callable[[Request], Awaitable[None]],
    overview: Callable[[], Overview] | None,
    settings: Callable[[bool], Settings] | None,
    routers: list[APIRouter],
) -> None:
    @app.middleware("http")
    async def guard_writes(request: Request, call_next) -> Response:
        if not _write_allowed(request):
            return JSONResponse(
                {"ok": False, "error": "TFS accepts changes only from its own dashboard."},
                403,
                CLOSE,
            )
        return await call_next(request)

    for router in routers:
        app.include_router(router)

    @app.get("/")
    async def dashboard() -> Response:
        if not (DASHBOARD_DIR / "index.html").is_file():
            return PlainTextResponse(BUILD_HINT)
        # The browser checks with TFS on every open, so it never shows an old copy.
        return FileResponse(DASHBOARD_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    if overview:
        app.get("/api/overview", response_model=Overview, response_model_exclude_unset=True)(
            overview
        )

    if settings:
        app.get("/api/settings", response_model=Settings)(settings)

    if (DASHBOARD_DIR / "assets").is_dir():

        class GuardedFiles(StaticFiles):
            # A mounted app skips the app's dependencies, so the Host check runs here.
            async def get_response(self, path, scope):
                await check_host(Request(scope))
                return await super().get_response(path, scope)

        app.mount("/assets", GuardedFiles(directory=DASHBOARD_DIR / "assets"))


def own_addresses() -> set[str]:
    """This computer's IPv4 addresses, including the one setup prints."""
    try:
        found = {
            info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        }
    except socket.gaierror:
        found = set()
    return found | {lan_address()}


async def _refuse(request: Request, error: StarletteHTTPException) -> Response:
    """Send a refusal as JSON, or as a page when a removed device opens one."""
    if isinstance(error, DeviceRemovedError) and not request.url.path.startswith("/api/"):
        return HTMLResponse(
            setup_page.removed_device_page(), 403, {"Cache-Control": "no-store", **CLOSE}
        )
    return JSONResponse({"ok": False, "error": error.detail}, error.status_code, CLOSE)


async def _refuse_input(request: Request, error: Exception) -> Response:
    """Send a refused request body as one line the dashboard can show."""
    first = error.errors()[0] if isinstance(error, RequestValidationError) else {"msg": str(error)}
    field = ".".join(str(part) for part in first.get("loc", ())[1:])
    text = f"{field}: {first['msg']}" if field else first["msg"]
    return JSONResponse({"ok": False, "error": text}, 422, CLOSE)


def _send_file(path: Path, media_type: str) -> Callable[[], Awaitable[Response]]:
    async def send() -> Response:
        return FileResponse(path, media_type=media_type)

    return send


def _add_home_screen_files(app: FastAPI) -> None:
    # Browsers fetch the manifest without cookies, so these files skip the phone pairing check.
    # The service worker and its offline page hold no data either.
    for name, media_type in HOME_SCREEN_FILES.items():
        if (DASHBOARD_DIR / name).is_file():
            app.get(f"/{name}")(_send_file(DASHBOARD_DIR / name, media_type))


def _make_app(
    push_handler: PushHandler | None,
    home_wifi: HomeWifi | None,
    max_body: int,
    read_timeout_s: float,
    overview: Callable[[], Overview] | None = None,
    settings: Callable[[bool], Settings] | None = None,
    routers: list[APIRouter] | None = None,
    sign_in: BrowserSignIn | None = None,
    serve_identity: ServeIdentity | None = None,
    removed_device: Callable[[str], bool] | None = None,
) -> FastAPI:
    # Only phones on the Wi-Fi reach the server by IP address.
    wifi_ips = own_addresses() if home_wifi else set()
    own_names = {"localhost", "127.0.0.1", socket.gethostname().lower(), *wifi_ips}
    identity = serve_identity or ServeIdentity()

    async def check_host(request: Request) -> None:
        host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
        if host.removesuffix(".local") not in own_names and not host.endswith(".ts.net"):
            raise HTTPException(421, "This server answers only to this computer's own name.")
        if (
            identity.check(request, host)
            and removed_device
            and (caller := _serve_caller(request))
            and await run_in_threadpool(removed_device, caller)
        ):
            raise DeviceRemovedError()

    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(check_host)]
    )

    app.add_exception_handler(StarletteHTTPException, _refuse)
    app.add_exception_handler(RequestValidationError, _refuse_input)

    _add_home_screen_files(app)
    if home_wifi is None:

        @app.get("/ping")
        async def ping() -> Response:
            return PlainTextResponse("tfs")

        _add_dashboard(app, check_host, overview, settings, routers or [])
        if sign_in is not None:

            @app.get("/oauth/callback")
            async def oauth_callback(request: Request) -> Response:
                query = request.query_params
                code = "" if "error" in query else query.get("code", "")
                accepted = sign_in.receive(query.get("state", ""), code)
                return PlainTextResponse(
                    "Return to TFS." if accepted else "This sign-in link is inactive.",
                    200 if accepted else 400,
                    headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
                )

    if push_handler is not None:
        _add_push(app, push_handler, max_body, read_timeout_s)
    if home_wifi is not None:
        _add_paired_dashboard(app, home_wifi, check_host, overview, settings, routers or [])
    return app


def _add_push(
    app: FastAPI, push_handler: PushHandler, max_body: int, read_timeout_s: float
) -> None:
    @app.post("/push/{name}")
    async def push(name: str, request: Request) -> Response:
        if int(request.headers.get("content-length", 0)) > max_body:
            raise _too_large(max_body)
        loop = asyncio.get_running_loop()
        body = io.BufferedReader(_Body(request.stream(), loop, max_body, read_timeout_s))
        try:
            status, payload = await run_in_threadpool(push_handler, name, body, request.headers)
            return JSONResponse(payload, HTTPStatus(status), CLOSE)
        except HTTPException:
            raise
        except Exception as error:
            # Handler errors may echo a token. Only this fixed line is logged.
            logger.error("The push handler failed.")
            raise HTTPException(500, "The push could not be handled. See the TFS log.") from error


def setup_router(home_wifi: HomeWifi) -> APIRouter:
    """Serve the current phone setup page. The screen listener gets it for Tailscale phones."""
    router = APIRouter()

    @router.get("/setup/{code}")
    def setup(code: str) -> Response:
        active = home_wifi.setup
        if active and active[0] == code:
            return active[1]()
        return HTMLResponse(
            setup_page.ended_link_page(pairing=False), 404, {"Cache-Control": "no-store"}
        )

    return router


def _add_paired_dashboard(
    app: FastAPI,
    home_wifi: HomeWifi,
    check_host: Callable[[Request], Awaitable[None]],
    overview: Callable[[], Overview] | None,
    settings: Callable[[bool], Settings] | None,
    routers: list[APIRouter],
) -> None:
    def scan() -> Response:
        return HTMLResponse(setup_page.scan_page(), 404, {"Cache-Control": "no-store"})

    @app.get(setup_page.WIFI_CHECK_PATH)
    def wifi_check() -> Response:
        return HTMLResponse(setup_page.wifi_check_page(), headers={"Cache-Control": "no-store"})

    app.include_router(setup_router(home_wifi))

    @app.get("/pair/{code}")
    def pair(code: str, request: Request) -> Response:
        token = pairing.redeem(home_wifi.db, code, request.headers.get("user-agent", ""))
        if token is None:
            return HTMLResponse(
                setup_page.ended_link_page(pairing=True), 404, {"Cache-Control": "no-store"}
            )
        waiting = home_wifi.pairing_scan
        if waiting and waiting[0] == code:
            waiting[1].set()
        response = RedirectResponse(
            "/", 303, {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
        )
        response.set_cookie(
            "tfs_phone", token, max_age=365 * 86400, httponly=True, samesite="strict"
        )
        return response

    private = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(check_host)]
    )
    _add_dashboard(private, check_host, overview, settings, routers)

    # Added last, so it runs first: unpaired visitors see only the scan page.
    @private.middleware("http")
    async def require_phone(request: Request, call_next) -> Response:
        token = request.cookies.get("tfs_phone")
        if not token or not await run_in_threadpool(pairing.paired, home_wifi.db, token):
            return scan()
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    app.mount("/", private)


def _timed_protocol(request_timeout_s: float) -> type[H11Protocol]:
    # uvicorn limits neither how long headers take nor how long a whole request takes.
    class TimedProtocol(H11Protocol):
        def connection_made(self, transport: asyncio.Transport) -> None:
            super().connection_made(transport)
            self._deadline = self.loop.call_later(request_timeout_s, transport.close)

        def on_response_complete(self) -> None:
            self._deadline.cancel()
            self._deadline = self.loop.call_later(request_timeout_s, self.transport.close)
            super().on_response_complete()

        def connection_lost(self, exc: Exception | None) -> None:
            self._deadline.cancel()
            super().connection_lost(exc)

    return TimedProtocol


class WebServer(uvicorn.Server):
    """A uvicorn server that holds its port from creation until stop()."""

    def __init__(self, config: uvicorn.Config, sock: socket.socket) -> None:
        super().__init__(config)
        self.sock = sock
        self._thread = threading.Thread(target=self.run, args=([sock],))

    def start(self) -> None:
        """Serve in a thread."""
        self._thread.start()

    def stop(self) -> None:
        """Finish the requests in progress, then release the port."""
        self.should_exit = True
        if self._thread.is_alive():
            self._thread.join()
        self.sock.close()


def make_server(
    host: str,
    port: int,
    *,
    push_handler: PushHandler | None,
    home_wifi: HomeWifi | None = None,
    max_body: int = 1 << 30,
    read_timeout_s: float = 30,
    request_timeout_s: float = 15 * 60,
    max_requests: int = 20,
    shutdown_timeout_s: float = 10,
    **dashboard: Unpack[DashboardReaders],
) -> WebServer:
    """Bind the screen or paired Wi-Fi listener. The caller starts and stops it."""
    config = uvicorn.Config(
        _make_app(push_handler, home_wifi, max_body, read_timeout_s, **dashboard),
        lifespan="off",
        log_config=None,
        access_log=False,
        # TFS reads X-Forwarded-For itself, and only from Serve on this computer.
        proxy_headers=False,
        http=_timed_protocol(request_timeout_s),
        # uvicorn counts the arriving connection too, so this lets max_requests run.
        limit_concurrency=max_requests + 1,
        timeout_graceful_shutdown=shutdown_timeout_s,
    )
    return WebServer(config, socket.create_server((host, port)))
