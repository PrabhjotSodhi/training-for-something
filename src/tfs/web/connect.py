"""Connect apps and AI tools from the dashboard, the same way setup connects them."""

import asyncio
import secrets
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Literal

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from tfs import config, password_store, providers, sign_in_start
from tfs.cli import _tailscale, terminal_command
from tfs.cli.connect import connect_source, disconnect_source
from tfs.cli.phones import forget_phones
from tfs.connectors.core import runner
from tfs.connectors.core.contract import load_manifests
from tfs.persistence.migrations import BackupFailedError, DatabaseTooNewError
from tfs.providers import mcp_tools
from tfs.web import setup_page
from tfs.web.devices import Devices
from tfs.web.file_import import FileImports
from tfs.web.pairing import make_pairing_link, wifi_host
from tfs.web.server import Body, BrowserSignIn, HomeWifi, ServeIdentity
from tfs.web.setup_page import fill_link

BODY_TIMEOUT_S = 30
CONNECT_ERRORS = (
    runner.ConnectorUserError,
    runner.RunnerTimeoutError,
    runner.RunnerFailedError,
    password_store.PasswordStoreError,
    DatabaseTooNewError,
    BackupFailedError,
)


class Answers(BaseModel):
    answers: dict[str, str] = {}


class Done(BaseModel):
    ok: bool


class Switch(BaseModel):
    on: bool


class Disconnected(BaseModel):
    ok: bool
    notice: str | None = None


class PhoneLink(BaseModel):
    link: str
    qr: str


class PhoneAccess(BaseModel):
    step: Literal["install", "sign_in", "turn_on", "approve", "port_taken", "ready"]
    link: str | None
    command: str | None
    home_wifi: bool


def _wifi_problem(port: int | None) -> str | None:
    """Say why a phone cannot reach TFS over home Wi-Fi. None when it can."""
    if port is None:
        return f"TFS is not open to phones on your Wi-Fi. Close TFS, then start it with {terminal_command('start --home-wifi')}"
    # start imports the engine, which imports this module.
    from tfs.cli.start import wifi_blocked

    return wifi_blocked()


def pair_phone(name: str, wifi: HomeWifi, port: int | None) -> str:
    """Connect a phone app and publish its automation page. Return the link the phone scans."""
    manifest = load_manifests().get(name)
    if manifest is None:
        raise runner.ConnectorUserError("TFS has no app by that name.")
    # A fresh identity, because reading status clears the live login until it finishes.
    tailnet = _tailscale.phone_link(ServeIdentity())
    if not tailnet and (problem := _wifi_problem(port)):
        raise runner.ConnectorUserError(problem)
    setup = manifest.get("setup", {})
    connect_source(name, {})
    home = tailnet or f"http://{wifi_host()}:{port}/"
    token = password_store.get("push_token") or ""
    buttons = [
        (f"Add {link['label']}", fill_link(link["url"], f"{home}push/{name}", token))
        for link in setup.get("links", [])
    ]
    # The last setup step tells a terminal user to press Enter. The screen confirms by itself.
    finish = (
        f"Finish this export.\n- Keep your iPhone unlocked until {manifest['label']} shows success."
    )
    steps = [*setup.get("steps", [])[:-1], finish]
    page = setup_page.render_page(
        f"Connect {manifest['label']}",
        buttons,
        tailscale=bool(tailnet),
        steps=steps,
        introduction=manifest.get("about", ""),
    )
    code = secrets.token_urlsafe(6)
    setup_page.publish(wifi, code, page)
    return f"{home}setup/{code}"


def pair_dashboard(port: int | None) -> str:
    """Return the link a phone scans to open the dashboard: Tailscale, or a one-time Wi-Fi link."""
    if tailnet := _tailscale.phone_link(ServeIdentity()):
        return tailnet
    if problem := _wifi_problem(port):
        raise runner.ConnectorUserError(problem)
    return make_pairing_link(port=port)


async def _scan(pair: Callable[[], str] | None) -> PhoneLink:
    """Make the link a phone scans, with its QR code. Engines without phone access have no pair."""
    if pair is None:
        raise HTTPException(409, "Phone access is off, so your phone cannot reach TFS.")
    try:
        link = await run_in_threadpool(pair)
    except CONNECT_ERRORS as error:
        raise HTTPException(422, str(error)) from error
    svg = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, border=2)
    return PhoneLink(link=link, qr=svg.to_string(encoding="unicode"))


def connect_tool(label: str) -> str | None:
    """Connect one AI tool to TFS. Return the problem, or None when it reaches TFS."""
    tool = next((tool for tool in providers.ALL_TOOLS if tool.label == label), None)
    if tool is None:
        return f"TFS does not know an AI tool called {label}."
    home = Path.home()
    provider = isinstance(tool, providers.Provider)
    program = providers.find(tool) if provider else mcp_tools.find(tool, home)
    if not program:
        return f"{label} is not installed on this computer."
    if provider:
        problem = providers.connect(program, tool, lambda _: None)
        if problem:
            return problem
        connected = providers.is_connected(program, tool, home)
    else:
        problem = mcp_tools.add(tool, program, home, providers.run_command)
        if problem:
            return problem
        connected = mcp_tools.is_connected(tool, program, home, providers.run_command)
    return None if connected else f"Could not verify the connection to {label}. Try again."


def _screen_only(request: Request) -> None:
    """Refuse requests a phone sends through Tailscale Serve, as the Wi-Fi server does."""
    host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
    if host.endswith(".ts.net") or "x-forwarded-host" in request.headers:
        raise HTTPException(404, "Not Found")


def computer_router(devices: Devices) -> APIRouter:
    """Settings changes for the whole computer. Only the computer's own screen gets them."""
    router = APIRouter(dependencies=[Depends(_screen_only)])

    @router.post("/api/settings/auto-update")
    async def post_auto_update(choice: Switch) -> Switch:
        await run_in_threadpool(config.set_auto, config.data_dir(), choice.on)
        return Switch(on=config.auto_enabled(config.data_dir()))

    @router.post("/api/settings/start-at-sign-in")
    async def post_start_at_sign_in(choice: Switch) -> Switch:
        await run_in_threadpool(sign_in_start.turn, choice.on)
        return choice

    @router.post("/api/phones/forget")
    async def post_forget_phones() -> Done:
        await run_in_threadpool(forget_phones)
        return Done(ok=True)

    @router.post("/api/devices/{node_id}/remove")
    async def post_remove_device(node_id: str) -> Done:
        if not await run_in_threadpool(devices.remove, node_id):
            raise HTTPException(404, "TFS has not seen that device.")
        return Done(ok=True)

    return router


def tailscale_router(live: ServeIdentity, home_wifi_port: int | None) -> APIRouter:
    """The steps to private phone access. Only the computer's own screen gets them."""
    router = APIRouter(dependencies=[Depends(_screen_only)])

    async def access(*, turn_on: bool) -> PhoneAccess:
        # A fresh identity, because reading status clears the live login until it finishes.
        identity = ServeIdentity()
        found = await run_in_threadpool(partial(_tailscale.access, identity, turn_on=turn_on))
        if found.step == "unreadable":
            raise HTTPException(422, "TFS could not read your Tailscale settings.")
        if found.step == "failed":
            raise HTTPException(422, "Tailscale did not turn on phone access. Try again.")
        if found.step == "ready":
            # TFS lets in phones with this login, and Tailscale can start after TFS.
            live.login = identity.login
        return PhoneAccess(**found._asdict(), home_wifi=home_wifi_port is not None)

    @router.get("/api/phones/tailscale")
    async def get_access() -> PhoneAccess:
        return await access(turn_on=False)

    @router.post("/api/phones/tailscale")
    async def post_access() -> PhoneAccess:
        return await access(turn_on=True)

    return router


def import_router(files: FileImports) -> APIRouter:
    """Take an app's export file, from the computer or a phone that opens TFS."""
    router = APIRouter()

    @router.post("/api/apps/{name}/import")
    async def post_import(name: str, file: str, request: Request) -> Done:
        size = int(request.headers.get("content-length", 0))
        body = Body(request.stream(), asyncio.get_running_loop(), size, BODY_TIMEOUT_S)
        if problem := await run_in_threadpool(files.receive, name, file, body):
            raise HTTPException(422, problem)
        return Done(ok=True)

    return router


def connect_router(
    sign_in: BrowserSignIn,
    *,
    connect_app: Callable[..., None] = connect_source,
    connect_tool: Callable[[str], str | None] = connect_tool,
    disconnect_app: Callable[[str], str | None] = disconnect_source,
    pair: Callable[[str], str] | None = None,
    pair_dashboard: Callable[[], str] | None = None,
) -> APIRouter:
    """Routes that connect apps and AI tools. Only the computer's own screen gets them."""
    router = APIRouter(dependencies=[Depends(_screen_only)])

    @router.post("/api/apps/{name}/connect")
    async def post_app(name: str, body: Answers) -> Done:
        try:
            await run_in_threadpool(partial(connect_app, name, body.answers, sign_in=sign_in))
        except CONNECT_ERRORS as error:
            raise HTTPException(422, str(error)) from error
        return Done(ok=True)

    @router.post("/api/apps/{name}/disconnect")
    async def post_disconnect(name: str) -> Disconnected:
        try:
            notice = await run_in_threadpool(disconnect_app, name)
        except CONNECT_ERRORS as error:
            raise HTTPException(422, str(error)) from error
        return Disconnected(ok=True, notice=notice)

    @router.post("/api/apps/{name}/pair")
    async def post_pair(name: str) -> PhoneLink:
        return await _scan(pair and partial(pair, name))

    @router.post("/api/phones/pair")
    async def post_pair_phone() -> PhoneLink:
        return await _scan(pair_dashboard)

    @router.post("/api/tools/{label}/connect")
    async def post_tool(label: str) -> Done:
        problem = await run_in_threadpool(connect_tool, label)
        if problem:
            raise HTTPException(422, problem)
        return Done(ok=True)

    return router
