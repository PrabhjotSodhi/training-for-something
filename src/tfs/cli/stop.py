"""`tfs stop`: stop TFS, wherever it runs on this computer."""

import argparse
import sys

from tfs.cli import update


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the `stop` command."""
    subparsers.add_parser("stop", help="stop TFS").set_defaults(run=run)


def run(args: argparse.Namespace) -> int:
    """Stop a running TFS and say what happened."""
    try:
        print("TFS stopped." if update.stop() else "TFS is not running.")
    except TimeoutError:
        print("TFS did not stop. Try again in a minute.", file=sys.stderr)
        return 1
    return 0
