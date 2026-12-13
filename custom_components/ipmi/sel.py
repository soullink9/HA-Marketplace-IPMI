"""System Event Log (SEL) entries (IPMI 2.0 section 32), decoded into what Home Assistant shows."""

from dataclasses import dataclass
from datetime import UTC, datetime
import struct
from typing import Any, Final

from .sdr import READING_TYPE_THRESHOLD, SensorRecord
from .states import OK, THRESHOLD_EVENTS, discrete_state, sensor_type_name

RECORD_SYSTEM_EVENT: Final = 0x02
# Timestamps below this are seconds since the BMC started, not since 1970 (section 37.1): no date to show
PRE_INIT_TIMESTAMP: Final = 0x20000000
UNSPECIFIED_TIMESTAMP: Final = 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class SelRecord:
    """One raw event log entry: its ID, the ID of the entry after it, and its 16 bytes."""

    record_id: int
    next_id: int
    data: bytes


def bmc_time(timestamp: int, clock_offset: float) -> str | None:
    """A BMC timestamp as ISO 8601 UTC, corrected by how far the BMC's clock is off (`clock_offset` seconds)."""
    if timestamp < PRE_INIT_TIMESTAMP or timestamp == UNSPECIFIED_TIMESTAMP:
        return None
    return datetime.fromtimestamp(timestamp + clock_offset, UTC).replace(microsecond=0).isoformat()


def find_sensor(sensors: list[SensorRecord], owner: int, number: int) -> SensorRecord | None:
    """The sensor an event came from: matched on its owner and number, or on the number alone."""
    by_number = [sensor for sensor in sensors if sensor.number == number]
    for sensor in by_number:
        if sensor.owner == owner:
            return sensor
    return by_number[0] if by_number else None


def describe_event(record: SelRecord, sensors: list[SensorRecord], clock_offset: float) -> dict[str, Any]:
    """One event log entry as the plain fields Home Assistant shows (and the event entity fires with)."""
    data = record.data
    if len(data) < 16:
        raise ValueError(f"a {len(data)}-byte event log entry")
    record_type = data[2]
    if record_type != RECORD_SYSTEM_EVENT:
        # OEM entries: C0h-DFh carry a timestamp and the maker's IANA number, E0h-FFh only maker data
        timestamp = struct.unpack_from("<I", data, 3)[0] if record_type < 0xE0 else UNSPECIFIED_TIMESTAMP
        return {
            "record_id": record.record_id,
            "timestamp": bmc_time(timestamp, clock_offset),
            "sensor": None,
            "sensor_type": None,
            "event": f"OEM record {record_type:02X}h",
            "details": data[3:].hex(" ") if record_type >= 0xE0 else data[7:].hex(" "),
            "deasserted": False,
            "severity": OK,
        }

    timestamp = struct.unpack_from("<I", data, 3)[0]
    owner, sensor_type, number = data[7], data[10], data[11]
    deasserted = bool(data[12] & 0x80)
    reading_type = data[12] & 0x7F
    data1, data2, data3 = data[13], data[14], data[15]
    offset = data1 & 0x0F
    sensor = find_sensor(sensors, owner, number)
    details: str | None = None
    if reading_type == READING_TYPE_THRESHOLD:
        text, severity = THRESHOLD_EVENTS[offset] if offset < len(THRESHOLD_EVENTS) else (f"Threshold {offset}", OK)
        details = _threshold_details(sensor, data1, data2, data3)
    else:
        text, severity = discrete_state(reading_type, sensor_type, offset)
    if deasserted:
        severity = OK  # leaving a state is good news (or at least not new bad news)
    return {
        "record_id": record.record_id,
        "timestamp": bmc_time(timestamp, clock_offset),
        "sensor": sensor.name if sensor else f"Sensor {number:#04x}",
        "sensor_type": sensor_type_name(sensor_type),
        "event": text,
        "details": details,
        "deasserted": deasserted,
        "severity": severity,
    }


def _threshold_details(sensor: SensorRecord | None, data1: int, data2: int, data3: int) -> str | None:
    """A threshold event's reading and threshold, when the entry carries them ("reading 96 °C, threshold 95 °C")."""
    if sensor is None or not sensor.numeric:
        return None
    parts = []
    for flag, raw, label in ((data1 >> 6, data2, "reading"), ((data1 >> 4) & 0b11, data3, "threshold")):
        if flag == 0b01:
            value = sensor.to_value(raw)
            if value is not None:
                parts.append(f"{label} {round(value, 3):g} {sensor.unit}".rstrip())
    return ", ".join(parts) or None
