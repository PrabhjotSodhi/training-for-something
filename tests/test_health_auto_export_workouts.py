import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.helpers import read_records
from tfs.connectors.health_auto_export.connector import read

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "health_auto_export" / "workouts.json"
RUN_ID = "A1B2C3D4-0000-4000-8000-000000000001"


class HealthAutoExportWorkoutsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.result, records = read_records(self, read, FIXTURE_PATH, "rest_json")
        self.sessions = {record["key"]: record for record in records}

    def test_run_becomes_a_session_with_its_values(self) -> None:
        self.assertEqual(
            self.sessions[RUN_ID],
            {
                "kind": "session",
                "stream": "workouts",
                "key": RUN_ID,
                "revision_at": None,
                "start_utc": "2026-10-21T17:00:00Z",
                "end_utc": "2026-10-21T17:41:00Z",
                "utc_offset_min": 780,
                "local_date": "2026-10-22",
                "label": "Outdoor Run",
                "family": "run",
                "values": {
                    "duration_s": 2460.0,
                    "distance_m": 8020.0,
                    "active_energy_kcal": 512.3,
                    "total_energy_kcal": 557.0,
                    "avg_hr": 151.2,
                    "max_hr": 176.0,
                },
                "origin_app": None,
                "origin_device": None,
                "plan_ref": None,
            },
        )

    def test_strength_workout_reads_heart_rate_from_its_own_fields(self) -> None:
        record = self.sessions["A1B2C3D4-0000-4000-8000-000000000002"]

        self.assertEqual(record["family"], "strength")
        self.assertEqual(record["values"]["avg_hr"], 118.0)
        self.assertEqual(record["values"]["max_hr"], 141.0)

    def test_effort_rating_and_estimate_are_read_when_present(self) -> None:
        # GIVEN a rated workout in the fixture and one that only has an estimate
        estimated = Path(tempfile.mkdtemp()) / "estimated.json"
        self.addCleanup(shutil.rmtree, estimated.parent)
        estimated.write_text(
            json.dumps(
                {
                    "data": {
                        "workouts": [
                            {
                                "id": "e1",
                                "start": "2026-10-22 06:00:00 +1300",
                                "end": "2026-10-22 06:30:00 +1300",
                                "estimatedEffortScore": {"qty": 6, "units": "appleEffortScore"},
                            }
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )

        # WHEN both are read
        _, records = read_records(self, read, estimated, "rest_json")

        # THEN the rating and the estimate land in their own values
        rated = self.sessions["A1B2C3D4-0000-4000-8000-000000000002"]["values"]
        self.assertEqual(rated["effort_rating"], 7.0)
        self.assertNotIn("effort_estimate", rated)
        self.assertEqual(records[0]["values"], {"effort_estimate": 6.0})

    def test_weather_climb_and_recovery_are_read_when_present(self) -> None:
        # GIVEN a workout in feet and Fahrenheit, with heart rate readings after its end
        path = Path(tempfile.mkdtemp()) / "extras.json"
        self.addCleanup(shutil.rmtree, path.parent)
        after = [(1, 150), (30, 138), (62, 121), (110, 112)]
        workout = {
            "id": "x1",
            "start": "2026-10-22 06:00:00 +1300",
            "end": "2026-10-22 06:30:00 +1300",
            "elevationUp": {"qty": 100, "units": "ft"},
            "temperature": {"qty": 68, "units": "degF"},
            "humidity": {"qty": 79, "units": "%"},
            "heartRateRecovery": [
                {
                    "date": f"2026-10-22 06:{30 + s // 60}:{s % 60:02d} +1300",
                    "Avg": bpm,
                    "units": "bpm",
                }
                for s, bpm in after
            ],
        }
        broken = workout | {"id": "x2", "heartRateRecovery": [{"Avg": 150}, {"Avg": 120}]}
        path.write_text(json.dumps({"data": {"workouts": [workout, broken]}}), encoding="utf-8")

        _, records = read_records(self, read, path, "rest_json")

        # THEN climb is in metres, heat in Celsius, and recovery is the fall to the reading
        # nearest a minute on, while unreadable recovery rows leave the workout intact
        values = records[0]["values"]
        self.assertAlmostEqual(values["ascent_m"], 30.48)
        self.assertAlmostEqual(values["temperature_c"], 20.0)
        self.assertEqual((values["humidity_pct"], values["hr_recovery_bpm"]), (79.0, 29))
        self.assertNotIn("hr_recovery_bpm", records[1]["values"])
        self.assertEqual(records[1]["values"]["humidity_pct"], 79.0)

    def test_running_form_metrics_are_kept_as_measurements(self) -> None:
        # GIVEN running power and ground contact readings in a metrics payload
        path = Path(tempfile.mkdtemp()) / "form.json"
        self.addCleanup(shutil.rmtree, path.parent)
        metrics = [
            {
                "name": "running_power",
                "units": "W",
                "data": [{"date": "2026-10-22 06:01:00 +1300", "qty": 251}],
            },
            {
                "name": "running_ground_contact_time",
                "units": "ms",
                "data": [{"date": "2026-10-22 06:01:00 +1300", "qty": 248}],
            },
        ]
        path.write_text(json.dumps({"data": {"metrics": metrics}}), encoding="utf-8")

        _, records = read_records(self, read, path, "rest_json")

        # THEN each becomes its own measurement in watts and milliseconds
        found = {r["metric"]: r["values"] for r in records}
        self.assertEqual(found["running_power"], {"value": 251, "unit": "W"})
        self.assertEqual(found["running_ground_contact_time"], {"value": 248, "unit": "ms"})

    def test_sport_with_no_family_keeps_its_label(self) -> None:
        record = self.sessions["A1B2C3D4-0000-4000-8000-000000000003"]

        self.assertIsNone(record["family"])
        self.assertEqual(record["label"], "Curling")
        self.assertEqual(record["values"], {})

    def test_workout_without_an_id_is_skipped_and_counted(self) -> None:
        self.assertEqual(len(self.sessions), 3)
        self.assertEqual(
            self.result,
            {"status": "partial", "count": 3, "message": "Skipped 1 workout without an id."},
        )

    def workouts(self, *workouts: dict) -> list[dict]:
        payload = Path(tempfile.mkdtemp()) / "push.json"
        self.addCleanup(shutil.rmtree, payload.parent)
        payload.write_text(json.dumps({"data": {"workouts": list(workouts)}}), encoding="utf-8")
        return read_records(self, read, payload, "rest_json")[1]

    def test_workout_samples_become_streams_on_one_time_list(self) -> None:
        # GIVEN an indoor run with heart rate every 5 s, distance and steps every 2 s,
        # an outdoor walk with a route, and a run with an unreadable heart rate sample
        def at(second: int) -> str:
            return f"2026-10-22 06:00:{second:02d} +1300"

        start = {"start": at(0), "end": at(30)}
        indoor = start | {
            "id": "indoor",
            "heartRateData": [
                {"date": at(0), "Avg": 140, "units": "bpm"},
                {"date": at(5), "Avg": 150, "units": "bpm"},
            ],
            "walkingAndRunningDistance": [
                {"date": at(s), "qty": 0.003, "units": "km"} for s in range(0, 5, 2)
            ],
            "stepCount": [{"date": at(s), "qty": 3, "units": "steps"} for s in range(0, 5, 2)],
        }
        point = {"latitude": -36.9, "longitude": 174.9, "altitude": 12, "speed": 1.5}
        outdoor = start | {"id": "outdoor", "route": [point | {"timestamp": at(1)}]}
        broken = start | {
            "id": "broken",
            "heartRateData": [{"date": at(0), "Avg": "fast", "units": "bpm"}],
        }

        streams = {
            record["key"]: record.get("streams")
            for record in self.workouts(indoor, outdoor, broken)
        }

        # THEN speed and cadence come from the samples since the one before, blank where a metric has none
        self.assertEqual(
            streams["indoor"],
            {
                "time": [0, 2, 4, 5],
                "heart_rate": [140.0, None, None, 150.0],
                "speed": [None, 1.5, 1.5, None],
                "cadence": [None, 90.0, 90.0, None],
            },
        )
        self.assertEqual(
            streams["outdoor"],
            {"time": [1], "lat": [-36.9], "lon": [174.9], "altitude": [12.0], "speed": [1.5]},
        )
        # AND a bad sample drops only the streams, never the workout
        self.assertIsNone(streams["broken"])
