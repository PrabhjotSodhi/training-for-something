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
    for attempt in range(2):
        ports = _ports(program, host)
        if ports is None:
            print("Could not read Tailscale Serve settings. Run python -m tfs setup again.")
            return None
        if url := _link(host, ports):
            print(f"Tailscale already serves TFS. Open this link on your phone: {url}")
            return url
        if 443 in ports:
            port = next((n for n in range(8443, 65536) if n not in ports), None)
            print("Port 443 is in use. TFS kept its settings.")
            if port:
                print(
                    f"To use another private port, run: {_shell_program(program)} serve --bg --https={port} {_TARGET}"
                )
            return None
        output = _run(program, "serve", "--bg", _TARGET)
        if output and output.startswith(_APPROVAL_PREFIX) and attempt == 0:
            print(f"Open this link to approve Tailscale Serve: {output}", flush=True)
            webbrowser.open(output)
            input("Press Enter after approval to try again. ")
            continue
        if output is not None and (url := _link(host, _ports(program, host) or {})):
            print(f"Open this link on your phone: {url}")
            return url
        break
    print("TFS could not set up the phone link. Run python -m tfs setup again.")
    return None
