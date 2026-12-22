"""Start TFS when the person signs in to this computer.

The operating system's own entry is the only record, so turning it off there turns it off here.
"""

import os
import plistlib
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAME = "Training For Something"
_ARGUMENTS = ["-m", "tfs", "start", "--hidden"]


def is_on() -> bool | None:
    """Say whether this copy of TFS starts at sign-in. None when it cannot."""
    # The entry carries no TFS_HOME, so it would open the default folder instead of this one.
    if "TFS_HOME" in os.environ:
        return None
    if sys.platform == "win32":
        return _windows_entry() == _windows_command()
    try:
        saved = _entry_path().read_bytes()
    except FileNotFoundError:
        return False
    if sys.platform == "darwin":
        return plistlib.loads(saved)["ProgramArguments"] == [sys.executable, *_ARGUMENTS]
    return saved == _entry()


def turn(on: bool) -> None:
    """Add this copy of TFS to the programs that start at sign-in, or take TFS out."""
    if sys.platform == "win32":
        _turn_windows(on)
    elif on:
        _entry_path().parent.mkdir(parents=True, exist_ok=True)
        _entry_path().write_bytes(_entry())
    else:
        _entry_path().unlink(missing_ok=True)


def _entry_path() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents/training-for-something.plist"
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "autostart/training-for-something.desktop"


def _entry() -> bytes:
    if sys.platform == "darwin":
        return plistlib.dumps(
            {
                "Label": "training-for-something",
                "ProgramArguments": [sys.executable, *_ARGUMENTS],
                # launchd gives a short PATH, where TFS would not find uv or the AI tools.
                "EnvironmentVariables": {"PATH": os.environ["PATH"]},
                "RunAtLoad": True,
            }
        )
    command = f'"{sys.executable}" {" ".join(_ARGUMENTS)}'
    return f"[Desktop Entry]\nType=Application\nName={_NAME}\nExec={command}\n".encode()


def _windows_command() -> str:
    # pythonw has no console, so no window shows while TFS starts.
    return subprocess.list2cmdline(
        [str(Path(sys.executable).with_name("pythonw.exe")), *_ARGUMENTS]
    )


def _windows_entry() -> str | None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key, suppress(FileNotFoundError):
        return winreg.QueryValueEx(key, _NAME)[0]
    return None


def _turn_windows(on: bool) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, _NAME, 0, winreg.REG_SZ, _windows_command())
        else:
            with suppress(FileNotFoundError):
                winreg.DeleteValue(key, _NAME)
