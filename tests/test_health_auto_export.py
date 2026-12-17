import json
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

from tests.helpers import read_records
from tfs.connectors.health_auto_export.connector import read
from tfs.connectors.testing.contract_checks import ConnectorContract

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "health_auto_export" / "metrics.json"
FIXTURE = (str(FIXTURE_PATH), "rest_json")
WORKOUTS_FIXTURE = (str(FIXTURE_PATH.with_name("workouts.json")), "rest_json")

STEPS_DATE = "2026-10-20 00:00:00 +1300"
STEPS_SOURCE = "Ana's iPhone|Ana's Apple Watch"


class HealthAutoExportReadTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _read_body(self, body: str) -> tuple[dict, list[dict]]:
        path = self.folder / "payload.json"
        path.write_text(body, encoding="utf-8")
        return read_records(self, read, path, "rest_json")

    def _read_fixture(self) -> tuple[dict, dict[str, dict]]:
        result, records = self._read_body(FIXTURE_PATH.read_text(encoding="utf-8"))
        return result, {record["metric"] + "|" + record["key"]: record for record in records}

    def test_merged_step_total_becomes_a_measurement(self) -> None:
        result, records = self._read_fixture()

        self.assertEqual(result, {"status": "ok", "count": 8, "message": None})
        self.assertEqual(
            records[f"steps|step_count|{STEPS_SOURCE}|{STEPS_DATE}"],
            {
                "kind": "measurement",
                "stream": "metrics",
                "key": f"step_count|{STEPS_SOURCE}|{STEPS_DATE}",
                "revision_at": None,
                "start_utc": "2026-10-19T11:00:00Z",
                "end_utc": None,
                "utc_offset_min": 780,
                "local_date": "2026-10-20",
                "label": None,
                "family": None,
                "metric": "steps",
                "values": {"value": 4210.0, "unit": "count", "merged": True},
                "origin_app": "Health Auto Export",
                "origin_device": STEPS_SOURCE,
                "plan_ref": None,
            },
        )

    def test_steps_sent_every_few_seconds_add_up_per_minute(self) -> None:
        samples = [
            {"date": "2026-12-14 07:00:05 +1300", "qty": 10, "source": "Watch"},
            {"date": "2026-12-14 07:00:40 +1300", "qty": 15, "source": "Watch"},
            {"date": "2026-12-14 07:01:02 +1300", "qty": 7, "source": "Watch"},
        ]
        body = {"data": {"metrics": [{"name": "step_count", "units": "count", "data": samples}]}}

        _, records = self._read_body(json.dumps(body))

        self.assertEqual(
            [(record["key"], record["values"]["value"]) for record in records],
            [
                ("step_count|Watch|2026-12-14 07:00:00 +1300", 25.0),
                ("step_count|Watch|2026-12-14 07:01:00 +1300", 7.0),
            ],
        )

    def test_activity_totals_add_up_per_minute_in_stored_units(self) -> None:
        def metric(name: str, units: str) -> dict:
            samples = [
                {"date": f"2026-12-14 07:00:{second:02} +1300", "qty": 2, "source": "Watch"}
                for second in (5, 40)
            ]
            return {"name": name, "units": units, "data": samples}

        body = {
            "data": {
                "metrics": [
                    metric("basal_energy_burned", "kJ"),
                    metric("walking_running_distance", "km"),
                    metric("flights_climbed", "count"),
                    metric("apple_exercise_time", "min"),
                    metric("apple_stand_time", "min"),
                    metric("time_in_daylight", "min"),
                ]
            }
        }

        _, records = self._read_body(json.dumps(body))

        self.assertEqual(
            [(r["metric"], round(r["values"]["value"], 4), r["values"]["unit"]) for r in records],
            [
                ("resting_energy", 0.956, "kcal"),
                ("walking_running_distance", 4000.0, "m"),
                ("flights_climbed", 4.0, "count"),
                ("exercise_time", 240.0, "s"),
                ("stand_time", 240.0, "s"),
                ("time_in_daylight", 240.0, "s"),
            ],
        )

    def test_vitals_and_walking_readings_stay_one_per_sample(self) -> None:
        def metric(name: str, units: str, qty: float) -> dict:
            sample = {
                "date": "2026-12-14 23:30:00 +1300",
                "start": "2026-12-14 23:30:00 +1300",
                "end": "2026-12-14 23:30:00 +1300",
                "qty": qty,
                "source": "Watch",
            }
            later = sample | {"date": "2026-12-14 23:30:20 +1300"}
            return {"name": name, "units": units, "data": [sample, later]}

        body = {
            "data": {
                "metrics": [
                    metric("respiratory_rate", "count/min", 14),
                    metric("blood_oxygen_saturation", "%", 96),
                    metric("apple_sleeping_wrist_temperature", "degC", 35),
                    metric("breathing_disturbances", "count", 2),
                    metric("walking_speed", "km/hr", 3.6),
                    metric("walking_step_length", "cm", 70),
                    metric("apple_stand_hour", "count", 1),
                ]
            }
        }

        _, records = self._read_body(json.dumps(body))

        self.assertEqual(
            [
                (r["metric"], round(r["values"]["value"], 4), r["values"]["unit"], r["local_date"])
                for r in records[::2]
            ],
            [
                ("respiratory_rate", 14.0, "breaths/min", "2026-12-15"),
                ("blood_oxygen", 96.0, "%", "2026-12-14"),
                ("wrist_temperature", 35.0, "°C", "2026-12-15"),
                ("breathing_disturbances", 2.0, "count/h", "2026-12-15"),
                ("walking_speed", 1.0, "m/s", "2026-12-14"),
                ("walking_step_length", 70.0, "cm", "2026-12-14"),
                ("stand_hours", 1.0, "count", "2026-12-14"),
            ],
        )
        self.assertEqual(len(records), 14)

    def test_kilojoules_become_kcal(self) -> None:
        _, records = self._read_fixture()

        record = records[f"active_energy|active_energy|Ana's Apple Watch|{STEPS_DATE}"]
        self.assertEqual(record["values"], {"value": 100.0, "unit": "kcal"})

    def test_heart_rate_keeps_average_min_and_max(self) -> None:
        _, records = self._read_fixture()

        record = records["heart_rate|heart_rate|Ana's Apple Watch|2026-10-20 09:00:00 +1300"]
        self.assertEqual(record["values"], {"value": 72.5, "min": 61.0, "max": 98.0, "unit": "bpm"})

    def test_sample_without_source_and_unmapped_metric(self) -> None:
        result, records = self._read_fixture()

        record = records["steps|step_count|-|2026-10-21 00:00:00 +1300"]
        self.assertIsNone(record["origin_device"])
        self.assertEqual(record["values"], {"value": 3050.0, "unit": "count"})
        self.assertFalse([key for key in records if "dietary_water" in key])
        self.assertEqual(result["status"], "ok")

    def test_vo2_max_keeps_its_value_and_unit(self) -> None:
        # GIVEN a push with one VO2 max sample
        body = json.dumps(
            {
                "data": {
                    "metrics": [
                        {
                            "name": "vo2_max",
                            "units": "ml/(kg·min)",
                            "data": [{"date": "2026-03-02 08:00:00 +1300", "qty": 41.3}],
                        },
                        {
                            "name": "body_fat_percentage",
                            "units": "%",
                            "data": [{"date": "2026-03-02 08:00:00 +1300", "qty": 21}],
                        },
                    ]
                }
            }
        )

        # WHEN it is read
        _, records = self._read_body(body)

        # THEN both become measurements in TFS units
        self.assertEqual(
            [(record["metric"], record["values"], record["local_date"]) for record in records],
            [
                ("vo2_max", {"value": 41.3, "unit": "mL/kg/min"}, "2026-03-02"),
                ("body_fat", {"value": 21.0, "unit": "%"}, "2026-03-02"),
            ],
        )

    def test_body_composition_metrics_are_read_in_stored_units_with_their_source(self) -> None:
        def metric(name: str, units: str, qty: float) -> dict:
            sample = {"date": "2026-03-02 08:00:00 +1300", "qty": qty, "source": "Ana's Scale"}
            return {"name": name, "units": units, "data": [sample]}

        body = json.dumps(
            {
                "data": {
                    "metrics": [
                        metric("lean_body_mass", "lb", 100),
                        metric("waist_circumference", "in", 30),
                        metric("body_mass_index", "count", 22.5),
                        metric("height", "ft", 5),
                    ]
                }
            }
        )

        _, records = self._read_body(body)

        self.assertEqual(
            [
                (
                    r["metric"],
                    round(r["values"]["value"], 4),
                    r["values"]["unit"],
                    r["origin_device"],
                )
                for r in records
            ],
            [
                ("lean_body_mass", 45.3592, "kg", "Ana's Scale"),
                ("waist", 76.2, "cm", "Ana's Scale"),
                ("bmi", 22.5, "count", "Ana's Scale"),
                ("height", 152.4, "cm", "Ana's Scale"),
            ],
        )

    def test_glucose_with_molar_mass_keeps_its_value(self) -> None:
        # GIVEN a push with a shorter molar mass
        entry = {
            "name": "blood_glucose",
            "units": "mmol<180.16>/L",
            "data": [{"date": STEPS_DATE, "qty": 4.75}],
        }
        # WHEN the push is read
        _, records = self._read_body(json.dumps({"data": {"metrics": [entry]}}))
        # THEN the reading keeps its value in mmol/L
        self.assertEqual([r["values"] for r in records], [{"value": 4.75, "unit": "mmol/L"}])

    def test_other_json_is_unreadable(self) -> None:
        result, records = self._read_body('{"foo": 1}')

        self.assertEqual(
            result,
            {"status": "unreadable", "count": 0, "message": "Not a Health Auto Export payload."},
        )
        self.assertEqual(records, [])

    def test_bad_samples_are_skipped_and_counted(self) -> None:
        body = json.dumps(
            {
                "data": {
                    "metrics": [
                        {
                            "name": "step_count",
                            "units": "count",
                            "data": [
                                {"date": STEPS_DATE, "qty": "many"},
                                {"date": "yesterday", "qty": 10},
                                {"date": STEPS_DATE, "qty": 7, "source": "Ana's iPhone"},
                            ],
                        }
                    ]
                }
            }
        )

        result, records = self._read_body(body)

        self.assertEqual(
            result,
            {
                "status": "partial",
                "count": 1,
                "message": "Skipped 1 sample with a value that is not a number."
                " Skipped 1 sample with a time that TFS cannot read.",
            },
        )
        self.assertEqual(records[0]["values"]["value"], 7.0)


class HealthAutoExportContractTest(ConnectorContract, unittest.TestCase):
    module = "tfs.connectors.health_auto_export.connector"
    fixtures: ClassVar = [FIXTURE, WORKOUTS_FIXTURE]
