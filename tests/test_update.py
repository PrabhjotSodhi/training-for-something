import contextlib
import hashlib
import io
import itertools
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from tfs.cli import main, update

WHEEL = b"invented wheel bytes"
DIGEST = "sha256:" + hashlib.sha256(WHEEL).hexdigest()


def release(
    version: str, *, prerelease: bool, digest: str = DIGEST, wheel_version: str = ""
) -> dict:
    name = f"training_for_something_engine-{wheel_version or version}-py3-none-any.whl"
    return {
        "tag_name": f"v{version}",
        "draft": False,
        "prerelease": prerelease,
        "assets": [
            {"name": name, "browser_download_url": f"https://wheels/{name}", "digest": digest}
        ],
    }


class UpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, {"TFS_HOME": folder}))
        self.events: list = []

    def update(self, current: str, releases: list[dict], **fakes) -> tuple[int, str]:
        """Run tfs update against a fake GitHub that serves the releases and WHEEL."""

        def fetch(url: str) -> bytes:
            self.events.append(("fetch", url))
            return json.dumps(releases).encode() if url == update.RELEASES_URL else WHEEL

        def install(uv: str, wheel, restart: bool, notice: str) -> int:
            self.events.append(("install", wheel.read_bytes(), restart, notice))
            shutil.rmtree(wheel.parent)
            return 0

        options = {"uv": "uv", "helpers": list, "stop": lambda: False, "install": install, **fakes}
        out = io.StringIO()
        with (
            mock.patch.object(update, "POLL_SECONDS", 0),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = update.update(current, fetch=fetch, **options)
        return code, out.getvalue()

    def installed(self) -> bool:
        return "install" in [event[0] for event in self.events]

    def test_a_newer_release_installs_the_verified_wheel_and_starts_tfs_again(self) -> None:
        # GIVEN a pre-release install, a newer pre-release, and TFS running
        releases = [release("9.1.0a2", prerelease=True)]
        # WHEN
        code, _ = self.update("9.1.0a1", releases, stop=lambda: True)
        # THEN
        self.assertEqual(code, 0)
        self.assertEqual(self.events[-1], ("install", WHEEL, True, ""))

    def test_the_highest_release_with_a_matching_wheel_wins_in_any_list_order(self) -> None:
        # GIVEN an rc listed first, the final after it, and a newer tag whose wheel is misnamed
        releases = [
            release("9.1.0rc2", prerelease=True),
            release("9.1.0", prerelease=False),
            release("9.2.0", prerelease=False, wheel_version="9.1.9"),
        ]
        # WHEN
        code, _ = self.update("9.1.0rc1", releases)
        # THEN the final 9.1.0 sorts above its rc and is the one downloaded
        self.assertEqual(code, 0)
        self.assertIn(("fetch", releases[1]["assets"][0]["browser_download_url"]), self.events)
        self.assertTrue(self.installed())

    def test_a_wheel_whose_digest_does_not_match_installs_nothing(self) -> None:
        # GIVEN
        releases = [release("9.1.0", prerelease=False, digest="sha256:" + "0" * 64)]
        # WHEN
        code, _ = self.update("9.0.0", releases)
        # THEN
        self.assertEqual(code, 1)
        self.assertFalse(self.installed())

    def test_no_newer_release_downloads_and_installs_nothing(self) -> None:
        # GIVEN a stable install, the same stable release, and a newer pre-release it ignores
        releases = [release("9.2.0a1", prerelease=True), release("9.1.0", prerelease=False)]
        # WHEN
        code, out = self.update("9.1.0", releases)
        # THEN
        self.assertEqual(code, 0)
        self.assertEqual(self.events, [("fetch", update.RELEASES_URL)])
        self.assertIn("9.1.0", out)

    def test_update_stops_each_helper_before_installing(self) -> None:
        # GIVEN two helper launchers from this install
        running = {23: "First tool", 24: "Second tool"}
        helpers = mock.Mock(side_effect=[list(running.items()), []])

        def stop_helper(command, **kwargs):
            running.pop(int(command[command.index("/PID") + 1]))
            return subprocess.CompletedProcess(command, 0)

        # WHEN
        with (
            mock.patch.object(update.subprocess, "run", side_effect=stop_helper),
            mock.patch.object(
                update, "_ended", side_effect=lambda pid, timeout: pid not in running
            ),
        ):
            code, _ = self.update("9.0.0", [release("9.1.0", prerelease=False)], helpers=helpers)
        # THEN
        self.assertEqual(code, 0)
        self.assertFalse(running)
        notice = "TFS updated to 9.1.0. Restart your AI tools to use the new version."
        self.assertEqual(self.events[-1], ("install", WHEEL, False, notice))

    def test_a_helper_that_stays_running_names_the_tool_and_leaves_tfs_running(self) -> None:
        # GIVEN
        helpers = mock.Mock(side_effect=[[(23, "Example tool")], []])
        stop = mock.Mock()
        # WHEN
        with (
            mock.patch.object(
                update.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ),
            mock.patch.object(update, "_ended", return_value=False),
        ):
            code, out = self.update(
                "9.0.0", [release("9.1.0", prerelease=False)], helpers=helpers, stop=stop
            )
        # THEN
        self.assertEqual(code, 1)
        self.assertIn("Example tool", out)
        self.assertFalse(self.installed())
        stop.assert_not_called()

    def test_ctrl_c_while_a_helper_runs_installs_nothing(self) -> None:
        # GIVEN
        def helpers() -> list[tuple[int, str]]:
            raise KeyboardInterrupt

        # WHEN
        code, _ = self.update("9.0.0", [release("9.1.0", prerelease=False)], helpers=helpers)
        # THEN
        self.assertEqual(code, 1)
        self.assertFalse(self.installed())

    def test_a_failed_process_check_installs_nothing(self) -> None:
        # GIVEN
        def helpers() -> list[tuple[int, str]]:
            raise subprocess.TimeoutExpired("powershell", 30)

        # WHEN
        code, _ = self.update("9.0.0", [release("9.1.0", prerelease=False)], helpers=helpers)
        # THEN
        self.assertEqual(code, 1)
        self.assertFalse(self.installed())

    def test_tfs_that_does_not_stop_installs_nothing(self) -> None:
        # GIVEN
        def stop() -> bool:
            raise TimeoutError

        # WHEN
        code, _ = self.update("9.0.0", [release("9.1.0", prerelease=False)], stop=stop)
        # THEN
        self.assertEqual(code, 1)
        self.assertFalse(self.installed())

    def test_no_uv_leaves_tfs_running(self) -> None:
        # GIVEN
        stopped = []
        # WHEN
        code, _ = self.update(
            "9.0.0", [release("9.1.0", prerelease=False)], uv=None, stop=lambda: stopped.append(1)
        )
        # THEN
        self.assertEqual(code, 1)
        self.assertEqual(stopped, [])
        self.assertFalse(self.installed())

    def test_a_download_it_cannot_save_leaves_tfs_running(self) -> None:
        # GIVEN a full disk
        stopped = []
        # WHEN
        with mock.patch.object(update.tempfile, "mkdtemp", side_effect=OSError("disk full")):
            code, _ = self.update(
                "9.0.0", [release("9.1.0", prerelease=False)], stop=lambda: stopped.append(1)
            )
        # THEN
        self.assertEqual(code, 1)
        self.assertEqual(stopped, [])


class StopTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        environment = mock.patch.dict(os.environ, {"TFS_HOME": folder.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.running = Path(folder.name) / update.RUNNING_FILE

    def start_tfs(self, seconds: float) -> subprocess.Popen:
        """Stand in for tfs start with a process that ends after some seconds."""
        process = subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        # Reap it once it ends, so POSIX does not keep it alive as a zombie.
        threading.Thread(target=process.wait, daemon=True).start()
        self.running.write_text(str(process.pid))
        return process

    def stop(self) -> bool:
        # The screen port answers once, then is closed while the process still runs.
        pings = itertools.chain([True], itertools.repeat(False))
        with (
            mock.patch.object(update, "tfs_answers_ping", side_effect=pings),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return update._stop()

    def test_stop_waits_for_the_tfs_process_to_end(self) -> None:
        # GIVEN
        process = self.start_tfs(0.5)
        # WHEN
        self.stop()
        # THEN
        self.assertFalse(self.running.exists())
        self.assertIsNotNone(process.poll())

    def test_stop_gives_up_when_tfs_does_not_end_in_time(self) -> None:
        # GIVEN
        self.start_tfs(30)
        # WHEN / THEN
        with (
            mock.patch.object(update, "STOP_TIMEOUT_SECONDS", 0.2),
            self.assertRaises(TimeoutError),
        ):
            self.stop()


class HelpersTest(unittest.TestCase):
    def test_a_helper_with_a_quoted_mcp_argument_is_named_after_its_ai_tool(self) -> None:
        # GIVEN an AI tool that runs tfs.exe, which runs this install's python with "mcp"
        python = "C:\\tools\\tfs\\Scripts\\python.exe"
        listing = [
            {"ProcessId": 1, "ParentProcessId": 0, "Name": "claude.exe", "CommandLine": "claude"},
            {"ProcessId": 2, "ParentProcessId": 1, "Name": "tfs.exe", "CommandLine": '"tfs" "mcp"'},
            {
                "ProcessId": 3,
                "ParentProcessId": 2,
                "Name": "python.exe",
                "CommandLine": f'"{python}" "C:\\bin\\tfs.exe" "mcp"',
            },
        ]
        listing.append(
            {
                **listing[-1],
                "ProcessId": 4,
                "ParentProcessId": 5,
                "CommandLine": f'other.exe "{python}" mcp',
            }
        )
        listing.append({**listing[1], "ProcessId": 5})
        listing.append(
            {
                "ProcessId": 6,
                "ParentProcessId": 1,
                "Name": "python.exe",
                "CommandLine": f'"{python}" -m tfs mcp --read-only',
            }
        )
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps(listing))
        # WHEN
        with (
            mock.patch.object(update.subprocess, "run", return_value=done),
            mock.patch.object(update.sys, "executable", python),
        ):
            names = update._helpers()
        # THEN
        self.assertEqual(names, [(2, "Claude Code"), (6, "Claude Code")])


class UpdateCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name)
        self.requests: list[str] = []

    def github(self, url: str) -> bytes:
        self.requests.append(url)
        return json.dumps([release("9.1.0", prerelease=False)]).encode()

    def check(self, fetch=None, turned_off: str = "") -> str | None:
        """Run the check that tfs start makes, as TFS 9.0.0."""
        with (
            mock.patch.dict(os.environ, {"TFS_NO_UPDATE_CHECK": turned_off}),
            mock.patch.object(update, "__version__", "9.0.0"),
        ):
            return update.check(self.data_dir, fetch=fetch or self.github)

    def test_a_newer_release_shows_the_notice_once_for_that_version(self) -> None:
        # GIVEN a newer release
        # WHEN tfs start checks at start and a day later
        notices = [self.check(), self.check()]
        # THEN the terminal tells once, and the dashboard can show the version
        self.assertEqual(notices[0], "TFS 9.1.0 is ready. Run python -m tfs update.")
        self.assertIsNone(notices[1])
        with mock.patch.object(update, "__version__", "9.0.0"):
            self.assertEqual(update.available(self.data_dir), "9.1.0")

    def test_no_network_is_silent(self) -> None:
        # GIVEN
        def offline(url: str) -> bytes:
            raise OSError("no network")

        # WHEN
        notice = self.check(fetch=offline)
        # THEN
        self.assertIsNone(notice)

    def test_a_saved_answer_that_is_not_an_object_counts_as_none(self) -> None:
        # GIVEN
        (self.data_dir / update.CHECK_FILE).write_text("[]", encoding="utf-8")
        # WHEN
        notice = self.check()
        # THEN
        self.assertEqual(notice, "TFS 9.1.0 is ready. Run python -m tfs update.")

    def test_a_folder_it_cannot_write_still_gives_the_notice(self) -> None:
        # GIVEN a data folder that is gone
        self.data_dir = self.data_dir / "gone"
        # WHEN
        with self.assertLogs(update.logger):
            notice = self.check()
        # THEN
        self.assertEqual(notice, "TFS 9.1.0 is ready. Run python -m tfs update.")

    def test_turned_off_makes_no_request(self) -> None:
        # WHEN
        notice = self.check(turned_off="1")
        # THEN
        self.assertIsNone(notice)
        self.assertEqual(self.requests, [])


class AutomaticUpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.releases = [release(v, prerelease=False) for v in ("8.1", "8.2")]
        for patch in (
            mock.patch.dict(os.environ, {"TFS_HOME": folder.name, "TFS_NO_UPDATE_CHECK": ""}),
            mock.patch.object(update, "__version__", "8.1"),
            mock.patch.object(update, "_helpers", return_value=[]),
            mock.patch.object(update.shutil, "which", return_value="uv"),
        ):
            self.enterContext(patch)

    def prepare(self):
        return update.prepare_auto(self.folder, fetch=self.fetch)

    def fetch(self, url):
        return json.dumps(self.releases).encode() if url == update.RELEASES_URL else WHEEL

    def test_the_stable_wheel_starts_only_after_both_downloads_verify(self) -> None:
        # GIVEN a newer stable release plus a preview
        self.releases.append(release("8.3rc1", prerelease=True))
        started = []

        def start(command, *, env):
            started.append(command)
            update.report_healthy(self.folder, env["TFS_UPDATE_VERSION"])
            return mock.Mock()

        # WHEN the new engine reports that its listeners started
        prepare = update.prepare_auto
        with (
            mock.patch.object(
                update,
                "prepare_auto",
                side_effect=lambda folder: prepare(folder, fetch=self.fetch),
            ),
            mock.patch.object(update, "tfs_answers_ping", return_value=False),
            mock.patch.object(update, "hand_off_auto", side_effect=update.supervise),
            mock.patch("tfs.cli.start.Engine", side_effect=AssertionError("old engine started")),
            mock.patch.object(
                update.subprocess, "run", return_value=mock.Mock(returncode=0)
            ) as pip,
            mock.patch.object(update.subprocess, "Popen", side_effect=start),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            main(["start", "--home-wifi"])
        # THEN it installed the stable wheel and both surfaces get one notice
        self.assertIn("8.2-", str(pip.call_args.args[0][-1]))
        self.assertEqual(started, [[sys.executable, "-m", "tfs", "start", "--home-wifi"]])
        self.assertEqual(out.getvalue().count("TFS updated to 8.2."), 1)
        self.assertEqual(update.take_notice(self.folder), "TFS updated to 8.2.")
        self.assertIsNone(update.take_notice(self.folder))

    def test_windows_defers_until_the_helper_exits(self) -> None:
        # GIVEN a Windows helper still using this install
        updates = []
        with (
            mock.patch.object(update.sys, "platform", "win32"),
            mock.patch.object(update, "sleep") as tick,
            mock.patch.object(
                update, "prepare_auto", partial(update.prepare_auto, fetch=self.fetch)
            ),
        ):
            update._helpers.side_effect = [[(42, "Example tool")], [(42, "Example tool")], []]
            self.assertIsNone(update.prepare_auto(self.folder))
            # WHEN the daily check runs again after the helper exits
            update.watch(self.folder, updates.append)
        # THEN only the later check can request a restart
        self.assertEqual(tick.call_args_list, [mock.call(86400), mock.call(86400)])
        self.assertEqual(updates, ["uv"])

    def test_watch_retries_a_busy_update_lock_after_ten_minutes(self) -> None:
        # GIVEN setup holds the lock while a newer release is available
        with contextlib.ExitStack() as setup:
            setup.enter_context(update.update_lock(self.folder))
            updates = []

            def finish_setup(seconds):
                self.assertEqual(seconds, 600)
                self.assertFalse((self.folder / update.PENDING).exists())
                setup.close()

            # WHEN setup ends during the wait
            with (
                mock.patch.object(update, "sleep", side_effect=finish_setup) as wait,
                mock.patch.object(
                    update, "prepare_auto", partial(update.prepare_auto, fetch=self.fetch)
                ),
            ):
                update.before_start(self.folder, [], None, setup=True)
                update.watch(self.folder, updates.append)
        # THEN the next check stages the new wheel and requests a restart
        wait.assert_called_once_with(600)
        self.assertTrue(
            (self.folder / update.PENDING / self.releases[1]["assets"][0]["name"]).is_file()
        )
        self.assertEqual(updates, ["uv"])

    def test_watch_waits_a_day_when_there_is_no_newer_release(self) -> None:
        # GIVEN the installed release is the newest
        self.releases.pop()
        fetch = mock.Mock(wraps=self.fetch)
        with (
            mock.patch.object(update, "prepare_auto", partial(update.prepare_auto, fetch=fetch)),
            mock.patch.object(update, "sleep", side_effect=StopIteration) as wait,
            self.assertRaises(StopIteration),
        ):
            # WHEN the watcher checks for updates
            update.watch(self.folder, self.fail)
        # THEN it waits one day before checking again
        fetch.assert_called_once_with(update.RELEASES_URL)
        wait.assert_called_once_with(86400)

    def test_interrupted_update_keeps_unmigrated_data_and_restarts_the_old_version(self) -> None:
        # GIVEN a staged update whose process has ended before any migration
        db = self.folder / "tfs.db"
        db.write_bytes(b"original database")
        self.prepare()
        # WHEN a fresh start recovers the update
        with (
            mock.patch.object(update, "_alive", return_value=False),
            mock.patch.object(update, "hand_off_auto", side_effect=update.supervise),
            mock.patch.object(update, "_install_wheel", return_value=True) as install,
            mock.patch.object(update.subprocess, "Popen") as launch,
        ):
            update.before_start(self.folder, [], None, setup=False)
        # THEN only the saved version installs and the database stays intact
        self.assertIn("8.1-", install.call_args.args[1].name)
        self.assertEqual(install.call_count, 1)
        self.assertEqual(launch.call_args.args[0], [sys.executable, "-m", "tfs", "start"])
        self.assertEqual(db.read_bytes(), b"original database")

    def test_either_switch_prevents_an_install(self) -> None:
        # GIVEN a persisted preference changed through the command

        # WHEN
        main(["update", "--auto", "off"])
        self.assertIsNone(self.prepare())
        main(["update", "--auto", "on"])
        # THEN
        with mock.patch.dict(os.environ, {"TFS_NO_UPDATE_CHECK": "1"}):
            self.assertIsNone(self.prepare())
        self.assertIsNotNone(self.prepare())

    def test_a_bad_digest_for_either_wheel_leaves_the_engine_alone(self) -> None:
        # GIVEN a mismatch in the rollback wheel or the candidate
        for index in (0, 1):
            with self.subTest(index=index):
                asset = self.releases[index]["assets"][0]
                # WHEN
                with mock.patch.dict(asset, digest="sha256:wrong"):
                    # THEN no install is handed off
                    self.assertIsNone(self.prepare())

    def test_timeout_restores_only_this_migration_and_skips_until_a_newer_release(self) -> None:
        # GIVEN a candidate that migrates the database and never becomes healthy
        db = self.folder / "tfs.db"
        backup = self.folder / "backups" / "tfs-v1-invented.db"
        backup.parent.mkdir()
        for path, schema in ((db, 2), (backup, 1)):
            with contextlib.closing(sqlite3.connect(path)) as conn:
                conn.execute(f"PRAGMA user_version = {schema}")
        attempt = self.prepare()
        child = mock.Mock()
        child.poll.return_value = None

        def start(command, *, env):
            if env.get("TFS_UPDATE_VERSION"):
                update.record_backup(self.folder, backup)
            return child

        # WHEN the two minute deadline expires
        with (
            mock.patch.object(update, "monotonic", side_effect=[10, 130]),
            mock.patch.object(update, "_terminate", return_value=None),
            mock.patch.object(update.subprocess, "Popen", side_effect=start) as launch,
            mock.patch.object(
                update.subprocess, "run", return_value=mock.Mock(returncode=0)
            ) as pip,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            update.supervise(self.folder, attempt, [])
        # THEN the old wheel and database return, and only a newer release can update
        self.assertIn("8.1-", str(pip.call_args.args[0][-1]))
        self.assertEqual(launch.call_count, 2)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
        message = "TFS 8.2 could not start, so TFS went back to 8.1."
        self.assertEqual(out.getvalue().count(message), 1)
        self.assertEqual(update.take_notice(self.folder), message)
        self.assertIsNone(update.take_notice(self.folder))
        self.assertIsNone(self.prepare())
        self.releases.append(release("8.3", prerelease=False))
        self.assertIsNotNone(self.prepare())


if __name__ == "__main__":
    unittest.main()
