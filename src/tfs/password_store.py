"""App tokens and API keys, kept in one private .env file in the data folder."""

import ctypes
import hashlib
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from tfs import config


class PasswordStoreError(Exception):
    """The password store could not be used. The message never holds a secret."""


def get(name: str) -> str | None:
    """Return the secret stored under name, or None when there is none."""
    return _read_file().get(_stored_name(name))


def set(name: str, value: str) -> None:
    """Store a secret under name, replacing any earlier one."""
    update(name, lambda _: value)


def delete(name: str) -> None:
    """Remove the secret stored under name. A name with no secret is not an error."""
    update(name, lambda _: None)


def update(name: str, change: Callable[[str | None], str | None]) -> str | None:
    """Read and replace a secret while other processes wait for the new value."""
    with _write_lock():
        secrets = _read_file()
        key = _stored_name(name)
        old = secrets.get(key)
        value = change(old)
        if value == old:
            return value
        if value is None:
            del secrets[key]
        elif "\n" in value or "\r" in value:
            raise PasswordStoreError("A secret cannot contain a line break.")
        else:
            secrets[key] = value
        _write_file(secrets)
        return value


@contextmanager
def _write_lock() -> Iterator[None]:
    # Token rotation invalidates the old pair. A second process must read the replacement.
    folder = config.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        kernel = ctypes.windll.kernel32
        key = hashlib.sha256(os.path.normcase(str(folder.resolve())).encode()).hexdigest()
        kernel.CreateMutexW.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.CreateMutexW(None, False, f"Local\\TFS-env-{key}"))
        if not handle.value:
            raise PasswordStoreError("TFS could not lock its password file.")
        try:
            # An abandoned mutex is ours too. The previous writer used atomic replace.
            if kernel.WaitForSingleObject(handle, 60000) not in (0, 0x80):
                raise PasswordStoreError("The password file is busy. Try again.")
            try:
                yield
            finally:
                kernel.ReleaseMutex(handle)
        finally:
            kernel.CloseHandle(handle)
    else:
        import fcntl

        directory = os.open(folder, os.O_RDONLY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX)
            yield
        finally:
            os.close(directory)


def _stored_name(name: str) -> str:
    return name.upper().replace(":", "_")


def _secrets_path() -> Path:
    return config.data_dir() / ".env"


def _read_file() -> dict[str, str]:
    path = _secrets_path()
    # Raised after the except block: a UnicodeDecodeError holds every byte of the file.
    try:
        lines = [line for line in path.read_text(encoding="utf-8").split("\n") if line]
    except FileNotFoundError:
        return {}
    except ValueError:
        lines = None
    if lines is None or not all("=" in line for line in lines):
        raise PasswordStoreError(
            f"The password file {path} is damaged. Delete it and connect your apps again."
        )
    return dict(line.split("=", 1) for line in lines)


def _write_file(secrets: dict[str, str]) -> None:
    path = _secrets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Every write gets its own file, so two writers never touch each other's data.
    # mkstemp creates the file private, so there is no gap before a mode change.
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.writelines(f"{key}={value}\n" for key, value in secrets.items())
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
