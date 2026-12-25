"""`tfs update`: install the newest TFS release and bring TFS back."""

import argparse
import contextlib
import ctypes
import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from time import monotonic, sleep

# The handoff runs this file with only the standard library while uv replaces TFS.
if __name__ != "__main__":
    from tfs import __version__, config, keep_running
    from tfs.config import auto_enabled
    from tfs.connectors.core.runner import http_get
    from tfs.engine import tfs_answers_ping
    from tfs.providers import PROVIDERS, mcp_tools

    _AI_TOOLS = {
        tool.command: tool.label for tool in (*PROVIDERS, *mcp_tools.TOOLS) if tool.command
    }
else:
    _AI_TOOLS = {}

logger = logging.getLogger(__name__)

RELEASES_URL = "https://api.github.com/repos/PrabhjotSodhi/training-for-something/releases"
RUNNING_FILE = "running"
CHECK_FILE = "update-check.json"
CHECK_EVERY_SECONDS = 24 * 60 * 60
LOCK_RETRY_SECONDS = 10 * 60
# Startup and the watcher share the next wait for the same data folder.
_watch_delays: dict[Path, int] = {}
POLL_SECONDS = 1
STOP_TIMEOUT_SECONDS = 30
PROCESS_QUERY_SECONDS = 30
_SYNCHRONIZE = 0x00100000
_RETRY = "TFS could not update. To try again, stop TFS if it runs, then run:"
_VERSION = re.compile(r"(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?")
_STAGES = ("a", "b", "rc", "")
HEALTH_TIMEOUT = 120
_RESTART_FOR_UPDATE = 75
PENDING = "update-pending"
_PROCESSES = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process"
    " | Select-Object ProcessId, ParentProcessId, Name, CommandLine | ConvertTo-Json -Compress"
)


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the `update` command."""
    parser = subparsers.add_parser("update", help="install the newest TFS release")
    parser.add_argument("--auto", choices=("on", "off"), help="turn automatic updates on or off")
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> int:
    """Update this install and return the exit code."""
    if args.auto:
        config.set_auto(config.data_dir(), args.auto == "on")
        print(f"Automatic updates are {args.auto}.")
        return 0
    windows = sys.platform == "win32"
    return update(
        __version__,
        fetch=_fetch,
        uv=shutil.which("uv"),
        helpers=_helpers if windows else list,
        stop=stop,
        install=_hand_off if windows else _install,
    )


class _EarlyExitError(Exception):
    """Ends the update early with an exit code and the message that says why."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class UpdateLockError(Exception):
    """Setup or the updater could not take the install lock."""


class _UpdateLockBusyError(UpdateLockError):
    """Another process holds the install lock."""


@contextlib.contextmanager
def update_lock(data_dir: Path) -> Iterator[None]:
    """Keep setup prompts and updates from interrupting each other."""
    with contextlib.ExitStack() as stack:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            lock = stack.enter_context(
                contextlib.closing(sqlite3.connect(data_dir / "update.lock", timeout=0))
            )
            lock.execute("BEGIN EXCLUSIVE")
        except (OSError, sqlite3.Error) as error:
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
                raise _UpdateLockBusyError(
                    "Finish or exit setup first, or wait for the current update to finish."
                ) from error
            raise UpdateLockError(f"Could not lock the TFS data folder: {error}") from error
        yield


def update(
    current: str,
    *,
    fetch: Callable[[str], bytes],
    uv: str | None,
    helpers: Callable[[], list[tuple[int, str]]],
    stop: Callable[[], bool],
    install: Callable[[str, Path, bool, str], int],
) -> int:
    """Install the newest release this install takes, if it is newer, and return the exit code.

    helpers lists each helper launcher's process ID and AI tool. stop stops a running
    `python -m tfs start` and says whether one ran. install gets uv, the wheel, whether to start
    TFS again and a notice to print on success.
    """
    wheel = None
    try:
        with update_lock(config.data_dir()):
            version, name, wheel_bytes = _download(current, fetch, uv)
            wheel = _save(name, wheel_bytes)
            stopped = _stop_helpers(helpers)
            restart = _stop_with(stop)
    except UpdateLockError as error:
        print(error, file=sys.stderr)
        return 1
    except _EarlyExitError as ended:
        if wheel:
            shutil.rmtree(wheel.parent, ignore_errors=True)
        print(ended, file=sys.stderr if ended.code else sys.stdout)
        return ended.code
    print(f"Installing TFS {version}", flush=True)
    try:
        notice = f"TFS updated to {version}. Restart your AI tools to use the new version."
        return install(uv, wheel, restart, notice if stopped else "")
    except OSError as error:
        print(f"Could not install TFS: {error}", file=sys.stderr)
        return 1


def _download(
    current: str, fetch: Callable[[str], bytes], uv: str | None
) -> tuple[str, str, bytes]:
    """Return the version, file name and verified bytes of the wheel to install."""
    try:
        found = _newest(json.loads(fetch(RELEASES_URL)), current)
        if found is None:
            raise _EarlyExitError(0, f"You have the latest TFS, {current}.")
        if uv is None:
            raise _EarlyExitError(
                1, "TFS needs uv to update. Install uv, then run python -m tfs update again."
            )
        version, asset = found
        print(f"Downloading TFS {version}", flush=True)
        wheel_bytes = _verified(asset, fetch)
    except (OSError, ValueError, LookupError, TypeError) as error:
        raise _EarlyExitError(1, f"Could not read the TFS releases on GitHub: {error}") from error
    return version, asset["name"], wheel_bytes


def _verified(asset: dict, fetch: Callable[[str], bytes]) -> bytes:
    wheel_bytes = fetch(asset["browser_download_url"])
    if asset.get("digest") != "sha256:" + hashlib.sha256(wheel_bytes).hexdigest():
        raise _EarlyExitError(
            1, "The download does not match the release, so TFS installed nothing."
        )
    return wheel_bytes


def _save(name: str, wheel_bytes: bytes) -> Path:
    """Write the wheel to a new temp folder and return its path."""
    try:
        wheel = Path(tempfile.mkdtemp()) / Path(name).name
        wheel.write_bytes(wheel_bytes)
    except OSError as error:
        raise _EarlyExitError(1, f"Could not save the TFS download: {error}") from error
    return wheel


def _stop_helpers(helpers: Callable[[], list[tuple[int, str]]]) -> bool:
    """Stop this install's helper trees and say whether any were stopped."""
    stopped = False
    try:
        for process_id, tool in helpers():
            failure = f"Could not stop the TFS helper for {tool}. TFS is unchanged."
            try:
                result = subprocess.run(
                    [shutil.which("taskkill") or "taskkill", "/PID", str(process_id), "/T", "/F"],
                    capture_output=True,
                    timeout=STOP_TIMEOUT_SECONDS,
                    check=False,
                )
                if result.returncode:
                    if (process_id, tool) not in helpers():
                        continue
                    raise _EarlyExitError(1, failure)
                if not _ended(process_id, STOP_TIMEOUT_SECONDS):
                    raise _EarlyExitError(1, failure)
            except (OSError, subprocess.SubprocessError) as error:
                raise _EarlyExitError(1, failure) from error
            stopped = True
        return stopped
    except KeyboardInterrupt:
        raise _EarlyExitError(1, "Update cancelled. TFS is unchanged.") from None
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise _EarlyExitError(1, f"Could not check which programs use TFS: {error}") from error


def _stop_with(stop: Callable[[], bool]) -> bool:
    """Stop TFS and say whether it ran."""
    try:
        return stop()
    except KeyboardInterrupt:
        raise _EarlyExitError(
            1, "Update cancelled after TFS was told to stop. Run python -m tfs start to use TFS."
        ) from None
    except TimeoutError:
        raise _EarlyExitError(
            1,
            f"TFS did not stop within {STOP_TIMEOUT_SECONDS} seconds, so the update installed"
            " nothing. Run python -m tfs update again once TFS has stopped.",
        ) from None


def _newest(releases: list[dict], current: str) -> tuple[str, dict] | None:
    """Return the version and wheel of the highest release this install takes, if newer."""
    takes_prereleases = _key(current)[1] < _STAGES.index("")
    eligible = []
    for release in releases:
        version = release["tag_name"].removeprefix("v")
        wheel = _wheel(release, version)
        if wheel and (takes_prereleases or not release["prerelease"]):
            eligible.append((version, wheel))
    newest = max(eligible, key=lambda found: _key(found[0]), default=None)
    return newest if newest and _key(newest[0]) > _key(current) else None


def _key(version: str) -> tuple[list[int], int, int]:
    """Sort key for versions like 1.2.0, 1.2.0a3, 1.2.0b1 and 1.2.0rc2."""
    match = _VERSION.fullmatch(version)
    if match is None:
        raise ValueError(f"TFS cannot compare the version {version!r}.")
    release, stage, number = match.groups()
    return [int(part) for part in release.split(".")], _STAGES.index(stage or ""), int(number or 0)


def _wheel(release: dict, version: str) -> dict | None:
    if release["draft"] or release["tag_name"].removeprefix("v") != version:
        return None
    return next(
        (
            a
            for a in release["assets"]
            if a["name"].startswith(f"training_for_something_engine-{version}-")
            and a["name"].endswith(".whl")
            and Path(a["name"]).name == a["name"]
        ),
        None,
    )


def _fetch(url: str) -> bytes:
    status, _, body = http_get(url, {"User-Agent": "tfs"})
    if status != 200:
        raise OSError(f"GitHub answered {status} for {url}")
    return body


def watch(data_dir: Path, ready: Callable[[str], None]) -> None:
    """Check for updates and hand a verified update to the engine."""
    while True:
        if delay := _watch_delays.pop(data_dir, 0):
            sleep(delay)
        if attempt := prepare_auto(data_dir):
            ready(attempt)
            return
        if not auto_enabled(data_dir) and (notice := check(data_dir)):
            print(notice, flush=True)


def check(data_dir: Path, *, fetch: Callable[[str], bytes] = _fetch) -> str | None:
    """Look for a newer release and keep the answer in the data folder.

    Return the notice the first time a version is found. Offline or with
    TFS_NO_UPDATE_CHECK=1, return None.
    """
    if os.environ.get("TFS_NO_UPDATE_CHECK") == "1":
        return None
    try:
        found = _newest(json.loads(fetch(RELEASES_URL)), __version__)
    except (OSError, ValueError, LookupError, TypeError):
        return None
    newer = found[0] if found else None
    told = _cache(data_dir).get("told")
    cache = {"current": __version__, "newer": newer, "told": newer or told}
    unfinished = data_dir / f"{CHECK_FILE}.tmp"
    try:
        unfinished.write_text(json.dumps(cache), encoding="utf-8")
        unfinished.replace(data_dir / CHECK_FILE)
    except OSError as error:
        logger.warning("TFS could not save its update check, and tries again tomorrow: %s", error)
    return f"TFS {newer} is ready. Run python -m tfs update." if newer and newer != told else None


def available(data_dir: Path) -> str | None:
    """Return the newer version that the last check found for this install, or None."""
    if auto_enabled(data_dir):
        return None
    cache = _cache(data_dir)
    return cache.get("newer") if cache.get("current") == __version__ else None


def _cache(data_dir: Path) -> dict:
    try:
        cache = json.loads((data_dir / CHECK_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cache if isinstance(cache, dict) else {}


def _processes() -> dict[int, dict]:
    """List this computer's processes by id."""
    listing = subprocess.run(
        [shutil.which("powershell") or "powershell", "-NoProfile", "-Command", _PROCESSES],
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=PROCESS_QUERY_SECONDS,
    ).stdout
    return {process["ProcessId"]: process for process in json.loads(listing)}


def _helpers() -> list[tuple[int, str]]:
    """Find each helper launcher's process ID and the AI tool that owns it."""
    processes = _processes()
    helpers = []
    executable = sys.executable.lower()
    for process in processes.values():
        line = (process["CommandLine"] or "").lower().removesuffix(" --read-only")
        launcher = processes.get(process["ParentProcessId"], {})
        if line in (f'"{executable}" -m tfs mcp', f"{executable} -m tfs mcp"):
            tool = launcher.get("Name", "").lower().removesuffix(".exe")
            helpers.append((process["ProcessId"], _AI_TOOLS.get(tool, "An AI tool")))
            continue
        # tfs.exe starts this install's python, whose command line names it and ends in mcp.
        if (
            line.startswith((f'"{executable}" ', f"{executable} "))
            and line.split()[-1].strip('"') == "mcp"
            and launcher.get("Name") == "tfs.exe"
        ):
            tool = processes.get(launcher["ParentProcessId"], {}).get("Name") or ""
            name = _AI_TOOLS.get(tool.lower().removesuffix(".exe"), "An AI tool")
            helpers.append((launcher["ProcessId"], name))
    return helpers


def _updater_ids(processes: dict[int, dict]) -> list[int]:
    """Wait only for this updater and its virtual-environment Python parent."""
    ids = [os.getpid()]
    parent = processes.get(processes.get(os.getpid(), {}).get("ParentProcessId"))
    while parent and parent["ProcessId"] not in ids and parent["Name"].lower() == "python.exe":
        command = (parent.get("CommandLine") or "").lower()
        python = sys.executable.lower()
        if command not in (f'"{python}" -m tfs update', f"{python} -m tfs update"):
            break
        ids.append(parent["ProcessId"])
        parent = processes.get(parent["ParentProcessId"])
    return ids


def stop() -> bool:
    """Stop a running `tfs start`, wait until it has ended and say whether one ran."""
    if not tfs_answers_ping(config.SCREEN_PORT):
        return False
    running = config.data_dir() / RUNNING_FILE
    try:
        start_id = int(running.read_text())
    except (OSError, ValueError):
        print("Press Ctrl+C where TFS runs to continue.", flush=True)
        while tfs_answers_ping(config.SCREEN_PORT):
            sleep(POLL_SECONDS)
        return True
    running.unlink(missing_ok=True)
    print("Stopping TFS", flush=True)
    if not _ended(start_id, STOP_TIMEOUT_SECONDS):
        raise TimeoutError
    return True


def _ended(process_id: int, timeout: float) -> bool:
    """Wait up to timeout seconds for the process to end and say whether it did."""
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_SYNCHRONIZE, False, process_id)
        if not handle:
            return True
        try:
            return kernel32.WaitForSingleObject(handle, int(timeout * 1000)) == 0
        finally:
            kernel32.CloseHandle(handle)
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            os.kill(process_id, 0)
        except ProcessLookupError:
            return True
        sleep(0.1)
    return False


def _install(uv: str, wheel: Path, restart: bool, notice: str) -> int:
    installed = _install_wheel(uv, wheel)
    if installed:
        shutil.rmtree(wheel.parent)
        if notice:
            print(notice, flush=True)
    else:
        print(
            f"{_RETRY} uv pip install --python {shlex.quote(sys.executable)} {shlex.quote(str(wheel))}",
            file=sys.stderr,
        )
    if restart:
        start = subprocess.Popen([sys.executable, "-m", "tfs", "start", "--open"])
        # Ctrl+C reaches both processes. This one waits while TFS stops cleanly.
        with contextlib.suppress(KeyboardInterrupt):
            start.wait()
        start.wait()
    return 0 if installed else 1


def _hand_off(uv: str, wheel: Path, restart: bool, notice: str) -> int:
    """Install from a new window once this process ends, so Windows can replace loaded packages."""
    retry = f"uv pip install --python {_quoted(sys.executable)} {_quoted(wheel)}"
    start = (
        f"Write-Host 'Keep this window open.'; & {_quoted(sys.executable)} -m tfs start --open"
        if restart
        else ""
    )
    script = (
        f"& {_quoted(uv)} pip install --python {_quoted(sys.executable)} {_quoted(wheel)}\n"
        "if ($? -and $LASTEXITCODE -eq 0) {"
        f" Remove-Item -LiteralPath {_quoted(wheel.parent)} -Recurse;"
        f" Write-Host {_quoted(notice or 'TFS is updated.')} }}\n"
        f"else {{ Write-Host {_quoted(_RETRY)}; Write-Host {_quoted(retry)} }}\n"
        f"{start}\n"
    )
    _windows_handoff(script, keep_open=True)
    print("TFS finishes updating in a new window.")
    return 0


def _quoted(text: object) -> str:
    """Quote text as a PowerShell string that expands nothing."""
    return (
        "'" + str(text).translate({ord(ch): "'" + ch for ch in "'\u2018\u2019\u201a\u201b"}) + "'"
    )


def _install_wheel(uv: str, wheel: Path) -> bool:
    return (
        subprocess.run(
            [uv, "pip", "install", "--python", sys.executable, wheel], check=False
        ).returncode
        == 0
    )


def prepare_auto(data_dir: Path, *, fetch: Callable[[str], bytes] = _fetch) -> str | None:
    """Stage both verified wheels and return the installer if a restart is needed."""
    _watch_delays[data_dir] = CHECK_EVERY_SECONDS
    if not auto_enabled(data_dir):
        return None
    try:
        with update_lock(data_dir):
            if (data_dir / PENDING).exists():
                return None
            return _prepare_auto(data_dir, fetch)
    except (
        UpdateLockError,
        OSError,
        ValueError,
        LookupError,
        TypeError,
        subprocess.SubprocessError,
        _EarlyExitError,
    ) as error:
        if isinstance(error, _UpdateLockBusyError):
            _watch_delays[data_dir] = LOCK_RETRY_SECONDS
        logger.info("Automatic update deferred: %s", error)
        return None


def _prepare_auto(data_dir: Path, fetch: Callable[[str], bytes]) -> str | None:
    releases = json.loads(fetch(RELEASES_URL))
    stable = [
        r
        for r in releases
        if not r["prerelease"] and _key(r["tag_name"].removeprefix("v"))[1] == _STAGES.index("")
    ]
    skipped = data_dir / "update-skipped"
    floor = max(__version__, skipped.read_text() if skipped.exists() else __version__, key=_key)
    found = _newest(stable, floor)
    uv = shutil.which("uv")
    if not found or not uv or _defer_install(data_dir):
        return None
    version, asset = found
    previous = next((w for r in releases if (w := _wheel(r, __version__))), None)
    if previous is None:
        previous = _wheel(json.loads(fetch(f"{RELEASES_URL}/tags/v{__version__}")), __version__)
    if previous is None:
        return None
    _stage(data_dir, version, asset, previous, fetch)
    return uv


def _stage(
    data_dir: Path,
    version: str,
    asset: dict,
    previous: dict,
    fetch: Callable[[str], bytes],
) -> None:
    candidate_bytes = _verified(asset, fetch)
    previous_bytes = _verified(previous, fetch)
    pending = data_dir / PENDING
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir) as folder:
        staging = Path(folder) / PENDING
        staging.mkdir()
        (staging / asset["name"]).write_bytes(candidate_bytes)
        (staging / previous["name"]).write_bytes(previous_bytes)
        record = [
            os.getpid(),
            asset["name"],
            previous["name"],
            version,
            __version__,
            previous["digest"],
            asset["digest"],
        ]
        (staging / "request").write_text(json.dumps(record))
        staging.rename(pending)


def hand_off_auto(data_dir: Path, uv: str, flags: list[str], *, recover: bool = False) -> int:
    """Run the health check outside the engine so a broken release can be replaced."""
    if (
        not recover
        and sys.platform != "win32"
        and os.environ.get("TFS_UPDATE_PARENT") == str(os.getppid())
    ):
        return _RESTART_FOR_UPDATE
    mode = "recover" if recover else "install"
    if sys.platform == "win32":
        command = [sys.executable, "-I", "-S", __file__, mode, str(data_dir), uv, *flags]
        script = "& " + " ".join(map(_quoted, command))
        if keep_running.HIDDEN in os.environ:
            # The process that starts TFS again ends for the update, so a later crash starts a new one.
            start = [sys.executable, "-m", "tfs", "start", "--hidden", *flags]
            script += (
                f"\nif ($LASTEXITCODE -notin 0, {keep_running.REFUSED})"
                f" {{ & {' '.join(map(_quoted, start))} }}"
            )
        _windows_handoff(script, keep_open=False)
        return 0
    return supervise(data_dir, uv, flags, recover=recover)


def _windows_handoff(script: str, *, keep_open: bool) -> None:
    try:
        waits = ", ".join(str(process_id) for process_id in _updater_ids(_processes()))
    except (OSError, subprocess.SubprocessError, ValueError):
        waits = str(os.getpid())
    powershell = shutil.which("powershell") or "powershell"
    script = f"Wait-Process -Id {waits} -ErrorAction SilentlyContinue\n" + script
    subprocess.Popen(
        [powershell, *(["-NoExit"] if keep_open else []), "-NoProfile", "-Command", script],
        # TFS started at sign-in has no window, and its update opens none.
        creationflags=subprocess.CREATE_NEW_CONSOLE
        if ctypes.windll.kernel32.GetConsoleWindow()
        else subprocess.CREATE_NO_WINDOW,
    )


def before_start(
    data_dir: Path, flags: list[str], candidate: str | None, *, setup: bool
) -> int | None:
    """Hand off an update before starting the engine, or let startup proceed."""
    _watch_delays[data_dir] = 0 if setup and auto_enabled(data_dir) else CHECK_EVERY_SECONDS
    if (data_dir / PENDING).exists():
        if candidate == __version__:
            return None
        return _resume(data_dir, flags)
    if candidate:
        return 1
    if setup:
        return None
    if auto_enabled(data_dir):
        if not tfs_answers_ping(config.SCREEN_PORT) and (attempt := prepare_auto(data_dir)):
            return hand_off_auto(data_dir, attempt, flags)
    elif notice := check(data_dir):
        print(notice, flush=True)
    return None


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        return not _ended(pid, 0)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _resume(data_dir: Path, flags: list[str]) -> int:
    pending = data_dir / PENDING
    pid = json.loads((pending / "request").read_text())[0]
    child = pending / "child"
    if _alive(pid) or (child.exists() and _alive(int(child.read_text()))):
        print("An automatic update is in progress.", file=sys.stderr)
        return keep_running.refusal()
    if not (uv := shutil.which("uv")):
        print("TFS needs uv to recover the interrupted update.", file=sys.stderr)
        return keep_running.refusal()
    return hand_off_auto(data_dir, uv, flags, recover=True)


def report_healthy(data_dir: Path, version: str) -> None:
    """Signal that the engine and all its listeners started."""
    (data_dir / PENDING / "healthy").write_text(version)


def record_backup(data_dir: Path, backup: Path) -> None:
    """Record the exact migration backup before the database changes."""
    (data_dir / PENDING / "backup").write_text(backup.name, encoding="utf-8")


def take_notice(data_dir: Path) -> str | None:
    """Claim the next dashboard notice once across both listeners."""
    source = data_dir / "update-notice"
    try:
        message = source.read_text(encoding="utf-8")
        source.unlink()
    except FileNotFoundError:
        return None
    return message


def _terminate(child: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(
            [shutil.which("taskkill") or "taskkill", "/PID", str(child.pid), "/T", "/F"], check=True
        )
    else:
        child.kill()
    child.wait()


def _healthy(child: subprocess.Popen, pending: Path, version: str) -> bool:
    deadline = monotonic() + HEALTH_TIMEOUT
    signal = pending / "healthy"
    while monotonic() < deadline:
        if signal.exists() and signal.read_text() == version:
            return True
        if child.poll() is not None:
            return False
        sleep(POLL_SECONDS)
    if child.poll() is None:
        _terminate(child)
    return False


def _restore(data_dir: Path, pending: Path) -> None:
    marker = pending / "backup"
    if marker.exists():
        backup = data_dir / "backups" / Path(marker.read_text(encoding="utf-8")).name
        # SQLite's backup API also replaces pages still present in the destination WAL.
        with (
            contextlib.closing(
                sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)
            ) as saved,
            contextlib.closing(sqlite3.connect(data_dir / "tfs.db")) as db,
        ):
            saved.backup(db)


def supervise(
    data_dir: Path,
    uv: str,
    flags: list[str],
    *,
    recover: bool = False,
) -> int:
    """Install, wait for this release's listeners, and recover if startup fails."""
    while True:
        # A second start can reach recovery during the Windows handoff.
        try:
            with update_lock(data_dir):
                if not (data_dir / PENDING / "request").exists():
                    return 1
                child = _switch(data_dir, uv, flags, recover=recover)
        except UpdateLockError as error:
            print(error, file=sys.stderr)
            return 1
        if child is None:
            return 1
        with contextlib.suppress(KeyboardInterrupt):
            child.wait()
        code = child.wait()
        if code != _RESTART_FOR_UPDATE:
            return code
        recover = False


def _switch(
    data_dir: Path,
    uv: str,
    flags: list[str],
    *,
    recover: bool,
) -> subprocess.Popen | None:
    pending = data_dir / PENDING
    command = [sys.executable, "-m", "tfs", "start", *flags]
    env = {**os.environ, "TFS_UPDATE_PARENT": str(os.getpid())}
    if not recover and _defer_install(data_dir):
        shutil.rmtree(pending)
        return subprocess.Popen(command, env=env)
    _, target, kept, version, old, digest, target_digest = json.loads(
        (pending / "request").read_text()
    )
    wheel = pending / Path(target).name
    previous = data_dir / "previous-release" / Path(kept).name
    staged = pending / previous.name
    if not recover and not (_matches(wheel, target_digest) and _matches(staged, digest)):
        shutil.rmtree(pending)
        return subprocess.Popen(command, env=env)
    if staged.exists():
        previous.parent.mkdir(exist_ok=True)
        staged.replace(previous)
        for other in previous.parent.glob("*.whl"):
            if other != previous:
                other.unlink()
    child = None
    if not recover and _install_wheel(uv, wheel):
        with contextlib.suppress(OSError):
            child = subprocess.Popen(command, env={**env, "TFS_UPDATE_VERSION": version})
            (pending / "child").write_text(str(child.pid))
    signal = pending / "healthy"
    if (recover and signal.exists() and signal.read_text() == version) or (
        child and _healthy(child, pending, version)
    ):
        message = f"TFS updated to {version}."
        (data_dir / "update-skipped").unlink(missing_ok=True)
    else:
        if not _matches(previous, digest) or not _install_wheel(uv, previous):
            print("TFS could not reinstall the previous release.", file=sys.stderr)
            return None
        _restore(data_dir, pending)
        (data_dir / "update-skipped").write_text(version)
        message = f"TFS {version} could not start, so TFS went back to {old}."
        child = None
    notice = pending / "notice"
    notice.write_text(message, encoding="utf-8")
    notice.replace(data_dir / "update-notice")
    print(message, flush=True)
    shutil.rmtree(pending)
    if child is None:
        child = subprocess.Popen(command, env=env)
    return child


def _matches(wheel: Path, digest: str) -> bool:
    return "sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest() == digest


def _defer_install(data_dir: Path) -> bool:
    if (data_dir / "auto-update-off").exists() or os.environ.get("TFS_NO_UPDATE_CHECK") == "1":
        return True
    try:
        return sys.platform == "win32" and bool(_helpers())
    except (OSError, subprocess.SubprocessError, ValueError):
        return True


if __name__ == "__main__":
    mode, folder, installer, *options = sys.argv[1:]
    raise SystemExit(supervise(Path(folder), installer, options, recover=mode == "recover"))
