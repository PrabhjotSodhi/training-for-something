#!/bin/sh
# Installs uv if missing, then the newest TFS release wheel, then starts setup in the browser or this terminal.
set -eu

fail() { echo "$1" >&2; exit 1; }

echo "1/4 Checking uv"
if ! command -v uv >/dev/null 2>&1; then
  curl -fsSL https://astral.sh/uv/install.sh | sh || fail "Could not install uv."
  PATH="${UV_INSTALL_DIR:-${XDG_BIN_HOME:-$HOME/.local/bin}}:$PATH"
fi

echo "2/4 Finding the newest TFS release"
# releases/latest skips pre-releases, so read the list instead.
wheel=$(curl -fsSL "https://api.github.com/repos/PrabhjotSodhi/training-for-something/releases?per_page=1" 2>/dev/null \
  | grep -o '"browser_download_url": *"[^"]*/training_for_something_engine-[^"/]*\.whl"' | head -n 1 | cut -d'"' -f4 || true)
[ -n "$wheel" ] || fail "Could not find the newest TFS release."

echo "3/4 Installing TFS"
venv="$HOME/.tfs-python"
python="$venv/bin/python"
if [ ! -x "$python" ]; then
  uv venv --no-managed-python --no-python-downloads --python '>=3.12' "$venv" || fail "Install Python 3.12 or newer from python.org and rerun this installer."
fi
uv pip install --python "$python" "$wheel" || fail "Could not install TFS."
legacy="$(uv tool dir)/training-for-something/bin/python"
if [ -x "$legacy" ]; then uv tool uninstall training-for-something; fi

echo "4/4 Starting python -m tfs setup"
# When piped from curl, the choice and terminal setup need the terminal for keyboard input.
if ( : </dev/tty ) 2>/dev/null; then
  printf "Set up in your browser? Press Enter, or type t to set up in this terminal: "
  read -r answer </dev/tty || answer=""
  case "$answer" in t|T) exec "$python" -m tfs setup </dev/tty ;; esac
fi
exec "$python" -m tfs setup --browser
