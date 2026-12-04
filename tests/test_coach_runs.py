import json
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code


class CoachRunTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.script = folder / "fake.py"
        self.program = (sys.executable, str(self.script))
        self.enterContext(patch.object(claude_code, "_PROGRAM", self.program, create=True))

    def test_run_briefs_the_tool_and_stores_only_the_answer_and_call_names(self) -> None:
        # GIVEN goals, limits and plan items on both sides of this week's boundary
        today = datetime.now(UTC).astimezone().date()
        monday = today - timedelta(days=today.weekday())
        self.conn.execute("INSERT INTO goals VALUES ('g', 'race', ?, '{}')", (today.isoformat(),))
        self.conn.execute("INSERT INTO limits VALUES ('l', 'rest day', '{}')")
        self.conn.execute(
            "INSERT INTO journal VALUES (1, 'r', '{}', '{}', 'chat', '2026-01-01T00:00:00Z', 1)"
        )
        for days, label in [
            (-1, "Last week"),
            (0, "First practice"),
            (6, "Last practice"),
            (7, "Next week"),
        ]:
            self.conn.execute(
                "INSERT INTO plan_items (id, version, plan_version, local_date, family, label, why)"
                " VALUES (?, 1, 1, ?, 'run', ?, 'practice')",
                (label, (monday + timedelta(days=days)).isoformat(), label),
            )
        self.script.write_text(
            """import json, sys
from pathlib import Path
args = sys.argv[1:]
config = Path(args[args.index("--mcp-config") + 1])
record = [args, json.loads(config.read_text(encoding="utf-8")), sys.stdin.buffer.read().decode(), list(Path.cwd().iterdir())]
Path(__file__).with_suffix(".json").write_text(json.dumps(record))
print(json.dumps({"type":"assistant","message":{"content":[{"type":"tool_use","name":"WebSearch","input":{"query":"invented detail"}}]}}))
print(json.dumps({"type":"result","subtype":"success","is_error":False,"result":"Take a rest."}))
""",
            encoding="utf-8",
        )
        # WHEN a question is passed through the real subprocess boundary
        question = "How should I pace practice?"
        run_id = claude_code.run(self.path, question)
        # THEN a single completed row survives reopening the database
        with closing(connect(self.path)) as reader:
            (row,) = reader.execute("SELECT * FROM coach_runs").fetchall()
        self.assertEqual(
            (row["id"], row["question"], row["status"], row["answer"]),
            (run_id, question, "done", "Take a rest."),
        )
        self.assertEqual(json.loads(row["tool_calls_json"]), ["WebSearch"])
        self.assertTrue(row["started_at"].endswith("Z") and row["finished_at"].endswith("Z"))
        args, config, prompt, cwd_files = json.loads(self.script.with_suffix(".json").read_text())
        config_path = args[args.index("--mcp-config") + 1]
        self.assertEqual(
            args,
            [
                "-p",
                "--permission-mode",
                "default",
                "--tools",
                "WebSearch",
                "--strict-mcp-config",
                "--mcp-config",
                config_path,
                "--allowedTools",
                "mcp__tfs__describe",
                "mcp__tfs__query",
                "WebSearch",
                "--disallowedTools",
                "mcp__tfs__save",
                "mcp__tfs__propose",
                "--output-format",
                "stream-json",
                "--verbose",
            ],
        )
        tfs_home = config["mcpServers"]["tfs"]["env"]["TFS_HOME"]
        self.assertTrue(self.path.parent.samefile(tfs_home))
        self.assertEqual(
            config["mcpServers"],
            {
                "tfs": {
                    "command": sys.executable,
                    "args": ["-m", "tfs", "mcp", "--read-only"],
                    "env": {"TFS_HOME": tfs_home},
                }
            },
        )
        self.assertEqual(cwd_files, [])
        self.assertFalse(Path(config_path).exists())
        for part in [question, "race", "rest day", "First practice", "Last practice", "pending"]:
            self.assertIn(part, prompt)
        for part in ["Last week", "Next week"]:
            self.assertNotIn(part, prompt)

    def test_failures_store_only_the_kind_and_a_safe_message(self) -> None:
        # GIVEN a fake program that reports each failure with invented sensitive text
        for kind, code in [
            ("out_of_usage", """print('{"type":"assistant","error":"rate_limit"}')"""),
            ("not_logged_in", """print('{"type":"assistant","error":"authentication_failed"}')"""),
            ("out_of_usage", "print('usage limit reached', file=sys.stderr)"),
            ("not_logged_in", "print('not logged in', file=sys.stderr)"),
            ("command_not_found", ""),
            ("unreadable_output", "print('broken stream')"),
            ("timeout", "import time; time.sleep(60)"),
        ]:
            with self.subTest(kind=kind):
                self.script.write_text(
                    "import sys\nprint('/example/key=fake-secret', file=sys.stderr)\n"
                    + code
                    + "\nsys.exit(1)\n"
                )
                program = (
                    (str(self.path.parent / "absent"),)
                    if kind == "command_not_found"
                    else self.program
                )
                # WHEN the process exits, fails to start or exceeds its deadline
                with (
                    patch.object(claude_code, "_PROGRAM", program),
                    patch.object(
                        claude_code, "_TIMEOUT", 0.1 if kind == "timeout" else 10, create=True
                    ),
                ):
                    run_id = claude_code.run(self.path, "Question?")
                # THEN diagnostics never enter the saved message
                row = self.conn.execute("SELECT * FROM coach_runs WHERE id=?", (run_id,)).fetchone()
                self.assertEqual((row["status"], row["error_kind"]), ("failed", kind))
                self.assertTrue(row["error_message"])
                self.assertNotRegex(row["error_message"], r"[/\\]|fake-secret")
                self.assertIsNone(row["answer"])
