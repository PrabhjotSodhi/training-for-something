"""The background process: it claims its port first, then prepares the data, then serves."""

import contextlib
import http.client
import logging
import queue
import secrets
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, tzinfo
from functools import partial
from pathlib import Path
from time import sleep
from typing import Unpack

from fastapi import APIRouter

from tfs import password_store, scores
from tfs.cli import terminal_command
from tfs.config import HOME_WIFI_PORT, SCREEN_HOST, SCREEN_PORT
from tfs.connectors.core.contract import load_manifests, to_utc_text
from tfs.importer.raw_store import scan_raw
from tfs.importer.session import process_pending, sync
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect, transaction
from tfs.scheduling import jobs, scheduler, triggers
from tfs.web import body, food, labs, messages, training
from tfs.web.connect import (
    computer_router,
    connect_router,
    connect_tool,
    import_router,
    pair_dashboard,
    pair_phone,
    tailscale_router,
)
from tfs.web.devices import Devices, rename_router
from tfs.web.file_import import FileImports
from tfs.web.morning import morning_router
from tfs.web.overview import Overview, read_greeting, read_overview
from tfs.web.profile import profile_router
from tfs.web.proposals import proposals_router
from tfs.web.push import make_push_handler
from tfs.web.sends import sends_router
from tfs.web.server import (
    DashboardReaders,
    HomeWifi,
    PushHandler,
    WebServer,
    make_server,
    setup_router,
)
from tfs.web.settings import ToolChecks, settings_reader
from tfs.web.uploads import uploads_router
from tfs.web.weather import Weather
from tfs.web.welcome import welcome_router

HOME_WIFI_HOST = "0.0.0.0"
PING_TIMEOUT_S = 1
SCHEDULER_INTERVAL_S = 60
FETCH_INTERVAL = timedelta(hours=1)
SLEEP_GAP = timedelta(minutes=30)

logger = logging.getLogger(__name__)


def dashboard_routers(
    db_path: Path, now: Callable[[], datetime], start: Callable[[Callable[[], None]], None]
) -> list[APIRouter]:
    """The dashboard's API routes. `npm run types` builds the screen's types from these."""
    return [
        proposals_router(db_path, now),
        morning_router(db_path, now),
        messages.messages_router(db_path, now),
        sends_router(db_path, now),
        profile_router(db_path),
        welcome_router(db_path, now),
        uploads_router(db_path, {"food": food.ESTIMATE, "lab": labs.EXTRACTION}, start, now),
        rename_router(db_path),
        food.food_router(db_path, now),
        labs.labs_router(db_path, now),
        body.body_router(db_path, now),
        training.training_router(db_path, now),
    ]


class EngineAlreadyRunningError(Exception):
    """Another TFS engine already holds the screen port."""


class PortInUseError(Exception):
    """Another app holds a port TFS needs."""


class Engine:
    """Serve the dashboard and process imports on the computer and optional Wi-Fi listener."""

    def __init__(
        self,
        data_dir: Path,
        *,
        home_wifi: bool = False,
        screen_port: int = SCREEN_PORT,
        home_wifi_port: int = HOME_WIFI_PORT,
        now_fn: Callable[[], datetime] | None = None,
        tz: tzinfo | None = None,
        new_version: Callable[[], str | None] = lambda: None,
        update_notice: Callable[[], str | None] = lambda: None,
        on_backup: Callable[[Path], None] | None = None,
        on_listening: Callable[[], None] | None = None,
    ) -> None:
        self._data_dir = data_dir
        self._new_version = new_version
        self._update_notice = update_notice
        self._on_backup = on_backup
        self._on_listening = on_listening
        # Phone pages and their sign-in exist with home Wi-Fi off too: Tailscale Serve reaches the screen port.
        self.home_wifi = HomeWifi(data_dir / "tfs.db")
        self.serve_identity = self.home_wifi.serve_identity
        self._screen_port = screen_port
        self._home_wifi_port = home_wifi_port if home_wifi else None
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._tz = tz
        self.backup_path: Path | None = None
        self._running: list[WebServer] = []
        # Each job is the retry_failed flag for one process_pending run. None ends the worker.
        self._jobs: queue.Queue[bool | None] = queue.Queue()
        self._files = FileImports(data_dir, on_saved=lambda: self._jobs.put(True))
        self._stopping = threading.Event()
        self._worker: threading.Thread | None = None
        self._delivery_worker: threading.Thread | None = None
        self._scheduler: threading.Thread | None = None
        self._coach_worker: threading.Thread | None = None
        # Each job reads one upload with the AI tool. None ends the worker.
        self._extractions: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._extractor: threading.Thread | None = None

    def start(self) -> None:
        """Claim the ports, prepare the data and start serving. On any failure, release the ports."""
        self._stopping.clear()
        db_path = self._data_dir / "tfs.db"
        handler = make_push_handler(
            data_dir=self._data_dir,
            conn_factory=lambda: connect(db_path, "save"),
            now_fn=self._now_fn,
            on_saved=lambda sha256: self._jobs.put(False),
            upload_receipts=self.home_wifi.upload_receipts,
        )

        def local_now() -> datetime:
            return self._now_fn().astimezone(self._tz)

        weather = Weather()

        def overview() -> Overview:
            now = local_now()
            result = read_overview(db_path, now)
            result.greeting = read_greeting(db_path, now, weather)
            result.new_version = self._new_version()
            result.update_notice = self._update_notice()
            if result.new_version:
                result.update_command = terminal_command("update")
            return result

        tools = ToolChecks()
        dashboard = DashboardReaders(
            overview=overview,
            settings=settings_reader(db_path, tools, self._files),
            routers=[
                *dashboard_routers(db_path, local_now, self._queue_extraction),
                import_router(self._files),
            ],
        )
        servers: list[WebServer] = []
        try:
            screen = dashboard.copy()
            screen["serve_identity"] = self.serve_identity
            screen["sign_in"] = self.home_wifi.sign_in
            devices = Devices(db_path)
            screen["removed_device"] = devices.removed
            screen["routers"] = [
                *dashboard["routers"],
                connect_router(
                    screen["sign_in"],
                    connect_tool=partial(tools.connect, connect_tool),
                    pair=partial(pair_phone, wifi=self.home_wifi, port=self._home_wifi_port),
                    pair_dashboard=partial(pair_dashboard, self._home_wifi_port),
                ),
                tailscale_router(self.serve_identity, self._home_wifi_port),
                computer_router(devices),
                setup_router(self.home_wifi),
            ]
            servers.append(_bind(SCREEN_HOST, self._screen_port, handler, **screen))
            if self._home_wifi_port is not None:
                servers.append(
                    _bind(
                        HOME_WIFI_HOST,
                        self._home_wifi_port,
                        handler,
                        home_wifi=self.home_wifi,
                        **dashboard,
                    )
                )
            self._prepare_data(db_path)
            self._start_servers(servers)
            worker = threading.Thread(target=self._work)
            worker.start()
        except BaseException:
            for server in servers:
                server.stop()
            raise
        self._running = servers
        self._worker = worker
        self._jobs.put(True)
        self._delivery_worker = threading.Thread(target=self._deliver)
        self._delivery_worker.start()
        self._scheduler = threading.Thread(target=self._schedule)
        self._scheduler.start()
        if self._on_listening:
            self._on_listening()

    def stop(self) -> None:
        """Finish active workers before releasing the exclusive engine port."""
        self._stopping.set()
        running, self._running = self._running, []
        worker, self._worker = self._worker, None
        if worker is not None:
            self._jobs.put(None)
            worker.join()
        delivery, self._delivery_worker = self._delivery_worker, None
        if delivery is not None:
            delivery.join()
        scheduler_thread, self._scheduler = self._scheduler, None
        if scheduler_thread is not None:
            scheduler_thread.join()
        # A coach run or upload read can take ten minutes, so stopping does not wait for it.
        # The next start marks its row failed.
        self._coach_worker = None
        # Reads still queued are dropped. The next start marks their uploads failed.
        with contextlib.suppress(queue.Empty):
            while True:
                self._extractions.get_nowait()
        self._extractions.put(None)
        self._extractions, self._extractor = queue.Queue(), None
        for server in running:
            server.stop()

    def _start_servers(self, servers: list[WebServer]) -> None:
        for server in servers:
            server.start()
        if self._on_listening:
            while not all(server.started for server in servers):
                sleep(0.05)

    def drain(self) -> None:
        """Block until the startup import and queued file reads have finished."""
        self._jobs.join()

    def _work(self) -> None:
        while (retry_failed := self._jobs.get()) is not None:
            if not self._stopping.is_set():
                self._process(retry_failed)
            self._jobs.task_done()
        self._jobs.task_done()

    def _queue_extraction(self, job: Callable[[], None]) -> None:
        """Queue one upload read. The worker starts with the first job, and reads one at a time."""
        self._extractions.put(job)
        if self._extractor is None:
            self._extractor = threading.Thread(
                target=self._extract, args=(self._extractions,), daemon=True
            )
            self._extractor.start()

    def _extract(self, jobs: queue.Queue[Callable[[], None] | None]) -> None:
        while (job := jobs.get()) is not None:
            try:
                job()
            except Exception:
                logger.exception("Reading an upload failed. The worker carries on with the next.")

    def _process(self, retry_failed: bool) -> None:
        with contextlib.suppress(Exception):
            with contextlib.closing(connect(self._data_dir / "tfs.db", "import")) as conn:
                self._files.finished(
                    process_pending(conn, self._data_dir, tz=self._tz, retry_failed=retry_failed)
                )
            return
        self._files.finished([])
        logger.error("Reading new files failed. TFS tries again after the next push.")

    def _deliver(self) -> None:
        while not self._stopping.is_set():
            try:
                worked = jobs.run_one(self._data_dir / "tfs.db", to_utc_text(self._now_fn()))
            except (OSError, ValueError, sqlite3.Error) as error:
                logger.error(
                    "Delivery processing failed (%s). Interrupted sends need reconciliation.",
                    type(error).__name__,
                )
                worked = False
            if not worked:
                self._stopping.wait(1)

    def _schedule(self) -> None:
        awake_since = last = self._now_fn()
        while not self._stopping.is_set():
            # A gap this long means the computer slept.
            if self._now_fn() - last > SLEEP_GAP:
                awake_since = self._now_fn()
            last = self._now_fn()
            # The morning check needs the newest workouts.
            self._fetch_due()
            try:
                db_path = self._data_dir / "tfs.db"
                now = self._now_fn()
                with contextlib.closing(connect(db_path, "save")) as conn:
                    scheduler.run_due(conn, to_utc_text(now))
                if self._coach_worker is None or not self._coach_worker.is_alive():
                    review = triggers.claim(db_path, now, tz=self._tz)
                    if review is not None:
                        self._coach_worker = threading.Thread(target=review, daemon=True)
                        self._coach_worker.start()
                messages.send_due(db_path, now.astimezone(self._tz), awake_for=now - awake_since)
            except (OSError, ValueError, sqlite3.Error) as error:
                logger.error(
                    "Scheduler run failed (%s). TFS tries again in a minute.", type(error).__name__
                )
            self._stopping.wait(SCHEDULER_INTERVAL_S)

    def _fetch_due(self) -> None:
        """Sync each enabled fetching source whose last attempt is over an hour old."""
        now = self._now_fn()
        cutoff = to_utc_text(now - FETCH_INTERVAL)
        fetching = [
            name for name, manifest in load_manifests().items() if manifest["routes"]["fetch"]
        ]
        try:
            with contextlib.closing(connect(self._data_dir / "tfs.db", "import")) as conn:
                due = [
                    row["connector"]
                    for row in conn.execute(
                        "SELECT connector FROM sources WHERE enabled = 1"
                        " AND (last_attempt_at IS NULL OR last_attempt_at <= ?)",
                        (cutoff,),
                    )
                    if row["connector"] in fetching
                ]
                for name in due:
                    if not self._stopping.is_set():
                        sync(conn, self._data_dir, name, now=to_utc_text(now), tz=self._tz)
        except (OSError, ValueError, sqlite3.Error) as error:
            logger.error("Fetching failed (%s). TFS tries again in a minute.", type(error).__name__)

    def _remember_backup(self, path: Path) -> None:
        self.backup_path = path
        if self._on_backup:
            self._on_backup(path)

    def _prepare_data(self, db_path: Path) -> None:
        (self._data_dir / "raw").mkdir(parents=True, exist_ok=True)
        with contextlib.closing(connect(db_path)) as conn:
            migrate(conn, on_backup=self._remember_backup)
            with transaction(conn):
                conn.execute(
                    "UPDATE coach_runs SET status='failed', finished_at=?,"
                    " error_message='TFS restarted before the run finished.' WHERE status='running'",
                    (to_utc_text(self._now_fn()),),
                )
                scores.rebuild_if_outdated(conn)
            scan_raw(conn, self._data_dir)
            jobs.recover(conn)
        if not password_store.get("push_token"):
            password_store.set("push_token", secrets.token_urlsafe(32))


def _bind(
    host: str,
    port: int,
    handler: PushHandler,
    *,
    home_wifi: HomeWifi | None = None,
    **dashboard: Unpack[DashboardReaders],
) -> WebServer:
    """Bind a server. A taken port raises PortInUseError, or EngineAlreadyRunningError if TFS holds it."""
    try:
        return make_server(host, port, push_handler=handler, home_wifi=home_wifi, **dashboard)
    except OSError as error:
        if home_wifi is None and tfs_answers_ping(port):
            raise EngineAlreadyRunningError("TFS is already running.") from error
        raise PortInUseError(
            f"Port {port} is used by another app. Close it and try again."
        ) from error


def tfs_answers_ping(port: int) -> bool:
    """Say whether a TFS engine answers on this computer's port."""
    connection = http.client.HTTPConnection(SCREEN_HOST, port, timeout=PING_TIMEOUT_S)
    try:
        connection.request("GET", "/ping")
        response = connection.getresponse()
        return response.status == 200 and response.read(4) == b"tfs"
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()
