import http.client
import json
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tests.test_uploads import JPEG, NOW, PDF, answer
from tfs import config
from tfs.mcp.tool_access import open_reader, query
from tfs.persistence.migrations import migrate
from tfs.persistence.sqlite import connect
from tfs.providers import claude_code
from tfs.web import labs, uploads
from tfs.web.overview import read_overview
from tfs.web.server import make_server

MARKER = {
    "name": "Ferritin",
    "panel": "Iron studies",
    "value": 45,
    "value_text": "45",
    "unit": "ug/L",
    "range_low": None,
    "range_high": None,
    "range_text": None,
    "page": 2,
    "unsure": True,
}
REPORT = {"collected_on": None, "lab_name": None, "markers": [MARKER]}


class LabsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "tfs.db"
        self.conn = self.enterContext(closing(connect(self.path)))
        migrate(self.conn)
        self.script = folder / "reader.py"
        self.enterContext(patch.object(claude_code, "_PROGRAM", (sys.executable, str(self.script))))
        self.jobs = []
        server = make_server(
            config.SCREEN_HOST,
            0,
            push_handler=lambda *_: (200, {}),
            routers=[
                uploads.uploads_router(
                    self.path, {"lab": labs.EXTRACTION}, self.jobs.append, lambda: NOW
                ),
                labs.labs_router(self.path, lambda: NOW),
            ],
        )
        server.start()
        self.addCleanup(server.stop)
        self.port = server.sock.getsockname()[1]

    def request(
        self, method: str, route: str, body: object = None, mime: str = "application/json"
    ) -> tuple:
        """Send one same-origin request to the test dashboard."""
        with closing(
            http.client.HTTPConnection(config.SCREEN_HOST, self.port, timeout=5)
        ) as client:
            headers = {
                "Origin": f"http://{config.SCREEN_HOST}:{self.port}",
                "X-TFS-Write": "1",
                "Content-Type": mime,
            }
            client.request(
                method, route, body if isinstance(body, bytes) else json.dumps(body), headers
            )
            response = client.getresponse()
            data = response.read()
            return response.status, json.loads(data) if "json" in response.getheader(
                "content-type", ""
            ) else data

    def extract(self, report: dict, file: bytes = PDF) -> int:
        """Read an invented report with the fake command."""
        self.script.write_text(answer(report), encoding="utf-8")
        mime = "application/pdf" if file == PDF else "image/jpeg"
        status, upload = self.request("POST", "/api/uploads?kind=lab", file, mime)
        self.assertEqual(status, 200, upload)
        self.jobs.pop()()
        self.assertEqual(self.request("GET", f"/api/uploads/{upload['id']}")[1]["result"], report)
        return upload["id"]

    def test_review_corrects_value_and_preserves_the_file_until_and_after_save(self) -> None:
        upload = self.extract(REPORT)
        args, files, _ = json.loads(self.script.with_suffix(".json").read_text())
        self.assertEqual(
            (args[args.index("--tools") + 1], files), ("Read", {"upload.pdf": PDF.hex()})
        )
        body = {**REPORT, "upload": upload}
        for missing in (
            body,
            {**body, "collected_on": ""},
            {key: val for key, val in body.items() if key != "collected_on"},
        ):
            self.assertEqual(self.request("POST", "/api/labs/reports", missing)[0], 400)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM lab_reports").fetchone()[0], 0)
        body.update(
            collected_on="2026-03-01", markers=[{**MARKER, "value": 54, "value_text": "54"}]
        )
        status, saved = self.request("POST", "/api/labs/reports", body)
        self.assertEqual(status, 200, saved)
        self.assertEqual(self.request("POST", "/api/labs/reports", body)[0], 409)
        with closing(open_reader(self.path)) as reader:
            sql = "SELECT upload_id, value, value_text, range_low, range_high, range_text, page FROM coach_v1_lab_results"
            self.assertEqual(query(reader, sql)["rows"], [[upload, 54, "54", None, None, None, 2]])
            self.assertEqual(self.request("GET", f"/api/uploads/{upload}/file"), (200, PDF))
            self.assertEqual(
                self.request("POST", f"/api/labs/reports/{saved['id']}/delete")[0], 200
            )
            self.assertEqual(query(reader, sql)["rows"], [])

    def save_report(self, day: str, *markers: dict) -> str:
        """Save an invented report after its fake read completes."""
        report = {**REPORT, "collected_on": day, "markers": list(markers)}
        upload = self.extract(report)
        status, result = self.request("POST", "/api/labs/reports", {**report, "upload": upload})
        self.assertEqual(status, 200, result)
        return result["id"]

    def test_history_keeps_each_printed_range_and_compares_only_matching_units(self) -> None:
        first = {
            **MARKER,
            "value": 30,
            "value_text": "30",
            "range_low": 30,
            "range_high": 400,
            "range_text": "30-400",
        }
        latest = {
            **first,
            "value": 18,
            "value_text": "18",
            "range_low": 20,
            "range_high": 300,
            "range_text": "20-300",
        }
        self.save_report("2025-04-10", {**first, "unit": "mg/L"})
        self.save_report("2025-10-02", first)
        self.save_report("2026-03-01", latest, {**MARKER, "name": "Sample A", "panel": None})
        _, detail = self.request("GET", "/api/labs/marker?name=Ferritin")
        self.assertEqual(
            [
                (r["range_low"], r["range_high"], r["status"], r["different_unit"])
                for r in detail["results"]
            ],
            [
                (20, 300, "Below range", False),
                (30, 400, "In range", False),
                (30, 400, "In range", True),
            ],
        )
        _, page = self.request("GET", "/api/labs")
        self.assertEqual(page["collected_on"], "2026-03-01")
        self.assertEqual(
            [(r["marker"], r["status"]) for r in page["markers"]],
            [("Ferritin", "Below range"), ("Sample A", None)],
        )
        # THEN the list's history keeps only readings in the latest unit, oldest first.
        self.assertEqual(page["history"], {"Ferritin": [30, 18], "Sample A": [45]})
        self.assertEqual(self.request("GET", "/api/labs/names")[1], ["Ferritin", "Sample A"])
        (card,) = (c for c in read_overview(self.path, NOW).cards if c.type == "labs")
        self.assertEqual(
            ([r.marker for r in card.data.outside], card.data.collected_on),
            (["Ferritin"], "2026-03-01"),
        )

    def test_latest_report_overview_and_history_after_deletion(self) -> None:
        older = self.save_report("2026-01-01", {**MARKER, "range_high": 45, "range_text": "<45"})
        newer = self.save_report(
            "2026-02-01", {**MARKER, "name": "Sample B", "value": None, "value_text": "Trace"}
        )

        def card():
            return next(c.data for c in read_overview(self.path, NOW).cards if c.type == "labs")

        self.assertEqual((card().outside, card().all_in_range), ([], False))
        self.request("POST", f"/api/labs/reports/{newer}/delete")
        self.assertEqual(
            [(r.marker, r.status) for r in card().outside], [("Ferritin", "Above range")]
        )
        self.request("POST", f"/api/labs/reports/{older}/delete")
        self.assertNotIn("labs", [c.type for c in read_overview(self.path, NOW).cards])
        self.assertEqual(self.request("GET", "/api/labs/marker?name=Ferritin")[0], 404)

    def test_only_complete_report_ranges_can_put_all_markers_in_range(self) -> None:
        self.save_report("2026-01-02", {**MARKER, "range_low": 45, "range_text": ">=45"})
        [card] = (c for c in read_overview(self.path, NOW).cards if c.type == "labs")
        self.assertTrue(card.data.all_in_range)
        self.assertEqual(card.data.outside, [])

    def test_a_missing_field_fails_extraction_and_text_cannot_start_a_lab_job(self) -> None:
        incomplete = {key: value for key, value in MARKER.items() if key != "range_high"}
        self.script.write_text(answer({**REPORT, "markers": [incomplete]}), encoding="utf-8")
        _, upload = self.request("POST", "/api/uploads?kind=lab", PDF, "application/pdf")
        self.jobs.pop()()
        _, state = self.request("GET", f"/api/uploads/{upload['id']}")
        self.assertEqual((state["state"], state["result"]), ("failed", None))
        self.assertEqual(self.request("POST", "/api/uploads?kind=lab", {"text": "No file"})[0], 415)
        self.assertEqual(self.jobs, [])

    def test_closed_wrong_kind_and_working_uploads_cannot_be_saved(self) -> None:
        photo = self.extract(REPORT, JPEG)
        self.request("POST", f"/api/uploads/{photo}/discard")
        food = uploads.receive(self.path, "food", "image/jpeg", JPEG, NOW)
        working = uploads.receive(self.path, "lab", "application/pdf", PDF, NOW)
        for upload, status in [(photo, 409), (food, 400), (working, 409)]:
            result = self.request(
                "POST",
                "/api/labs/reports",
                {**REPORT, "collected_on": "2026-03-01", "upload": upload},
            )
            self.assertEqual(result[0], status, result)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM lab_results").fetchone()[0], 0)
