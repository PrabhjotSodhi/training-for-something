"""Read the samples, laps and sessions in a FIT activity file, following Garmin's published
FIT protocol (developer.garmin.com/fit/protocol) and the field numbers of its Global Profile.

`read_fit(data)` returns plain dicts in these units: `time` and `start` as UTC datetimes,
`lat` and `lon` in degrees, `altitude`, `distance` and `ascent` in m, `speed` in m/s,
`heart_rate` in bpm, `cadence` in cycles a minute, `power` in W, `vertical_oscillation`
in mm, `ground_contact` in ms, `stride_length` in m, and `elapsed` and `timer` in s. A field the
device left blank or never wrote is missing from the dict.
"""

import json
import struct
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

_EPOCH = datetime(1989, 12, 31, tzinfo=UTC)
_SEMICIRCLE = 2**31 / 180
_TIMESTAMP = 253

# Base type number: (struct code, invalid value).
_BASE_TYPES = {
    0: ("B", 0xFF),
    1: ("b", 0x7F),
    2: ("B", 0xFF),
    3: ("h", 0x7FFF),
    4: ("H", 0xFFFF),
    5: ("i", 0x7FFFFFFF),
    6: ("I", 0xFFFFFFFF),
    10: ("B", 0),
    11: ("H", 0),
    12: ("I", 0),
    14: ("q", 0x7FFFFFFFFFFFFFFF),
    15: ("Q", 0xFFFFFFFFFFFFFFFF),
    16: ("Q", 0),
}

# Global message number: {field number: (name, scale, offset)}, read as value / scale - offset.
_SESSION, _LAP, _RECORD = 18, 19, 20
_FIELDS = {
    _RECORD: {
        0: ("lat", _SEMICIRCLE, 0),
        1: ("lon", _SEMICIRCLE, 0),
        2: ("altitude", 5, 500),
        3: ("heart_rate", 1, 0),
        4: ("cadence", 1, 0),
        5: ("distance", 100, 0),
        6: ("speed", 1000, 0),
        7: ("power", 1, 0),
        39: ("vertical_oscillation", 10, 0),
        41: ("ground_contact", 10, 0),
        53: ("fractional_cadence", 128, 0),
        73: ("enhanced_speed", 1000, 0),
        78: ("enhanced_altitude", 5, 500),
        85: ("stride_length", 10_000, 0),
    },
    _LAP: {
        2: ("start", None, 0),
        7: ("elapsed", 1000, 0),
        8: ("timer", 1000, 0),
        9: ("distance", 100, 0),
        13: ("speed", 1000, 0),
        15: ("heart_rate", 1, 0),
        16: ("max_heart_rate", 1, 0),
        21: ("ascent", 1, 0),
    },
    _SESSION: {
        2: ("start", None, 0),
        5: ("sport", 1, 0),
        6: ("sub_sport", 1, 0),
        7: ("elapsed", 1000, 0),
        8: ("timer", 1000, 0),
        9: ("distance", 100, 0),
        11: ("kcal", 1, 0),
        16: ("heart_rate", 1, 0),
        17: ("max_heart_rate", 1, 0),
        22: ("ascent", 1, 0),
    },
}


_STREAMS = (
    "heart_rate",
    "speed",
    "altitude",
    "power",
    "cadence",
    "vertical_oscillation",
    "ground_contact",
    "stride_length",
    "lat",
    "lon",
)


class FitError(ValueError):
    """The bytes are not a whole, valid FIT file."""


@dataclass(frozen=True)
class Fit:
    records: list[dict]
    laps: list[dict]
    sessions: list[dict]


@dataclass(frozen=True)
class _Definition:
    message: int
    endian: str
    fields: list[tuple[int, int, int]]
    developer_size: int


def save_workout(folder: str, workout_id: str, summary: dict, fit: bytes | None) -> dict:
    """Save an app's workout summary and FIT file in one zip and return it as a fetched file.

    Both are named by the workout ID, because TFS renames raw files by their hash.
    """
    path = Path(folder) / f"workout-{workout_id}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{workout_id}.json", json.dumps(summary))
        if fit is not None:
            archive.writestr(f"{workout_id}.fit", fit)
    return {"path": str(path), "fmt": "workout", "ext": "zip"}


def open_workout(path: str) -> tuple[dict, dict[str, list]]:
    """Return the summary and streams of a zip that `save_workout` wrote."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        (summary,) = (name for name in names if name.endswith(".json"))
        fit = [archive.read(name) for name in names if name.endswith(".fit")]
        found = json.loads(archive.read(summary))
    return found, streams(read_fit(fit[0]).records) if fit else {}


def streams(records: list[dict]) -> dict[str, list]:
    """Return the timed records as the `streams` of a session record, leaving out empty metrics."""
    timed = [record for record in records if "time" in record]
    if not timed:
        return {}
    start = timed[0]["time"]
    found = {"time": [(record["time"] - start).total_seconds() for record in timed]}
    for name in _STREAMS:
        data = [record.get(name) for record in timed]
        if any(value is not None for value in data):
            found[name] = data
    return found


def read_fit(data: bytes) -> Fit:
    """Return every record, lap and session message in `data`, which may hold chained FIT files."""
    found = Fit([], [], [])
    position = 0
    while position < len(data):
        position = _read_file(data, position, found)
    if not position:
        raise FitError("the file is empty")
    return found


def _read_file(data: bytes, start: int, found: Fit) -> int:
    if len(data) - start < 12 or data[start + 8 : start + 12] != b".FIT":
        raise FitError("the file has no FIT header")
    header_size = data[start]
    end = start + header_size + struct.unpack_from("<I", data, start + 4)[0]
    if header_size < 12 or end + 2 > len(data):
        raise FitError("the file is shorter than its header says")
    if _crc(data[start:end]) != struct.unpack_from("<H", data, end)[0]:
        raise FitError("the file's checksum does not match, so it is damaged")
    try:
        _read_records(data, start + header_size, end, found)
    except (struct.error, IndexError, OverflowError) as error:
        raise FitError(
            "a message runs past the end of the file or holds an impossible time"
        ) from error
    return end + 2


def _read_records(data: bytes, position: int, end: int, found: Fit) -> None:
    definitions: dict[int, _Definition] = {}
    last_time: int | None = None
    while position < end:
        header = data[position]
        position += 1
        if header & 0x80:
            # A compressed timestamp header holds 5 bits of time since the last full timestamp.
            if last_time is None:
                raise FitError("a compressed timestamp comes before any full timestamp")
            offset = header & 0x1F
            last_time = (last_time & ~0x1F) + offset + (0x20 if offset < last_time & 0x1F else 0)
            local, time = (header >> 5) & 0x03, last_time
        elif header & 0x40:
            position = _read_definition(data, position, header, definitions)
            local = None
        else:
            local, time = header & 0x0F, None
        if local is not None:
            definition = definitions.get(local)
            if definition is None:
                raise FitError("a data message comes before its definition")
            values, position = _read_values(data, position, definition)
            time = values.pop(_TIMESTAMP, time)
            if time is not None:
                last_time = time
            _keep(definition.message, values, time, found)
        if position > end:
            raise FitError("a message runs past the end of the file")


def _read_definition(data: bytes, position: int, header: int, definitions: dict) -> int:
    endian = ">" if data[position + 1] == 1 else "<"
    message = struct.unpack_from(endian + "H", data, position + 2)[0]
    count = data[position + 4]
    position += 5
    fields = [tuple(data[position + 3 * i : position + 3 * i + 3]) for i in range(count)]
    position += 3 * count
    developer_size = 0
    if header & 0x20:
        developer_count = data[position]
        developer_size = sum(data[position + 2 + 3 * i] for i in range(developer_count))
        position += 1 + 3 * developer_count
    definitions[header & 0x0F] = _Definition(message, endian, fields, developer_size)
    return position


def _read_values(
    data: bytes, position: int, definition: _Definition
) -> tuple[dict[int, int | float], int]:
    wanted = _FIELDS.get(definition.message, {})
    values: dict[int, int | float] = {}
    for number, size, base in definition.fields:
        raw = data[position : position + size]
        position += size
        if number != _TIMESTAMP and number not in wanted:
            continue
        code, invalid = _BASE_TYPES.get(base & 0x1F, (None, None))
        # Arrays and unknown base types hold nothing TFS reads.
        if code is None or struct.calcsize(code) != size:
            continue
        value = struct.unpack(definition.endian + code, raw)[0]
        if value != invalid:
            values[number] = value
    return values, position + definition.developer_size


def _keep(message: int, values: dict[int, int | float], time: int | None, found: Fit) -> None:
    fields = _FIELDS.get(message)
    if fields is None:
        return
    item = {}
    for number, raw in values.items():
        name, scale, offset = fields[number]
        if scale is None:
            item[name] = _datetime(raw)
        else:
            item[name] = raw if scale == 1 else raw / scale - offset
    if time is not None:
        item["time"] = _datetime(time)
    if message == _RECORD:
        _merge_record(item)
        found.records.append(item)
    else:
        (found.laps if message == _LAP else found.sessions).append(item)


def _merge_record(item: dict) -> None:
    # Speed and altitude also come in wider "enhanced" fields, which win when present.
    for name in ("speed", "altitude"):
        enhanced = item.pop(f"enhanced_{name}", None)
        if enhanced is not None:
            item[name] = enhanced
    fraction = item.pop("fractional_cadence", None)
    if fraction is not None and "cadence" in item:
        item["cadence"] += fraction


def _datetime(seconds: int) -> datetime:
    return _EPOCH + timedelta(seconds=seconds)


_CRC_TABLE = (
    0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
    0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400,
)  # fmt: skip


def _crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        for nibble in (byte & 0x0F, byte >> 4):
            crc = (crc >> 4) ^ _CRC_TABLE[crc & 0x0F] ^ _CRC_TABLE[nibble]
    return crc
