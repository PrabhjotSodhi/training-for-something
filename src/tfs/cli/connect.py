"""`tfs connect NAME`: ask for what the app needs, check it and turn the source on."""

import argparse
import contextlib
import getpass
import json
import sys
from datetime import UTC, datetime
from functools import partial
from importlib.util import find_spec
from pathlib import Path

from tfs import browser_sign_in, config, password_store
from tfs.cli import terminal_command
from tfs.connectors.core import runner
from tfs.connectors.core.contract import load_manifest, load_manifests, to_utc_text
from tfs.persistence import sqlite
from tfs.persistence.migrations import BackupFailedError, DatabaseTooNewError, migrate
from tfs.scheduling import jobs
from tfs.web.server import BrowserSignIn, make_server

_CONNECT_TIMEOUT_S = 60


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the `connect` command."""
    parser = subparsers.add_parser("connect", help="connect an app and turn its source on")
    parser.add_argument("name", help="the connector id, for example hevy")
    parser.add_argument("--module", help=argparse.SUPPRESS)
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> int:
    """Connect the named app and return the exit code."""
    manifest = _manifest(args.name, args.module)
    if manifest is None:
        print(f"No connector named {args.name}.", file=sys.stderr)
        return 2
    answers = {
        ask["key"]: (getpass.getpass if ask["secret"] else input)(f"{ask['label']}: ")
        for ask in manifest["asks"]
    }
    try:
        connect_source(args.name, answers, module=args.module)
    except (
        runner.ConnectorUserError,
        runner.RunnerTimeoutError,
        runner.RunnerFailedError,
        password_store.PasswordStoreError,
        DatabaseTooNewError,
        BackupFailedError,
    ) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Connected {manifest['label']}. Run {terminal_command('sync')} to fetch your data.")
    return 0


def connect_source(
    name: str,
    answers: dict[str, str],
    *,
    module: str | None = None,
    sign_in: BrowserSignIn | None = None,
) -> None:
    """Check the answers with the connector, store the secrets it returns and enable the source."""
    manifest = _manifest(name, module)
    if manifest is None:
        raise runner.ConnectorUserError(f"No connector named {name}.")
    if "sign_in" in manifest:
        try:
            browser_sign_in.connect(
                name, manifest["sign_in"], answers, partial(_browser_code, sign_in)
            )
        except (ValueError, OSError) as error:
            raise runner.ConnectorUserError(str(error)) from None
    else:
        result = runner.run(
            name, "connect", {"answers": answers}, timeout_s=_CONNECT_TIMEOUT_S, module=module
        )
        for key, value in result.get("secrets", {}).items():
            password_store.set(f"{name}:{key}", value)
    config.data_dir().mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite.connect(config.db_path())) as conn:
        migrate(conn)
        with sqlite.transaction(conn):
            conn.execute(
                "INSERT INTO sources (connector, enabled) VALUES (?, 1)"
                " ON CONFLICT (connector) DO UPDATE SET enabled = 1, last_error = NULL",
                (name,),
            )
            jobs.resume_auth(conn, name, to_utc_text(datetime.now(UTC)))


def disconnect_source(name: str, *, module: str | None = None) -> str | None:
    """Tell the app, forget its secrets, turn the source off and drop its waiting sends.

    Imported records stay. Return a notice when the app could not be told.
    """
    manifest = _manifest(name, module)
    if manifest is None:
        raise runner.ConnectorUserError(f"No connector named {name}.")
    keys = [ask["key"] for ask in manifest["asks"]]
    stored = password_store.get(f"{name}:oauth")
    secrets = (
        json.loads(stored)
        if stored
        else {key: value for key in keys if (value := password_store.get(f"{name}:{key}"))}
    )
    notice = None
    if secrets:
        try:
            runner.run(
                name,
                "disconnect",
                {"secrets": secrets},
                timeout_s=_CONNECT_TIMEOUT_S,
                module=module,
            )
        except runner.ConnectorUserError as error:
            notice = f"Disconnected on this computer. {error}"
        except (runner.RunnerTimeoutError, runner.RunnerFailedError):
            notice = (
                f"Disconnected on this computer. {manifest['label']} did not answer,"
                " so it may still list TFS."
            )
    for key in [*keys, "oauth"]:
        password_store.delete(f"{name}:{key}")
    with contextlib.closing(sqlite.connect(config.db_path())) as conn:
        migrate(conn)
        with sqlite.transaction(conn):
            conn.execute("UPDATE sources SET enabled = 0 WHERE connector = ?", (name,))
            # Sessions it already holds stay in the app. TFS stops tracking them, so the plan
            # can change without asking to reconnect first.
            conn.execute("DELETE FROM remote_links WHERE connector = ?", (name,))
            conn.execute(
                "UPDATE jobs SET status = 'cancelled'"
                " WHERE connector = ? AND status IN ('pending', 'not_sent')",
                (name,),
            )
    return notice


def _browser_code(sign_in: BrowserSignIn | None, url: str, state: str) -> str:
    if sign_in is not None:
        return sign_in.authorize(url, state)
    receiver = BrowserSignIn()
    try:
        server = make_server(
            config.SCREEN_HOST, config.SCREEN_PORT, push_handler=None, sign_in=receiver
        )
    except OSError:
        raise ValueError(
            "The TFS port is in use. Close the running TFS terminal and run python -m tfs setup."
        ) from None
    try:
        server.start()
        return receiver.authorize(url, state)
    finally:
        server.stop()


def _manifest(name: str, module: str | None) -> dict | None:
    if module is None:
        return load_manifests().get(name)
    spec = find_spec(module)
    if spec is None or spec.origin is None:
        raise ValueError(f"The connector module {module} cannot be found.")
    return load_manifest(Path(spec.origin).parent / "manifest.json")
