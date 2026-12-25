import contextlib
import io
import itertools
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from time import monotonic, sleep
from unittest import mock

from tfs import config, keep_running
from tfs.cli import main, start, update
from tfs.engine import EngineAlreadyRunningError, tfs_answers_ping

KILLED = 1
STOPPED = 0


class KeepRunningTest(unittest.TestCase):
    def keep(self, codes, seconds_apart=1):
        """Run a fake TFS that ends with each code in turn. Keep its runs, log lines and result."""
        self.run_tfs = mock.Mock(side_effect=codes)
        self.log = mock.Mock()
        clock = itertools.count(step=seconds_apart)
        return keep_running.keep(
            self.run_tfs, self.log, clock=lambda: next(clock), pause=mock.Mock()
        )

    def test_a_crash_starts_tfs_again_and_a_stop_does_not(self) -> None:
        self.assertEqual(self.keep([KILLED, -11, STOPPED]), STOPPED)
        self.assertEqual(self.run_tfs.call_count, 3)

    def test_a_refused_start_is_not_tried_again(self) -> None:
        self.assertEqual(self.keep([keep_running.REFUSED]), keep_running.REFUSED)
        self.log.assert_not_called()

    def test_quick_crashes_in_a_row_end_with_a_log_line(self) -> None:
        self.keep(itertools.repeat(KILLED))
        self.assertEqual(self.run_tfs.call_count, keep_running.MAX_CRASHES)
        self.assertIn("stays off", self.log.call_args.args[0])

    def test_crashes_far_apart_never_give_up(self) -> None:
        self.keep([KILLED] * 20 + [STOPPED], seconds_apart=keep_running.WINDOW_SECONDS)
        self.assertEqual(self.run_tfs.call_count, 21)


class HiddenStartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            mock.patch.dict(os.environ, {"TFS_HOME": str(self.folder), "TFS_NO_UPDATE_CHECK": "1"})
        )

    def test_a_hidden_start_runs_the_engine_with_its_options(self) -> None:
        for platform in ("win32", "linux"):
            with (
                self.subTest(platform=platform),
                mock.patch.object(start.sys, "platform", platform),
                mock.patch.object(start.subprocess, "CREATE_NO_WINDOW", 0, create=True),
                mock.patch.object(start.subprocess, "Popen") as window,
                mock.patch.object(start.os, "dup2") as output,
                mock.patch.object(keep_running.signal, "signal"),
                mock.patch.object(keep_running.subprocess, "call", return_value=STOPPED) as tfs,
            ):
                self.assertEqual(main(["start", "--hidden", "--home-wifi"]), 0)
                if platform == "win32":
                    # The new process runs keep_running.py with these arguments.
                    script, folder, *flags = window.call_args.args[0][3:]
                    self.assertEqual(script, keep_running.__file__)
                    keep_running.run(folder, flags)
                else:
                    self.assertEqual(output.call_args.args[1], 1)
                tfs.assert_called_once_with([sys.executable, "-m", "tfs", "start", "--home-wifi"])

    def test_already_running_tells_a_hidden_start_to_stay_off(self) -> None:
        for hidden, code in (({}, 1), ({keep_running.HIDDEN: "1"}, keep_running.REFUSED)):
            with (
                self.subTest(hidden=hidden),
                mock.patch.dict(os.environ, hidden),
                mock.patch.object(start, "Engine") as engine,
                contextlib.redirect_stderr(io.StringIO()),
            ):
                engine.return_value.start.side_effect = EngineAlreadyRunningError("running")
                self.assertEqual(main(["start"]), code)

    def test_a_windows_update_keeps_a_hidden_tfs_running_and_leaves_a_window_alone(self) -> None:
        for hidden in ({}, {keep_running.HIDDEN: "1"}):
            with (
                self.subTest(hidden=hidden),
                mock.patch.dict(os.environ, hidden),
                mock.patch.object(update.sys, "platform", "win32"),
                mock.patch.object(update, "_windows_handoff") as handoff,
            ):
                self.assertEqual(update.hand_off_auto(self.folder, "uv", []), STOPPED)
                self.assertEqual("'--hidden'" in handoff.call_args.args[0], bool(hidden))


@unittest.skipUnless(os.environ.get("CI"), "starts a real TFS on its own port")
class RealCrashTest(unittest.TestCase):
    def test_a_killed_tfs_comes_back_and_a_stopped_one_does_not(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        running = folder / update.RUNNING_FILE
        env = {**os.environ, "TFS_HOME": str(folder), "TFS_NO_UPDATE_CHECK": "1"}

        def started(not_pid: str = "") -> str:
            deadline = monotonic() + 60
            pid = ""
            while pid in ("", not_pid) or not tfs_answers_ping(config.SCREEN_PORT):
                self.assertLess(monotonic(), deadline, "TFS did not start")
                sleep(0.5)
                pid = running.read_text() if running.exists() else ""
            return pid

        def stop() -> None:
            subprocess.run([sys.executable, "-m", "tfs", "stop"], env=env, timeout=60, check=False)

        hidden = subprocess.Popen([sys.executable, "-m", "tfs", "start", "--hidden"], env=env)
        self.addCleanup(hidden.wait, 30)
        self.addCleanup(stop)
        first = started()
        os.kill(int(first), getattr(signal, "SIGKILL", signal.SIGTERM))
        started(not_pid=first)
        stop()
        sleep(keep_running.PAUSE_SECONDS + 5)
        self.assertFalse(tfs_answers_ping(config.SCREEN_PORT))
        self.assertEqual(hidden.wait(30), 0)


if __name__ == "__main__":
    unittest.main()
