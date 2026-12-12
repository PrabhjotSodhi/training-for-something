import contextlib
import struct
import unittest
from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from tfs.connectors.core.fit import FitError, _crc, read_fit, streams

# FIT counts seconds from 1989-12-31. 1_000_000_000 of them is 2021-09-08T01:46:40Z.
START = 1_000_000_000
START_TIME = datetime(2021, 9, 8, 1, 46, 40, tzinfo=UTC)
UINT8, UINT16, SINT32, UINT32 = 0x02, 0x84, 0x85, 0x86


def definition(local, message, fields, endian="<", developer=()):
    header = 0x40 | local | (0x20 if developer else 0)
    body = struct.pack(endian + "BBHB", 0, endian == ">", message, len(fields))
    body += b"".join(bytes(field) for field in fields)
    if developer:
        body += bytes([len(developer)]) + b"".join(bytes(field) for field in developer)
    return bytes([header]) + body


def data(local, fmt, *values, endian="<", extra=b""):
    return bytes([local]) + struct.pack(endian + fmt, *values) + extra


def fit_file(*records):
    body = b"".join(records)
    header = struct.pack("<BBHI4sH", 14, 0x20, 2100, len(body), b".FIT", 0)
    whole = header + body
    return whole + struct.pack("<H", _crc(whole))


class ReadFitTest(unittest.TestCase):
    def test_record_fields_use_profile_units(self):
        fields = [
            (253, 4, UINT32),
            (0, 4, SINT32),
            (1, 4, SINT32),
            (2, 2, UINT16),
            (3, 1, UINT8),
            (4, 1, UINT8),
            (6, 2, UINT16),
            (7, 2, UINT16),
            (85, 2, UINT16),
        ]
        file = fit_file(
            definition(0, 20, fields),
            data(0, "IiiHBBHHH", START, 2**30, -(2**29), 2700, 150, 85, 3250, 260, 11503),
        )

        record = read_fit(file).records[0]

        self.assertEqual(
            record,
            {
                "time": START_TIME,
                "lat": 90.0,
                "lon": -45.0,
                "altitude": 40.0,
                "heart_rate": 150,
                "cadence": 85,
                "speed": 3.25,
                "power": 260,
                "stride_length": 1.1503,
            },
        )

    def test_enhanced_fields_and_fractional_cadence_win(self):
        fields = [(6, 2, UINT16), (73, 4, UINT32), (78, 4, UINT32), (4, 1, UINT8), (53, 1, UINT8)]
        file = fit_file(definition(0, 20, fields), data(0, "HIIBB", 3000, 3250, 2700, 85, 64))

        self.assertEqual(
            read_fit(file).records, [{"speed": 3.25, "altitude": 40.0, "cadence": 85.5}]
        )

    def test_blank_fields_are_left_out(self):
        fields = [(3, 1, UINT8), (7, 2, UINT16), (0, 4, SINT32)]
        file = fit_file(definition(0, 20, fields), data(0, "BHi", 0xFF, 0xFFFF, 0x7FFFFFFF))

        self.assertEqual(read_fit(file).records, [{}])

    def test_compressed_timestamps_roll_over_every_32_seconds(self):
        # The protocol's own example: 0x..3B, then offsets 0x1B, 0x1D and 0x02 give 0x..3B, 0x..3D, 0x..42.
        base = START & ~0xFF | 0x3B
        file = fit_file(
            definition(0, 20, [(253, 4, UINT32), (3, 1, UINT8)]),
            data(0, "IB", base, 120),
            definition(1, 20, [(3, 1, UINT8)]),
            bytes([0x80 | 1 << 5 | 0x1B, 121]),
            bytes([0x80 | 1 << 5 | 0x1D, 122]),
            bytes([0x80 | 1 << 5 | 0x02, 123]),
        )

        times = [record["time"] for record in read_fit(file).records]

        self.assertEqual([int((t - times[0]).total_seconds()) for t in times], [0, 0, 2, 7])

    def test_big_endian_and_developer_fields(self):
        fields = [(253, 4, UINT32), (3, 1, UINT8)]
        file = fit_file(
            definition(2, 20, fields, endian=">", developer=[(0, 3, 0)]),
            data(2, "IB", START, 140, endian=">", extra=b"\x01\x02\x03"),
            data(2, "IB", START + 1, 141, endian=">", extra=b"\x04\x05\x06"),
        )

        records = read_fit(file).records

        self.assertEqual([r["heart_rate"] for r in records], [140, 141])

    def test_laps_and_sessions(self):
        lap = [(253, 4, UINT32), (2, 4, UINT32), (8, 4, UINT32), (9, 4, UINT32), (15, 1, UINT8)]
        session = [(5, 1, 0x00), (7, 4, UINT32), (9, 4, UINT32), (11, 2, UINT16)]
        file = fit_file(
            definition(0, 19, lap),
            data(0, "IIIIB", START + 330, START, 330_500, 100_000, 151),
            definition(1, 18, session),
            data(1, "BIIH", 1, 3_600_000, 1_100_000, 720),
        )

        found = read_fit(file)

        self.assertEqual(
            found.laps,
            [
                {
                    "time": datetime(2021, 9, 8, 1, 52, 10, tzinfo=UTC),
                    "start": START_TIME,
                    "timer": 330.5,
                    "distance": 1000.0,
                    "heart_rate": 151,
                }
            ],
        )
        self.assertEqual(
            found.sessions, [{"sport": 1, "elapsed": 3600.0, "distance": 11000.0, "kcal": 720}]
        )

    def test_chained_files_are_read_in_order(self):
        one = fit_file(definition(0, 20, [(3, 1, UINT8)]), data(0, "B", 140))
        two = fit_file(definition(0, 20, [(3, 1, UINT8)]), data(0, "B", 150))

        self.assertEqual(read_fit(one + two).records, [{"heart_rate": 140}, {"heart_rate": 150}])

    def test_damaged_files_raise(self):
        good = fit_file(definition(0, 20, [(3, 1, UINT8)]), data(0, "B", 140))
        cases = {
            "empty": b"",
            "not fit": b"<?xml version='1.0'?><gpx/>",
            "bad checksum": good[:-1] + bytes([good[-1] ^ 1]),
            "cut short": good[:-5],
            "data before definition": fit_file(data(0, "B", 140)),
            "compressed time first": fit_file(
                definition(0, 20, [(3, 1, UINT8)]), bytes([0x80, 140])
            ),
            "float timestamp": fit_file(
                definition(0, 20, [(253, 4, 0x88)]), data(0, "f", 1e9), bytes([0x80])
            ),
            "field past the end": fit_file(definition(0, 20, [(5, 4, UINT32)]), b"\x00\x01"),
        }
        for name, file in cases.items():
            with self.subTest(name), self.assertRaises(FitError):
                read_fit(file)

    def test_streams_count_seconds_from_the_first_reading_and_skip_empty_metrics(self):
        start = datetime(2026, 10, 25, 18, 5, tzinfo=UTC)
        records = [
            {"time": start, "heart_rate": 120},
            {"heart_rate": 121},
            {"time": start + timedelta(seconds=3), "heart_rate": None, "power": None},
        ]

        self.assertEqual(streams(records), {"time": [0.0, 3.0], "heart_rate": [120, None]})
        self.assertEqual(streams([]), {})

    def test_checksum_matches_the_crc16_check_value(self):
        self.assertEqual(_crc(b"123456789"), 0xBB3D)

    @given(st.binary(max_size=200))
    def test_any_bytes_return_or_raise_fit_error(self, raw):
        for file in (raw, fit_file(raw)):
            with contextlib.suppress(FitError):
                read_fit(file)
