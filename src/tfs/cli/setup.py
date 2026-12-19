"""`tfs setup`: connect the AI tools and the apps in one guided run, then start TFS."""

import argparse
import contextlib
import io
import itertools
import secrets
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path

import questionary
from questionary import Separator, Style

from tfs import config, password_store, providers
from tfs.cli import _tailscale, import_, start, terminal_command, update
from tfs.cli.connect import connect_source
from tfs.cli.start import print_qr
from tfs.connectors.core import runner
from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.importer.session import sync
from tfs.persistence import sqlite
from tfs.persistence.migrations import BackupFailedError, DatabaseTooNewError, migrate
from tfs.providers import mcp_tools
from tfs.web import setup_page
from tfs.web.pairing import make_pairing_link, wifi_host
from tfs.web.server import BrowserSignIn, HomeWifi
from tfs.web.setup_page import fill_link

# prompt_toolkit raises this on Windows when the terminal is not a real console, such as Git Bash.
# Its module refuses to import on other systems, so the tuple stays empty there.
_NO_CONSOLE: tuple[type[Exception], ...] = ()
if sys.platform == "win32":
    from prompt_toolkit.output.win32 import NoConsoleScreenBufferError

    _NO_CONSOLE = (NoConsoleScreenBufferError,)

_SCAN_HINT_S = 30
_EARLY_OPEN_S = 20
_HOME_SCREEN = (
    "Recommended: add TFS to your phone's home screen so you never type this address.\n"
    "  iPhone: in Safari, tap Share, then Add to Home Screen.\n"
    "  Android: in Chrome, tap the menu, then Add to Home screen."
)
_BOLD, _GREEN, _RED, _DIM = "bold", "fg:ansigreen", "fg:ansired", "fg:ansibrightblack"
# prompt_toolkit draws ticked items reversed (white background) unless the style says otherwise.
_CHECKLIST_STYLE = Style(
    [("selected", f"noreverse {_GREEN}"), ("pointer", "fg:ansicyan bold"), ("separator", _DIM)]
)
_CHECKLIST_HINT = Separator("  ↑↓ move · space pick · enter continue")

_CONNECT_ERRORS = (
    runner.ConnectorUserError,
    runner.RunnerTimeoutError,
    runner.RunnerFailedError,
    password_store.PasswordStoreError,
    DatabaseTooNewError,
    BackupFailedError,
)


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the `setup` command."""
    parser = subparsers.add_parser("setup", help="connect AI tools and apps, then start TFS")
    parser.add_argument(
        "--browser", action="store_true", help="start TFS and finish setup in your browser"
    )
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> int:
    """Walk the person through setup and return the exit code."""
    if args.browser:
        return _browser_setup()
    if not sys.stdin.isatty():
        print("Run python -m tfs setup in a terminal.", file=sys.stderr)
        return 1
    try:
        data_dir = config.data_dir()
        with update.update_lock(data_dir):
            first_tool = _connect_ai_tools()
            manifests = load_manifests()
            picked = _pick_apps(manifests)
            pair_over_wifi = start._check_firewall(setup=True)

        def offer_tailscale(wifi: HomeWifi) -> str | None:
            return _tailscale.set_up(
                lambda text, default: _ask(questionary.confirm(text, default=default)),
                print_qr,
                wifi.serve_identity,
            )

        start_args = argparse.Namespace(home_wifi=True, open=True)

        @update.update_lock(data_dir)
        def finish_setup(wifi: HomeWifi, drain: Callable[[], None]) -> tuple[str, str | None]:
            served = _tailscale.phone_link(wifi.serve_identity)
            phone_link = cache(lambda: served or offer_tailscale(wifi))
            problem = _import_apps(
                picked, manifests, wifi, phone_link, pair_over_wifi, drain, served=served
            )
            if problem:
                start_args.open = False
                return problem, None
            message = _goal_message()
            phone_url = _phone_setup(
                manifests,
                wifi,
                phone_link,
                picked=picked,
                pair_over_wifi=pair_over_wifi,
                served=served,
            )
            footer = f"Keep this window open. TFS receives phone data only while it runs.\n{_next_step(first_tool, message)}"
            return footer, phone_url

        return start.run(start_args, finish_setup=finish_setup)
    except KeyboardInterrupt:
        print("\nSetup stopped.", file=sys.stderr)
        return 1
    except _NO_CONSOLE:
        print(
            "\nRun python -m tfs setup in PowerShell, Windows Terminal or Command Prompt.",
            file=sys.stderr,
        )
        return 1
    except (DatabaseTooNewError, BackupFailedError, update.UpdateLockError) as error:
        print(f"  {error}", file=sys.stderr)
        return 1


def _browser_setup() -> int:
    """Start TFS with phone access on and open the dashboard, whose welcome finishes setup."""
    url = f"http://{config.SCREEN_HOST}:{config.SCREEN_PORT}/"
    footer = (
        f"Finish setup in your browser: {url}\n"
        "Keep this window open. TFS receives phone data only while it runs.\n"
        f"To use TFS on your phone away from home, run {terminal_command('setup')} later."
    )
    try:
        start._check_firewall(setup=True)
        return start.run(
            argparse.Namespace(home_wifi=True, open=True),
            finish_setup=lambda wifi, drain: (footer, _tailscale.phone_link(wifi.serve_identity)),
        )
    except KeyboardInterrupt:
        print("\nSetup stopped.", file=sys.stderr)
        return 1


def _checklist(message: str, choices: list, **options) -> questionary.Question:
    return questionary.checkbox(
        message,
        choices=[*choices, _CHECKLIST_HINT],
        instruction="",
        style=_CHECKLIST_STYLE,
        **options,
    )


def _pick_apps(manifests: dict) -> list[str]:
    connected = {}
    if config.db_path().is_file():
        with contextlib.closing(sqlite.connect(config.db_path(), "read_only")) as conn:
            connected = dict(
                conn.execute("SELECT connector, last_received_at FROM sources WHERE enabled = 1")
            )
    kept = set(connected)

    def track_ticks(selected: list[str]) -> bool:
        # The checklist validates every toggle. Only untouched ticks can skip setup.
        kept.intersection_update(selected)
        return True

    choices = []
    for name, manifest in manifests.items():
        if name in connected:
            received = connected[name]
            detail = (
                f"connected, last data {_ago(received)}" if received else "connected, no data yet"
            )
        else:
            needs = [
                step.rstrip(".")
                for step in manifest.get("setup", {}).get("steps", [])
                if step.startswith("Needs ")
            ]
            needs.extend(ask["label"] for ask in manifest["asks"])
            if manifest["routes"]["files"]:
                needs.append("Export file from your phone")
            detail = ", ".join(needs)
        choices.append(
            questionary.Choice(
                f"{manifest['label']:<22} {detail}", value=name, checked=name in connected
            )
        )
    picked = _ask(
        _checklist(
            "Which apps hold your data?", choices, validate=track_ticks, erase_when_done=True
        )
    )
    for name in picked:
        questionary.print(f"  ✔ {manifests[name]['label']}", style=_GREEN)
    fresh = [name for name in picked if name not in kept]
    if not fresh:
        questionary.print("  No new apps", style=_DIM)
    return fresh


def _ago(received: str) -> str:
    minutes = max(
        0, int((datetime.now(UTC) - datetime.fromisoformat(received)).total_seconds() // 60)
    )
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 1440:
        return f"{minutes // 60} hr ago"
    return f"{minutes // 1440} d ago"


@contextlib.contextmanager
def _spinner(text: str) -> Iterator[Callable[[str], None]]:
    """Animate a spinner beside text until the block ends. Yields a function that changes the text."""
    stream, label, done = sys.stdout, [text], threading.Event()

    def spin() -> None:
        width = 0
        for frame in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            line = f"  {frame} {label[0]}"
            stream.write("\r" + line.ljust(width))
            stream.flush()
            width = max(width, len(line))
            if done.wait(0.08):
                break
        stream.write("\r" + " " * width + "\r")
        stream.flush()

    thread = threading.Thread(target=spin, daemon=True)
    if stream.isatty():
        thread.start()
    try:
        yield lambda new_text: label.__setitem__(0, new_text)
    finally:
        done.set()
        if thread.is_alive():
            thread.join()


def _ask(question: questionary.Question):
    answer = question.ask()
    if answer is None:
        raise KeyboardInterrupt
    return answer


def _connect_ai_tools() -> providers.Provider | mcp_tools.Tool | None:
    """Connect the tools the person picks. Return the first tool that ends up connected, or None."""
    home = Path.home()
    with _spinner("Looking for your AI tools"):
        programs, connected = providers.detect(home)
    if not any(programs.values()):
        names = ", ".join(tool.label for tool in (*providers.PROVIDERS, *mcp_tools.TOOLS))
        questionary.print(
            f"TFS works with {names}. Install one, then run python -m tfs setup again.", style=_RED
        )
        return None
    choices = [_tool_choice(t, programs[t], t in connected) for t in programs]
    if not any(choice.disabled is None for choice in choices):
        for tool in connected:
            questionary.print(f"  ✔ {tool.label:<13} TFS connected", style=_GREEN)
        return next(tool for tool in programs if tool in connected)
    picked = _ask(_checklist("Connect TFS to your AI tools", choices))
    for tool in picked:
        with _spinner(f"Connecting {tool.label}") as say:
            if isinstance(tool, providers.Provider):
                problem = providers.connect(programs[tool], tool, say)
            else:
                problem = mcp_tools.add(tool, programs[tool], home, providers.run_command)
        if problem:
            questionary.print(f"  ✘ Could not connect {tool.label}: {problem}", style=_RED)
        else:
            connected.add(tool)
            questionary.print(f"  ✔ {tool.label:<13} TFS connected", style=_GREEN)
    return next((tool for tool in programs if tool in connected), None)


def _goal_message() -> str:
    """Choose the first chat message from a saved goal or one typed during setup."""
    config.data_dir().mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).astimezone().date()
    with contextlib.closing(sqlite.connect(config.db_path())) as conn:
        migrate(conn)
        goal = conn.execute(
            "SELECT type, local_date FROM goals WHERE local_date >= ? ORDER BY local_date",
            (today.isoformat(),),
        ).fetchone()
    if goal:
        print(f"\nGoal: {goal['type']} on {goal['local_date']}")
        return providers.PLAN_MESSAGE
    print()
    name = _ask(
        questionary.text(
            "What are you training for? Press Enter to skip",
            instruction=(
                "\n  Local powerlifting meet in June, squat 140 kg"
                "\n  Lose 10 kg in 6 months"
                "\n  Sub 90 minute Hyrox Sydney 2027"
                "\n  Sub 3:30 Auckland Marathon, October 2027"
                "\n  Olympic triathlon in February, under 2:45"
                "\n  Physique show on 14 March 2027"
                "\n  Run 5 km without stopping by summer\n"
            ),
            style=Style([("instruction", _DIM)]),
        )
    ).strip()
    if not name:
        return providers.FIRST_MESSAGE
    return (
        f"Use TFS to set up my goal: {name}. Look up anything you need, "
        "then build my first training plan. Ask me one question at a time."
    )


def _next_step(tool: providers.Provider | mcp_tools.Tool | None, message: str) -> str:
    if tool is None:
        opening = "To connect your AI tool, run python -m tfs setup again."
        if message in (providers.FIRST_MESSAGE, providers.PLAN_MESSAGE):
            return opening
    elif tool.command:
        opening = f"Open a new terminal and run `{tool.command}`."
    else:
        opening = f"Open {tool.label}, or restart it if it is open. Then start a new chat."
    return f"{opening}\nPaste this: {message}"


def _enter_within_second() -> bool:
    if sys.platform == "win32":
        import msvcrt

        time.sleep(1)
        while msvcrt.kbhit():
            if msvcrt.getwch() == "\r":
                return True
        return False
    import select

    if select.select([sys.stdin], [], [], 1)[0]:
        sys.stdin.readline()
        return True
    return False


def _wait_for_data(manifests: dict) -> None:
    with contextlib.closing(sqlite.connect(config.db_path(), "read_only")) as conn:
        if not conn.execute("SELECT 1 FROM sources WHERE enabled = 1 LIMIT 1").fetchone():
            return
        print("Waiting for your first data... (Enter to skip)", flush=True)
        while True:
            records = conn.execute(
                "SELECT DISTINCT connector, COALESCE(metric, kind) AS reading FROM source_records"
                " WHERE deleted_at IS NULL AND connector = ("
                " SELECT connector FROM source_records JOIN sources USING (connector)"
                " WHERE enabled = 1 AND deleted_at IS NULL ORDER BY arrival_seq LIMIT 1)"
            ).fetchall()
            if records:
                names = {
                    "session": "workouts",
                    "event": "events",
                    "document": "documents",
                    "resting_hr": "resting heart rate",
                    "hrv_sdnn": "heart rate variability",
                    "hrv_rmssd": "heart rate variability",
                }
                readings = {
                    "sleep" if row["reading"].startswith("sleep_") else row["reading"]
                    for row in records
                }
                labels = sorted({names.get(name, name.replace("_", " ")) for name in readings})
                arrived = (
                    " and ".join([", ".join(labels[:-1]), labels[-1]])
                    if len(labels) > 1
                    else labels[0]
                )
                source = records[0]["connector"]
                label = manifests.get(source, {}).get("label", source)
                print(f"  ✔ {arrived.capitalize()} arrived from {label}.")
                return
            if _enter_within_second():
                return


def _wait_for_scan(reached: threading.Event, offer_tailscale: Callable[[], str | None]) -> bool:
    deadline = time.monotonic() + _SCAN_HINT_S
    hinted = False
    while not reached.is_set():
        if not hinted and time.monotonic() >= deadline:
            print("Your phone has not reached TFS. Check both are on the same Wi-Fi.", flush=True)
            print(
                f"On your phone, open http://{wifi_host()}:{config.HOME_WIFI_PORT}"
                f"{setup_page.WIFI_CHECK_PATH} to check the connection.",
                flush=True,
            )
            offer_tailscale()
            if not reached.is_set():
                print("Waiting for your phone... (Enter to skip)", flush=True)
            hinted = True
            continue
        if _enter_within_second():
            return False
    return True


def _phone_setup(
    manifests: dict,
    wifi: HomeWifi,
    offer_tailscale: Callable[[], str | None],
    *,
    picked: list[str],
    pair_over_wifi: bool,
    served: str | None = None,
) -> str | None:
    _wait_for_data(manifests)
    if pair_over_wifi and not served:
        print(
            "\nView TFS on your phone\n  Scan this code with your phone on this Wi-Fi."
            "\n  Only phones that scan it can open TFS."
        )
        link = make_pairing_link()
        reached = threading.Event()
        wifi.pairing_scan = (link.rsplit("/", 1)[1], reached)
        try:
            print_qr(link)
            print("Waiting for your phone... (Enter to skip)", flush=True)
            _wait_for_scan(reached, offer_tailscale)
        finally:
            wifi.pairing_scan = None
    phone_url = offer_tailscale()
    if not phone_url:
        if pair_over_wifi:
            print(_HOME_SCREEN)
        return None
    print("Scan to open TFS anywhere.")
    print_qr(phone_url)
    print(_HOME_SCREEN)
    if served:
        return phone_url
    with contextlib.closing(sqlite.connect(config.db_path(), "read_only")) as conn:
        for (name,) in conn.execute("SELECT connector FROM sources WHERE enabled = 1"):
            if not pair_over_wifi and name in picked:
                continue
            manifest = manifests.get(name, {})
            links = manifest.get("setup", {}).get("links")
            if links:
                label = manifest["label"]
                print(
                    f"You use {label}. Add its automations again so your data arrives at this one address everywhere. Then delete the older TFS automations in {label}."
                )
                _show_links(
                    name,
                    label,
                    links,
                    wifi,
                    offer_tailscale,
                    phone_url,
                    pair_over_wifi=pair_over_wifi,
                )
        return phone_url


def _tool_choice(
    tool: providers.Provider | mcp_tools.Tool, program: str | None, connected: bool
) -> questionary.Choice:
    if program is None:
        return questionary.Choice(tool.label, value=tool, disabled="not found")
    if connected:
        return questionary.Choice(tool.label, value=tool, disabled="TFS connected")
    tested = "tested" if isinstance(tool, providers.Provider) else "should work"
    return questionary.Choice(f"{tool.label:<22} found, {tested}", value=tool, checked=True)


def _import_apps(
    picked: list[str],
    manifests: dict,
    wifi: HomeWifi,
    offer_tailscale: Callable[[], str | None],
    pair_over_wifi: bool,
    drain: Callable[[], None],
    *,
    served: str | None = None,
) -> str | None:
    uploads: set[str] = set()
    incomplete = []
    for number, name in enumerate(picked, 1):
        print(f"\n── {manifests[name]['label']} ({number} of {len(picked)})")
        result = _set_up_app(name, manifests[name], wifi, offer_tailscale, pair_over_wifi, served)
        if result is None:
            incomplete.append(manifests[name]["label"])
        else:
            uploads.update(result)
    print("Finishing local imports before opening the dashboard...", flush=True)
    finished = _drain_or_open_early(drain, wifi.db)
    if incomplete:
        return f"Setup could not finish importing from {', '.join(incomplete)}. Check the message above."
    if not finished:
        print("Your newest data is in. Older history keeps importing while TFS runs.")
        return None
    if uploads and not _history_ready(wifi.db, uploads):
        return (
            "Some uploaded data could not be imported. Keep TFS running. "
            f"To check the import, run this in another terminal:\n{terminal_command('status')}"
        )
    return None


def _set_up_app(
    name: str,
    manifest: dict,
    wifi: HomeWifi,
    offer_tailscale: Callable[[], str | None],
    pair_over_wifi: bool,
    served: str | None = None,
) -> set[str] | None:
    uploads: set[str] = set()
    setup = manifest.get("setup", {})
    for step in setup.get("steps", []):
        print(f"  {step}")
    try:
        if manifest["routes"]["files"] and not _import_file(name):
            return None
        if manifest["routes"]["push"]:
            connect_source(name, {})
            uploads = _show_links(
                name,
                manifest["label"],
                setup.get("links", []),
                wifi,
                offer_tailscale,
                served,
                pair_over_wifi=pair_over_wifi,
                steps=setup.get("steps", []),
                introduction=manifest.get("about", ""),
            )
        if manifest["asks"] or "sign_in" in manifest:
            _connect_with_asks(name, manifest, setup.get("opens"), wifi.sign_in)
    except _CONNECT_ERRORS as error:
        print(f"  {error}", file=sys.stderr)
        return None
    return uploads


def _drain_or_open_early(drain: Callable[[], None], db: Path) -> bool:
    """Wait for the queued imports and return whether they finished.

    A long history imports newest month first, so once the wait passes _EARLY_OPEN_S and the
    dashboard has days, it opens on them while older months keep arriving.
    """
    draining = threading.Thread(target=drain, daemon=True)
    draining.start()
    draining.join(_EARLY_OPEN_S)
    while draining.is_alive():
        with contextlib.closing(sqlite.connect(db, "read_only")) as conn:
            if conn.execute("SELECT 1 FROM day_facts LIMIT 1").fetchone():
                return False
        draining.join(1)
    return True


def _history_ready(db: Path, uploads: set[str]) -> bool:
    with contextlib.closing(sqlite.connect(db, "read_only")) as conn:
        for sha in uploads:
            row = conn.execute("SELECT status FROM files WHERE sha256 = ?", (sha,)).fetchone()
            if row is None or row[0] not in ("ok", "partial"):
                return False
        return conn.execute("SELECT 1 FROM rebuild_dates LIMIT 1").fetchone() is None


def _import_file(name: str) -> bool:
    typed = _ask(
        questionary.text("Drag the file onto this window, or type where it is (Enter to skip)")
    )
    # Dragging a file onto a Windows terminal wraps its path in quotes.
    path = typed.strip().strip("\"'")
    if not path:
        return True
    output = io.StringIO()
    try:
        with (
            _spinner(f"Importing {Path(path).name}"),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            return import_.run(argparse.Namespace(path=Path(path), connector=name)) == 0
    finally:
        print(output.getvalue(), end="")


def _show_links(
    name: str,
    label: str,
    links: list[dict],
    wifi: HomeWifi,
    offer_tailscale: Callable[[], str | None],
    phone_url: str | None = None,
    *,
    pair_over_wifi: bool = True,
    steps: list[str] | None = None,
    introduction: str = "",
) -> set[str]:
    uploads: set[str] = set()
    if not pair_over_wifi and not phone_url:
        phone_url = offer_tailscale()
        if not phone_url:
            return uploads
    wifi_url = f"http://{wifi_host()}:{config.HOME_WIFI_PORT}/" if pair_over_wifi else None
    with contextlib.ExitStack() as step:
        buttons, pending = step.enter_context(
            _upload_buttons(wifi, name, links, f"{phone_url or wifi_url}push/{name}", uploads)
        )
        if wifi_url:
            page = setup_page.render_page(
                f"Connect {label}",
                buttons,
                tailscale=bool(phone_url),
                steps=steps,
                introduction=introduction,
            )
            code = secrets.token_urlsafe(6)
            reached = step.enter_context(setup_page.show(wifi, code, page, _phone_reached))
            print("Scan this code with your phone camera.")
            print_qr(f"{wifi_url}setup/{code}")
            questionary.print("  Waiting for your phone... (Enter to skip)", style=_DIM)
            if not _wait_for_scan(reached, offer_tailscale):
                return uploads
        else:
            for title, url in buttons:
                print(title)
                print_qr(url)

        if pending and steps:
            _wait_for_history(pending)
        elif pending:
            _wait_for_uploads(pending)
        elif pair_over_wifi:
            input()
    return uploads


@contextlib.contextmanager
def _upload_buttons(wifi: HomeWifi, name: str, links: list[dict], push_url: str, uploads: set[str]):
    token = password_store.get("push_token")
    if not token:
        token = secrets.token_urlsafe(32)
        password_store.set("push_token", token)
    buttons = []
    pending = {}
    with contextlib.ExitStack() as step:
        for link in links:
            title = link["label"]
            template = link["url"]
            receipt = ""
            action = "Add"
            if "{receipt}" in template:
                # Only this automation's authenticated push can confirm this setup step.
                receipt = secrets.token_hex(8)
                key = (name, receipt)
                pending[title] = threading.Event()
                wifi.upload_receipts[key] = (pending[title], uploads)
                step.callback(wifi.upload_receipts.pop, key)
                action = "Enable"
            url = fill_link(template, push_url, token, receipt=receipt)
            buttons.append((f"{action} {title}", url))
        yield buttons, pending


def _wait_for_history(pending: dict[str, threading.Event]) -> None:
    for index, (label, received) in enumerate(pending.items(), 1):
        print(
            f"Step {index} of {len(pending)}: open {label} on your phone and export its history.",
            flush=True,
        )
        print(f"Waiting for {label}. Press Enter only to skip this data type.", flush=True)
        while not received.is_set():
            if _enter_within_second() and not received.is_set():
                break
        if received.is_set():
            print(f"We received your {label} upload.", flush=True)
            # An automatic push or the first batch can arrive before the manual export finishes.
            input(f"When the full {label} export shows success on your phone, press Enter. ")


def _wait_for_uploads(pending: dict[str, threading.Event]) -> None:
    print(
        "Waiting for uploads... Press Enter to continue setup. TFS can still receive uploads.",
        flush=True,
    )
    skip = False
    while pending:
        for label, receipt in list(pending.items()):
            if receipt.is_set():
                print(f"  ✔ We received your {label} upload.", flush=True)
                del pending[label]
        if not pending or skip:
            return
        skip = _enter_within_second()


def _phone_reached() -> None:
    questionary.print("  ✔ Your phone reached this computer.", style=_GREEN)
    questionary.print("  Choose the uploads to enable on your phone.", style=_DIM)


def _connect_with_asks(
    name: str, manifest: dict, opens: str | None, sign_in: BrowserSignIn
) -> None:
    if opens:
        webbrowser.open(opens)
    answers = {}
    for ask in manifest["asks"]:
        prompt = questionary.password if ask["secret"] else questionary.text
        answers[ask["key"]] = _ask(prompt(f"{ask['label']}:"))
    with _spinner(f"Connecting {manifest['label']}"):
        connect_source(name, answers, sign_in=sign_in)
        arrived, summary = (
            _first_sync(name, manifest["label"], browser="sign_in" in manifest)
            if manifest["routes"]["fetch"]
            else (None, None)
        )
    if arrived:
        print(f"  ✔ {arrived}")
        if "sign_in" in manifest:
            print(f"  {summary}")
        return
    print(f"  Connected {manifest['label']}.")
    if summary:
        print(f"  {summary}")


def _first_sync(name: str, label: str, *, browser: bool = False) -> tuple[str | None, str]:
    """Fetch once so a rejected key shows now. A rejected sign-in asks the user to reconnect.

    Return what arrived, or None when the app holds no workouts yet, and the sync's own message.
    """
    with contextlib.closing(sqlite.connect(config.db_path())) as conn:
        result = sync(conn, config.data_dir(), name, now=to_utc_text(datetime.now(UTC)))
        if result.needs_you:
            if not browser:
                with sqlite.transaction(conn):
                    conn.execute("UPDATE sources SET enabled = 0 WHERE connector = ?", (name,))
            raise runner.ConnectorUserError(result.needs_you)
        count, latest = conn.execute(
            "SELECT COUNT(*), MAX(local_date) FROM source_records"
            " WHERE connector = ? AND kind = 'session' AND deleted_at IS NULL",
            (name,),
        ).fetchone()
    if not count:
        return None, result.summary
    day = date.fromisoformat(latest)
    noun = "workout" if count == 1 else "workouts"
    return f"{label}: {count} {noun}, most recent {day:%A} {day.day} {day:%b}", result.summary
