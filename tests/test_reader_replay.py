import io
import json
import os
from pathlib import Path
from unittest import mock

from tests.test_read_file import NOW, SessionTest
from tfs.importer.raw_store import save_raw
from tfs.importer.session import process_pending, rebuild_pending

THIS = "tests.test_reader_replay"
STOPPED_ENV = "TFS_TEST_STOPPED"


def read(path: str, fmt: str, out_path: str) -> dict:
    """A reader that emits one record per file: "key@label" is the key k with that label."""
    content = Path(path).read_text(encoding="utf-8")
    lines = []
    if content not in os.environ.get(STOPPED_ENV, "").split(","):
        key, _, label = content.partition("@")
        lines.append(
            json.dumps(
                {
                    "kind": "session" if key.startswith("run") else "event",
                    "stream": "records",
                    "key": key,
                    "revision_at": None,
                    "start_utc": "2026-02-28T18:12:33Z",
                    "end_utc": "2026-02-28T18:42:33Z",
                    "utc_offset_min": 0,
                    "local_date": "2026-02-28",
                    "label": label,
                    "family": "run" if key.startswith("run") else None,
                    "metric": None,
                    "values": {},
                    "origin_app": None,
                    "origin_device": None,
                    "plan_ref": None,
                }
            )
        )
    Path(out_path).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return {"status": "ok", "count": len(lines), "message": None}


class ReaderReplayTest(SessionTest):
    def save_for(self, connector: str, data: bytes) -> str:
        return save_raw(
            self.conn, self.data_dir, connector, "records", "json", io.BytesIO(data), now=NOW
        ).sha256

    def labels(self) -> list[tuple[str, str]]:
        rows = self.conn.execute(
            "SELECT connector, label FROM source_records ORDER BY connector, key"
        ).fetchall()
        return [tuple(row) for row in rows]

    def read_all_then_update_reader(self, *stopped: str) -> None:
        process_pending(self.conn, self.data_dir, module=THIS)
        rebuild_pending(self.conn)
        for table in ("files", "source_records"):
            self.conn.execute(
                f"UPDATE {table} SET reader_version = 'older' WHERE connector = 'fake_connector'"  # noqa: S608
            )
        self.enterContext(mock.patch.dict(os.environ, {STOPPED_ENV: ",".join(stopped)}))

    def test_a_reread_that_makes_the_same_records_writes_none_and_keeps_the_newest(self) -> None:
        # GIVEN a later file that replaced a record, then a new reader that makes the same records
        self.save_for("fake_connector", b"k@first")
        self.save_for("fake_connector", b"k@second")
        self.read_all_then_update_reader()

        # WHEN the files are read again
        results = process_pending(self.conn, self.data_dir, module=THIS)

        # THEN no row is written and the newest file's record stays
        self.assertEqual([(r.inserted, r.replaced, r.unchanged) for r in results], [(0, 0, 1)] * 2)
        self.assertEqual(self.labels(), [("fake_connector", "second")])

    def test_a_record_the_new_reader_no_longer_makes_is_removed(self) -> None:
        self.save_for("fake_connector", b"a@kept")
        self.save_for("fake_connector", b"b@dropped")
        self.read_all_then_update_reader("b@dropped")

        process_pending(self.conn, self.data_dir, module=THIS)

        self.assertEqual(self.labels(), [("fake_connector", "kept")])

    def test_a_group_left_with_no_members_is_removed(self) -> None:
        self.save_for("fake_connector", b"run1@morning")
        self.read_all_then_update_reader("run1@morning")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM session_groups").fetchone()[0], 1)

        process_pending(self.conn, self.data_dir, module=THIS)

        self.assertEqual(self.conn.execute("SELECT count(*) FROM session_groups").fetchone()[0], 0)

    def test_files_from_other_connectors_are_not_reread(self) -> None:
        self.save_for("fake_connector", b"k@first")
        self.save_for("other_app", b"k@theirs")
        self.read_all_then_update_reader("k@first", "k@theirs")

        process_pending(self.conn, self.data_dir, module=THIS)

        self.assertEqual(self.labels(), [("other_app", "theirs")])

    def test_a_file_held_in_reading_keeps_its_records_through_the_reset(self) -> None:
        first = self.save_for("fake_connector", b"a@one")
        self.save_for("fake_connector", b"b@two")
        self.read_all_then_update_reader()
        self.conn.execute("UPDATE files SET status = 'reading' WHERE sha256 = ?", (first,))

        process_pending(self.conn, self.data_dir, module=THIS)

        self.assertEqual(self.labels(), [("fake_connector", "one"), ("fake_connector", "two")])

    def test_reader_change_keeps_missing_file_records_and_rereads_present_files_once(self) -> None:
        # GIVEN
        missing = self.save_for("fake_connector", b"a@one")
        present = self.save_for("fake_connector", b"b@two")
        self.read_all_then_update_reader()
        self.conn.execute("UPDATE files SET status = 'missing' WHERE sha256 = ?", (missing,))

        # WHEN
        results = process_pending(self.conn, self.data_dir, module=THIS)

        # THEN
        self.assertEqual([(r.sha256, r.unchanged) for r in results], [(present, 1)])
        self.assertEqual(self.labels(), [("fake_connector", "one"), ("fake_connector", "two")])
        self.assertEqual(process_pending(self.conn, self.data_dir, module=THIS), [])
