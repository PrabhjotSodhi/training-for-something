import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tfs import sign_in_start


class SignInStartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict("os.environ"))
        os.environ.pop("TFS_HOME", None)
        os.environ.pop("XDG_CONFIG_HOME", None)
        self.enterContext(mock.patch.object(Path, "home", return_value=self.home))
        # The Windows entry lives in the registry, so the test uses a key of its own.
        self.key = rf"Software\TFS test {os.getpid()}"
        self.enterContext(mock.patch.object(sign_in_start, "_RUN_KEY", self.key))
        if sys.platform == "win32":
            import winreg

            self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, self.key)
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.key)

    def test_it_is_off_until_turned_on_and_off_again_after(self) -> None:
        self.assertIs(sign_in_start.is_on(), False)
        sign_in_start.turn(True)
        self.assertIs(sign_in_start.is_on(), True)
        sign_in_start.turn(False)
        sign_in_start.turn(False)
        self.assertIs(sign_in_start.is_on(), False)

    def test_an_entry_for_another_copy_of_tfs_is_off(self) -> None:
        with mock.patch.object(sys, "executable", str(self.home / "old" / "python")):
            sign_in_start.turn(True)
        self.assertIs(sign_in_start.is_on(), False)

    def test_a_chosen_data_folder_has_no_switch(self) -> None:
        with mock.patch.dict("os.environ", {"TFS_HOME": str(self.home)}):
            self.assertIsNone(sign_in_start.is_on())

    @unittest.skipUnless(sys.platform == "darwin", "launchd is on macOS")
    def test_the_mac_entry_keeps_the_path_that_finds_the_ai_tools(self) -> None:
        with mock.patch.dict("os.environ", {"PATH": "/opt/homebrew/bin:/usr/bin"}):
            sign_in_start.turn(True)
        entry = plistlib.loads(
            (self.home / "Library/LaunchAgents/training-for-something.plist").read_bytes()
        )
        self.assertEqual(entry["EnvironmentVariables"], {"PATH": "/opt/homebrew/bin:/usr/bin"})


if __name__ == "__main__":
    unittest.main()
