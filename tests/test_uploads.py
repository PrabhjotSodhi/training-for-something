import hashlib
import http.client
import json
import sys
import tempfile
import unittest
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from pydantic import BaseModel, ConfigDict

from tfs import config
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.web.server import make_server
from tfs.web.uploads import Extraction, uploads_router

NOW = datetime(2026, 3, 3, 8, 1, tzinfo=UTC)
JPEG = b"\xff\xd8\xff\xe0invented photo bytes"
PDF = b"%PDF-1.7 invented report"


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    words: str


RECORD = """import json, sys
from pathlib import Path
args = sys.argv[1:]
files = {path.name: path.read_bytes().hex() for path in Path.cwd().iterdir()}
Path(__file__).with_suffix(".json").write_text(json.dumps([args, files, sys.stdin.read()]))
"""


def answer(output: object | None) -> str:
    """A fake tool that prints one successful result with this structured output."""
    event: dict = {"type": "result", "subtype": "success", "is_error": False, "result": ""}
    if output is not None:
        event["structured_output"] = output
    return RECORD + f"print({json.dumps(json.dumps(event))})\n"


class UploadsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.script = folder / "fake.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        self.jobs: list[Callable[[], None]] = []
        kinds = {"food": Extraction("Read the meal.", Note, web_search=True)}
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[uploads_router(self.path, kinds, self.jobs.append, lambda: NOW)],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def request(
        self, method: str, path: str, body: bytes = b"", content_type: str = "application/json"
    ) -> tuple[int, object]:
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": content_type,
            }
            c.request(method, path, body or None, headers)
            response = c.getresponse()
            return response.status, json.loads(response.read())

    def upload(self, body: bytes, content_type: str) -> int:
        status, state = self.request("POST", "/api/uploads?kind=food", body, content_type)
        self.assertEqual(status, 200, state)
        return state["id"]

    def stored_files(self) -> list[Path]:
        folder = self.path.parent / "uploads"
        return sorted(folder.iterdir()) if folder.exists() else []

    def test_a_photo_is_working_then_ready_with_the_checked_result(self) -> None:
        # GIVEN a fake tool that returns valid structured output
        self.script.write_text(answer({"words": "rice and beans"}), encoding="utf-8")
        # WHEN a JPEG is uploaded
        upload = self.upload(JPEG, "image/jpeg")
        # THEN it reads as working until the background job runs
        self.assertEqual(
            self.request("GET", f"/api/uploads/{upload}"),
            (
                200,
                {"id": upload, "kind": "food", "state": "working", "result": None, "message": None},
            ),
        )
        (job,) = self.jobs
        job()
        self.assertEqual(
            self.request("GET", f"/api/uploads/{upload}")[1],
            {
                "id": upload,
                "kind": "food",
                "state": "ready",
                "result": {"words": "rice and beans"},
                "message": None,
            },
        )
        # AND Discard closes it
        self.assertEqual(
            self.request("POST", f"/api/uploads/{upload}/discard"), (200, {"ok": True})
        )
        self.assertEqual(self.request("GET", f"/api/uploads/{upload}")[1]["state"], "discarded")
        self.assertEqual(self.request("POST", f"/api/uploads/{upload}/discard")[0], 409)

    def test_an_extra_field_or_no_structured_output_fails_with_the_plain_message(self) -> None:
        for output in [{"words": "rice", "advice": "eat more"}, None]:
            with self.subTest(output=output):
                # GIVEN a fake tool that answers outside the schema or not at all
                self.script.write_text(answer(output), encoding="utf-8")
                upload = self.upload(JPEG, "image/jpeg")
                # WHEN the job runs
                self.jobs.pop()()
                # THEN the upload failed and holds no result
                self.assertEqual(
                    self.request("GET", f"/api/uploads/{upload}")[1],
                    {
                        "id": upload,
                        "kind": "food",
                        "state": "failed",
                        "result": None,
                        "message": "TFS could not read the result.",
                    },
                )

    def test_the_tool_reads_only_the_copied_file_with_no_shell_or_edits(self) -> None:
        # GIVEN a fake tool that records how it was started
        self.script.write_text(answer({"words": "report"}), encoding="utf-8")
        upload = self.upload(PDF, "application/pdf")
        # WHEN the job runs
        self.jobs.pop()()
        # THEN the file sits in its working folder and only Read and WebSearch are allowed
        args, files, prompt = json.loads(self.script.with_suffix(".json").read_text())
        self.assertEqual(files, {"upload.pdf": PDF.hex()})
        self.assertIn("upload.pdf", prompt)
        self.assertIn("Read the meal.", prompt)
        self.assertEqual(args[args.index("--tools") + 1], "Read,WebSearch")
        disallowed = args[args.index("--disallowedTools") + 1 : args.index("--output-format")]
        self.assertEqual(disallowed, ["mcp__tfs__save", "mcp__tfs__propose"])
        allowed = args[args.index("--allowedTools") + 1 : args.index("--disallowedTools")]
        self.assertEqual(allowed, ["mcp__tfs__describe", "mcp__tfs__query", "WebSearch"])
        schema = json.loads(args[args.index("--json-schema") + 1])
        self.assertEqual(schema["required"], ["words"])
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(self.request("GET", f"/api/uploads/{upload}")[1]["state"], "ready")

    def test_typed_text_reaches_the_tool_as_data_with_no_file(self) -> None:
        # GIVEN a fake tool and a typed meal
        self.script.write_text(answer({"words": "toast"}), encoding="utf-8")
        body = json.dumps({"text": "Two slices of toast"}).encode()
        # WHEN it is uploaded and read
        upload = self.upload(body, "application/json")
        self.jobs.pop()()
        # THEN the words are in the prompt, no file is stored and the file route has nothing
        _, files, prompt = json.loads(self.script.with_suffix(".json").read_text())
        self.assertEqual(files, {})
        self.assertIn("Two slices of toast", prompt)
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(self.request("GET", f"/api/uploads/{upload}/file")[0], 404)

    def test_too_large_or_unknown_types_are_refused_before_anything_is_written(self) -> None:
        # GIVEN a 30 MB PDF announced by its length, an HTML page and a photo that is not a JPEG
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            c.putrequest("POST", "/api/uploads?kind=food")
            for name, value in [
                ("Origin", f"http://{config.SCREEN_HOST}:{self.port}"),
                ("X-TFS-Write", "1"),
                ("Content-Type", "application/pdf"),
                ("Content-Length", str(30 * 1024 * 1024)),
            ]:
                c.putheader(name, value)
            c.endheaders()
            # WHEN each arrives
            large = c.getresponse().status
        html = self.request("POST", "/api/uploads?kind=food", b"<html></html>", "text/html")[0]
        fake = self.request("POST", "/api/uploads?kind=food", b"<html></html>", "image/jpeg")[0]
        other = self.request("POST", "/api/uploads?kind=lab", PDF, "application/pdf")[0]
        # THEN TFS refuses them and stores nothing
        self.assertEqual((large, html, fake, other), (413, 415, 415, 400))
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM uploads").fetchone()[0], 0)
        self.assertEqual(self.jobs, [])

    def test_the_same_photo_twice_is_one_file_and_two_uploads(self) -> None:
        # GIVEN one photo
        # WHEN it is uploaded twice
        first, second = self.upload(JPEG, "image/jpeg"), self.upload(JPEG, "image/jpeg")
        # THEN one file holds it, both uploads serve it and each has its own job
        digest = hashlib.sha256(JPEG).hexdigest()
        self.assertEqual([path.name for path in self.stored_files()], [f"{digest}.jpg"])
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.jobs), 2)
        with closing(http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)) as c:
            c.request("GET", f"/api/uploads/{second}/file")
            response = c.getresponse()
            self.assertEqual(response.read(), JPEG)
            self.assertEqual(response.getheader("content-type"), "image/jpeg")
            self.assertEqual(response.getheader("cache-control"), "no-store")
