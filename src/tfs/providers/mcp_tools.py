"""AI tools that take TFS as a plain MCP server, by a command they run or a JSON file they read."""

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, eq=False)
class Tool:
    """One AI tool. It has a `command` that adds the server, or a JSON `file` under the home folder."""

    label: str
    command: str | None = None
    argv: tuple[str, ...] = ()
    list_argv: tuple[str, ...] = ("mcp", "list")
    file: str = ""
    key: str = "mcpServers"
    entry: dict = field(default_factory=dict)
    top: dict = field(default_factory=dict)


_ADD = ("mcp", "add", "tfs")
_ARGS = ("-m", "tfs", "mcp")
_RUN = ("{python}", *_ARGS)

TOOLS = (
    Tool("Cursor", file=".cursor/mcp.json", entry={"type": "stdio"}),
    Tool("OpenCode", "opencode", (*_ADD, "--global", "--", *_RUN)),
    Tool("Grok Build", "grok", (*_ADD, "--", *_RUN)),
    Tool("Google Antigravity CLI", "agy", file=".gemini/config/mcp_config.json"),
    Tool(
        "Kiro CLI",
        "kiro-cli",
        (
            "mcp",
            "add",
            "--name",
            "tfs",
            "--command",
            "{python}",
            "--args=-m,tfs,mcp",
            "--scope",
            "global",
        ),
        ("mcp", "list", "global"),
    ),
    Tool("Pi", "pi", (*_ADD, "--", *_RUN)),
    Tool(
        "Meta Muse Code",
        "muse",
        file=".config/muse/settings.json",
        key="mcp_servers",
        entry={"transport": "stdio"},
        top={"schema_version": 1},
    ),
)


def find(tool: Tool, home: Path) -> str | None:
    """Return the tool's program, or its settings folder for a tool with no command. None if absent."""
    if tool.command:
        return shutil.which(tool.command)
    folder = home / Path(tool.file).parent
    return str(folder) if folder.is_dir() else None


def _listed_server(tool: Tool, program: str, run: Callable[[list[str]], tuple[bool, str]]) -> str:
    ok, output = run([program, *tool.list_argv])
    if not ok:
        return "unknown"
    lines = iter(re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines())
    for line in lines:
        if tool.command == "opencode":
            header = re.fullmatch(r"(?:\W*[✓○⚠✗]\s+)?tfs\s+(.+)", line.strip())
            if header:
                command = next(lines, "").lstrip("│┃| \t").rstrip()
                if header[1] == "connected" and command == f"{sys.executable} -m tfs mcp":
                    return "connected"
                return "other"
            continue
        name = re.match(r"^\W*tfs\b", line)
        if name:
            command = line[name.end() :]
            if sys.executable in command and "-m tfs mcp" in command:
                return "connected"
            return "other"
    return "missing"


def is_connected(
    tool: Tool, program: str, home: Path, run: Callable[[list[str]], tuple[bool, str]]
) -> bool:
    """Say whether the tool already has the TFS server: its list names tfs, or its file holds our entry."""
    if not tool.file:
        return _listed_server(tool, program, run) == "connected"
    try:
        servers = json.loads((home / tool.file).read_text(encoding="utf-8"))[tool.key]
        return servers["tfs"] == {**tool.entry, "command": sys.executable, "args": list(_ARGS)}
    except (OSError, ValueError, LookupError, TypeError):
        return False


def _legacy_entry(entry: dict, tool: Tool) -> bool:
    if not isinstance(entry, dict):
        return False
    command = entry.get("command")
    if entry != {**tool.entry, "command": command, "args": ["mcp"]}:
        return False
    if command == "tfs":
        return True
    uv = shutil.which("uv")
    if not isinstance(command, str) or not uv:
        return False
    result = subprocess.run(
        [uv, "tool", "dir", "--bin"], capture_output=True, text=True, check=False
    )
    executable = "tfs.exe" if sys.platform == "win32" else "tfs"
    return result.returncode == 0 and Path(command) == Path(result.stdout.strip()) / executable


def _add_command(
    tool: Tool, program: str, run: Callable[[list[str]], tuple[bool, str]]
) -> str | None:
    state = _listed_server(tool, program, run)
    if state == "connected":
        return None
    if state != "missing":
        return (
            f"Check the existing tfs MCP entry in {tool.label}, then run python -m tfs setup again."
        )
    ok, output = run([program, *(a.replace("{python}", sys.executable) for a in tool.argv)])
    lines = output.strip().splitlines()
    return None if ok else (lines[-1] if lines else "the command failed")


def add(
    tool: Tool, program: str, home: Path, run: Callable[[list[str]], tuple[bool, str]]
) -> str | None:
    """Add the TFS server to one tool. Return the problem, or None on success or when already added."""
    if not tool.file:
        return _add_command(tool, program, run)
    path = home / tool.file
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else "{}"
        data = json.loads(text)
        servers = data.setdefault(tool.key, {})
        wanted = {**tool.entry, "command": sys.executable, "args": list(_ARGS)}
        if servers.get("tfs") == wanted:
            return None
        if "tfs" in servers and not _legacy_entry(servers["tfs"], tool):
            return f"{path} already has a different tfs entry. Rename the entry and run python -m tfs setup again."
        servers["tfs"] = wanted
        for name, value in tool.top.items():
            data.setdefault(name, value)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".tfs-backup"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, AttributeError) as error:
        return f"could not update {path}: {error}"
    return None
