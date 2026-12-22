"""The AI tools TFS connects to. Each has a file here that holds what is specific to it."""

import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from tfs.providers import claude_code, codex, mcp_tools

REPO = "PrabhjotSodhi/training-for-something"
MARKETPLACE = "training-for-something"
PLUGIN = f"tfs@{MARKETPLACE}"
_TIMEOUT_S = 120
FIRST_MESSAGE = "Use TFS to help me set my first training goal. Ask me one question at a time."
PLAN_MESSAGE = "Use TFS to build my first training plan for my goal. Ask me one question at a time."
WEEK_MESSAGE = "Use TFS to plan my training for this week. Ask me one question at a time."


class Provider(NamedTuple):
    """One AI tool: its name, its program and the plugin install verb it uses."""

    label: str
    command: str
    install: str


PROVIDERS = tuple(Provider(m.LABEL, m.COMMAND, m.INSTALL) for m in (claude_code, codex))
ALL_TOOLS = (*PROVIDERS, *mcp_tools.TOOLS)


def detect(
    home: Path,
) -> tuple[dict[Provider | mcp_tools.Tool, str | None], set[Provider | mcp_tools.Tool]]:
    """Find each supported tool and check which ones already reach TFS."""
    programs = {tool: find(tool) for tool in PROVIDERS}
    programs.update({tool: mcp_tools.find(tool, home) for tool in mcp_tools.TOOLS})

    def reaches_tfs(tool: Provider | mcp_tools.Tool) -> bool:
        if isinstance(tool, Provider):
            return is_connected(programs[tool], tool, home)
        return mcp_tools.is_connected(tool, programs[tool], home, run_command)

    installed = [tool for tool, program in programs.items() if program]
    with ThreadPoolExecutor(len(ALL_TOOLS)) as pool:
        states = list(pool.map(reaches_tfs, installed))
    return programs, {tool for tool, connected in zip(installed, states, strict=True) if connected}


def run_command(argv: list[str]) -> tuple[bool, str]:
    """Run a command and return whether it succeeded and what it printed."""
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    return done.returncode == 0, done.stdout + done.stderr


def find(provider: Provider) -> str | None:
    """Return the full path of the tool's program, or None when it is not installed."""
    return shutil.which(provider.command)


def _plugin_installed(program: str, provider: Provider) -> bool:
    argv = [program, "plugin", "list"]
    if provider.command == "codex":
        # Without a marketplace, Codex downloads its whole public catalogue.
        argv += ["--marketplace", MARKETPLACE]
    ok, output = run_command(argv)
    return ok and PLUGIN in output


def _server_state(program: str, provider: Provider) -> str:
    argv = [program, "mcp", "get", "tfs"]
    if provider.command == "codex":
        argv.append("--json")
    ok, output = run_command(argv)
    if not ok:
        if "no mcp server named" in output.lower():
            return "missing"
        return "unknown"
    if provider.command == "codex":
        try:
            config, _ = json.JSONDecoder().raw_decode(output.lstrip())
            if not config.get("enabled", True):
                return "other"
            transport = config["transport"]
            command, args = transport["command"], transport["args"]
        except (KeyError, TypeError, ValueError):
            return "unknown"
    else:
        fields = dict(
            line.strip().split(": ", 1) for line in output.splitlines() if ": " in line.strip()
        )
        if fields.get("Scope", "").partition(" (")[0] != "User config":
            return "other"
        command, args = fields.get("Command"), fields.get("Args", "").split()
    return "connected" if command == sys.executable and args == ["-m", "tfs", "mcp"] else "other"


def is_connected(program: str, provider: Provider, home: Path) -> bool:
    """Check the installed plugin and its user-scoped MCP command without starting an MCP server."""
    if not _plugin_installed(program, provider):
        return False
    try:
        if provider.command == "codex":
            path = Path(os.environ.get("CODEX_HOME", home / ".codex")) / "config.toml"
            entry = tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]["tfs"]
        else:
            path = Path(os.environ.get("CLAUDE_CONFIG_DIR", home)) / ".claude.json"
            entry = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]["tfs"]
        return (
            entry.get("enabled", True)
            and entry.get("command") == sys.executable
            and entry.get("args") == ["-m", "tfs", "mcp"]
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def connect(program: str, provider: Provider, say: Callable[[str], None]) -> str | None:
    """Install the skill and connect the local server through this Python environment."""
    state = _server_state(program, provider)
    if state in ("unknown", "other"):
        return (
            "Check the existing tfs MCP entry in your AI tool, then run python -m tfs setup again."
        )
    if _plugin_installed(program, provider):
        if state == "connected":
            return None
        market_action, plugin_action = (
            ("upgrade", "add") if provider.command == "codex" else ("update", "update")
        )
        steps = (
            ["plugin", "marketplace", market_action, MARKETPLACE],
            ["plugin", plugin_action, PLUGIN],
        )
    else:
        steps = (["plugin", "marketplace", "add", REPO], ["plugin", provider.install, PLUGIN])
    for argv in steps:
        say(f"Connecting the TFS skill in {provider.label}")
        ok, _ = run_command([program, *argv])
        if not ok:
            return f"Could not install the TFS skill in {provider.label}."
    if state == "missing":
        scope = ["--scope", "user"] if provider.command == "claude" else []
        ok, _ = run_command(
            [program, "mcp", "add", *scope, "tfs", "--", sys.executable, "-m", "tfs", "mcp"]
        )
        if not ok:
            return f"Could not register the TFS server in {provider.label}."
    return None
