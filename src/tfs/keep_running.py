"""Start TFS again when it crashes while it runs with no window.

Windows runs this file as its own small process with only the standard library, because it
cannot replace a package in an update while a program still has it open.
"""

import os
import signal
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep

HIDDEN = "TFS_HIDDEN"
REFUSED = 3
MAX_CRASHES = 5
WINDOW_SECONDS = 10 * 60
PAUSE_SECONDS = 5


def refusal() -> int:
    """The exit code when TFS says why it cannot start. Trying again would not help."""
    # Task Manager ends a program with code 1, so a hidden refusal needs a code of its own.
    return REFUSED if HIDDEN in os.environ else 1


def keep(
    run_tfs: Callable[[], int],
    log: Callable[[str], None],
    *,
    clock: Callable[[], float] = monotonic,
    pause: Callable[[float], None] = sleep,
) -> int:
    """Run TFS until it ends on purpose, or crashes too often. Return its last exit code."""
    crashes: list[float] = []
    while (code := run_tfs()) not in (0, REFUSED):
        now = clock()
        crashes = [crash for crash in crashes if now - crash < WINDOW_SECONDS] + [now]
        if len(crashes) == MAX_CRASHES:
            log(
                f"TFS crashed {MAX_CRASHES} times in {WINDOW_SECONDS // 60} minutes, so it stays"
                f" off (exit code {code}). Run python -m tfs start to see why."
            )
            break
        # Signing out ends TFS too. The pause lets this process end with it.
        pause(PAUSE_SECONDS)
        log(f"TFS crashed and is starting again (exit code {code}).")
    return code


def run(data_dir: Path, flags: list[str]) -> int:
    """Run `tfs start` and keep it running. Crashes go in keep-running.log in the data folder."""

    def log(line: str) -> None:
        with (data_dir / "keep-running.log").open("a", encoding="utf-8") as file:
            file.write(f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {line}\n")

    # Ending this process ends TFS. Ctrl+C reaches TFS too, so this process waits for it to stop.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: None)
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ[HIDDEN] = "1"
    return keep(lambda: subprocess.call([sys.executable, "-m", "tfs", "start", *flags]), log)


if __name__ == "__main__":
    raise SystemExit(run(Path(sys.argv[1]), sys.argv[2:]))
