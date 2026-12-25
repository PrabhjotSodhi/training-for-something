"""Find private phone links, name tailnet devices and set up Tailscale Serve."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Literal, NamedTuple

from tfs import config
from tfs.web.server import ServeIdentity

_TARGET = f"http://{config.SCREEN_HOST}:{config.SCREEN_PORT}"
_APPROVAL_PREFIX = "https://login.tailscale.com/"
_INSTALL_PATHS = {
    "win32": Path("C:/Program Files/Tailscale/tailscale.exe"),
    "darwin": Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
}


def _program() -> str | None:
    if program := shutil.which("tailscale"):
        return program
    path = _INSTALL_PATHS.get(sys.platform)
    return str(path) if path and path.is_file() else None


def _run(program: str, *args: str) -> str | None:
    env = {**os.environ, "TAILSCALE_BE_CLI": "1"} if sys.platform == "darwin" else None
    try:
        result = subprocess.run(
            [program, *args],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=5,
            env=env,
            check=False,
        )
        stdout, stderr = result.stdout, result.stderr
        succeeded = result.returncode == 0
    except subprocess.TimeoutExpired as error:
        stdout, stderr = error.stdout or b"", error.stderr or b""
        succeeded = False
    except OSError:
        return None
    output = stdout.decode("utf-8", errors="replace")
    for line in (output + "\n" + stderr.decode("utf-8", errors="replace")).splitlines():
        if line.strip().startswith(_APPROVAL_PREFIX):
            return line.strip()
    return output if succeeded else None


def _read(program: str, *args: str) -> dict | None:
    try:
        data = json.loads(_run(program, *args, "--json") or "")
    except ValueError:
        return None
    # Tailscale can return JSON null when no Serve config exists.
    if data is None:
        return {}
    return data if isinstance(data, dict) else None


def _hostname(program: str, identity: ServeIdentity) -> str:
    status = _read(program, "status") or {}
    identity.login = None
    device = status.get("Self")
    if status.get("BackendState") == "Running" and isinstance(device, dict):
        users = status.get("User")
        if isinstance(users, dict) and isinstance(device.get("UserID"), int):
            match users.get(str(device["UserID"])):
                case {"LoginName": str(login)}:
                    identity.login = login
        name = device.get("DNSName")
        if isinstance(name, str):
            return name.rstrip(".")
    return ""


def _ports(program: str, host: str) -> dict[int, bool] | None:
    """Map occupied ports to whether they privately serve the dashboard."""
    status = _read(program, "serve", "status")
    if status is None:
        return None
    ports = {}
    try:
        for layer in (status, *status.get("Foreground", {}).values()):
            web = layer.get("Web", {})
            tcp = layer.get("TCP", {})
            public = {key for key, enabled in layer.get("AllowFunnel", {}).items() if enabled}
            used = set(tcp) | {key.rsplit(":", 1)[-1] for key in set(web) | public}
            for port in used:
                endpoint = f"{host}:{port}"
                root = web.get(endpoint, {}).get("Handlers", {}).get("/", {})
                private = (
                    endpoint not in public
                    and tcp.get(port, {}).get("HTTPS") is True
                    and root.get("Proxy") == _TARGET
                )
                ports[int(port)] = ports.get(int(port), True) and private
    except (AttributeError, TypeError, ValueError):
        return None
    return ports


def _link(host: str, ports: dict[int, bool]) -> str | None:
    if ports.get(443):
        return f"https://{host}/"
    return next((f"https://{host}:{port}/" for port in sorted(ports) if ports[port]), None)


def phone_link(identity: ServeIdentity) -> str | None:
    """Read the private HTTPS address of the running dashboard."""
    if (program := _program()) and (host := _hostname(program, identity)):
        return _link(host, _ports(program, host) or {})
    return None


def whois(address: str) -> tuple[str, str, str | None] | None:
    """Name the tailnet device at this address: stable id, name and system. None when unknown."""
    program = _program()
    try:
        node = json.loads((program and _run(program, "whois", "--json", address)) or "")["Node"]
        hostinfo = node.get("Hostinfo") or {}
        node_id, name, os = node["StableID"], node["ComputedName"], hostinfo.get("OS")
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(node_id, str) or not isinstance(name, str) or not name:
        return None
    return node_id, name, os if isinstance(os, str) and os else None


def _shell_program(program: str) -> str:
    if sys.platform == "win32":
        return "& '" + program.replace("'", "''") + "'"
    prefix = "TAILSCALE_BE_CLI=1 " if sys.platform == "darwin" else ""
    return prefix + shlex.quote(program)


class Access(NamedTuple):
    """How far this computer is with opening TFS to a phone through Tailscale."""

    step: Literal[
        "install", "sign_in", "turn_on", "approve", "port_taken", "unreadable", "failed", "ready"
    ]
    # The phone's address when ready, or Tailscale's own approval page.
    link: str | None = None
    # What the person can run when another service holds port 443.
    command: str | None = None


def _served(program: str, host: str) -> Access:
    ports = _ports(program, host)
    if ports is None:
        return Access("unreadable")
    if url := _link(host, ports):
        return Access("ready", url)
    if 443 in ports:
        port = next(n for n in range(8443, 65536) if n not in ports)
        command = f"{_shell_program(program)} serve --bg --https={port} {_TARGET}"
        return Access("port_taken", command=command)
    return Access("turn_on")


def _turn_on(program: str, host: str) -> Access:
    """Serve TFS privately, unless it is served already or another service holds port 443."""
    if (access := _served(program, host)).step != "turn_on":
        return access
    output = _run(program, "serve", "--bg", _TARGET)
    if output and output.startswith(_APPROVAL_PREFIX):
        return Access("approve", output)
    if output is not None and (access := _served(program, host)).step == "ready":
        return access
    return Access("failed")


def access(identity: ServeIdentity, *, turn_on: bool = False) -> Access:
    """Say what is left before a phone reaches TFS. Only turn_on changes Tailscale."""
    if not (program := _program()):
        return Access("install")
    if not (host := _hostname(program, identity)):
        return Access("sign_in")
    return _turn_on(program, host) if turn_on else _served(program, host)


def set_up(
    confirm: Callable[[str, bool], bool], print_qr: Callable[[str], None], identity: ServeIdentity
) -> str | None:
    """Set up private phone access and return its verified URL when available."""
    program = _program()
    host = _hostname(program, identity) if program else ""
    if host:
        if not confirm(
            "Tailscale is already on this computer. Use it to open TFS away from home too? "
            "It works anywhere and is more secure.",
            True,
        ):
            return None
    else:
        if not confirm(
            "Use TFS away from home too? Tailscale works anywhere and is more secure. "
            "It is free and needs an account and its app.",
            False,
        ):
            return None
        if not confirm("Do you have a Tailscale account?", False):
            webbrowser.open("https://login.tailscale.com/start")
            print("Create your account in the browser, then press Enter.")
            input()
        while not host:
            if program:
                print("Open Tailscale on this computer and sign in, then press Enter.")
            else:
                webbrowser.open("https://tailscale.com/download")
                print("Install Tailscale on this computer and sign in, then press Enter.")
            input()
            program = _program()
            host = _hostname(program, identity) if program else ""
            if not host and not confirm("Tailscale is still not signed in. Try again?", False):
                return None
        print(
            "Install Tailscale on your phone and sign in with the same account, then press Enter."
        )
        print_qr("https://tailscale.com/download/ios")
        input()
    return _serve(program, host)


def _serve(program: str, host: str) -> str | None:
    access = _served(program, host)
    if access.step == "ready":
        print(f"Tailscale already serves TFS. Open this link on your phone: {access.link}")
        return access.link
    access = _turn_on(program, host)
    if access.step == "approve":
        print(f"Open this link to approve Tailscale Serve: {access.link}", flush=True)
        webbrowser.open(access.link or "")
        input("Press Enter after approval to try again. ")
        access = _turn_on(program, host)
    match access.step:
        case "ready":
            print(f"Open this link on your phone: {access.link}")
            return access.link
        case "port_taken":
            print("Port 443 is in use. TFS kept its settings.")
            print(f"To use another private port, run: {access.command}")
        case "unreadable":
            print("Could not read Tailscale Serve settings. Run python -m tfs setup again.")
        case _:
            print("TFS could not set up the phone link. Run python -m tfs setup again.")
    return None
