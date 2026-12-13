"""The BMC's sensor data records (SDR) and what Get Sensor Reading returns for each sensor.

A full sensor record (type 01h, table 43-1) says how to turn the raw reading byte into a value in the sensor's unit:

    value = L[(M * raw + B * 10^Bexp) * 10^Rexp]

where L is the linearization function. A compact sensor record (type 02h, table 43-2) has no conversion: those
sensors report states only. Every other record type (event-only sensors, FRU and controller locators, OEM records) has
no reading and is skipped.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
import math
import struct
from typing import Final

from .states import OK, THRESHOLD_STATES, UNITS, discrete_state, sensor_type_name, worst

RECORD_FULL: Final = 0x01
RECORD_COMPACT: Final = 0x02
READING_TYPE_THRESHOLD: Final = 0x01
ANALOG_UNSIGNED: Final = 0
ANALOG_ONES_COMPLEMENT: Final = 1
ANALOG_TWOS_COMPLEMENT: Final = 2
ANALOG_NONE: Final = 3
LINEARIZATION_INVERSE: Final = 7  # 1/x: "upper" and "lower" swap places

# Get Sensor Thresholds' order (table 35-9): bit n of the mask says whether threshold n is readable
THRESHOLD_NAMES: Final = (
    "lower_non_critical",
    "lower_critical",
    "lower_non_recoverable",
    "upper_non_critical",
    "upper_critical",
    "upper_non_recoverable",
)

_LINEARIZATIONS: Final[dict[int, Callable[[float], float]]] = {
    0: lambda x: x,
    1: math.log,
    2: math.log10,
    3: math.log2,
    4: math.exp,
    5: lambda x: 10**x,
    6: lambda x: 2**x,
    7: lambda x: 1 / x,
    8: lambda x: x**2,
    9: lambda x: x**3,
    10: math.sqrt,
    11: lambda x: math.copysign(abs(x) ** (1 / 3), x),
}


class SdrError(ValueError):
    """A record that isn't shaped as the specification says."""


def _signed(value: int, bits: int) -> int:
    """`value` read as a two's complement number of `bits` bits."""
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def decode_id_string(type_length: int, data: bytes, *, fru: bool = False) -> str:
    """An SDR or FRU type/length-prefixed string (section 43.15, and the FRU specification's section 13).

    The top two bits are the type (01b BCD plus, 10b 6-bit packed ASCII, 11b 8-bit text; 00b is Unicode in an SDR and
    binary in a FRU, read as text either way), the rest the length: 5 bits in an SDR, 6 in a FRU.
    """
    length = type_length & (0x3F if fru else 0x1F)
    text = bytes(data[:length])
    kind = type_length >> 6
    if kind == 0b10:  # 6-bit packed ASCII
        return unpack_6bit_ascii(text)
    if kind == 0b01:  # BCD plus
        return decode_bcd_plus(text)
    return text.decode("latin-1").replace("\x00", "").strip()


def unpack_6bit_ascii(data: bytes) -> str:
    """6-bit packed ASCII (section 43.15): four characters in every three bytes, from 0x20 (space) up."""
    bits = int.from_bytes(data, "little")
    count = len(data) * 8 // 6
    return "".join(chr(0x20 + ((bits >> (6 * index)) & 0x3F)) for index in range(count)).strip()


def decode_bcd_plus(data: bytes) -> str:
    """BCD plus (section 43.15): two characters a byte, 0-9, space, dash and dot."""
    characters = "0123456789 -.???"
    return "".join(characters[byte >> 4] + characters[byte & 0x0F] for byte in data).strip()


@dataclass(frozen=True, slots=True)
class SensorRecord:
    """One sensor, from a full or compact sensor record."""

    record_id: int
    owner: int  # the controller that owns the sensor (0x20 for the BMC itself)
    lun: int
    number: int
    name: str
    sensor_type: int  # table 42-3
    reading_type: int  # event/reading type: 01h threshold, 02h-0Ch generic discrete, 6Fh sensor-specific
    unit: str  # "" when the record gives none
    numeric: bool  # whether the reading byte is a number (else only the state bits mean something)
    readable_thresholds: int = 0  # mask of THRESHOLD_NAMES the BMC can report
    analog_format: int = ANALOG_NONE
    linearization: int = 0
    m: int = 1
    b: int = 0
    b_exponent: int = 0
    r_exponent: int = 0
    entity: tuple[int, int] = (0, 0)  # (entity ID, instance), table 43-13

    @property
    def type_name(self) -> str:
        """The sensor type as a name ("Temperature", "Power Supply"...)."""
        return sensor_type_name(self.sensor_type)

    def to_value(self, raw: int) -> float | None:
        """A raw reading or threshold byte in the sensor's unit; None if it can't be converted."""
        if not self.numeric:
            return None
        if self.analog_format == ANALOG_TWOS_COMPLEMENT:
            raw = _signed(raw, 8)
        elif self.analog_format == ANALOG_ONES_COMPLEMENT:
            raw = raw - 0xFF if raw & 0x80 else raw
        value = (self.m * raw + self.b * 10.0**self.b_exponent) * 10.0**self.r_exponent
        # OEM non-linear sensors (70h-7Fh) need per-reading factors no BMC this targets uses: shown as linear
        function = _LINEARIZATIONS.get(self.linearization, _LINEARIZATIONS[0])
        try:
            result = float(function(value))
        except ValueError, ZeroDivisionError, OverflowError:
            return None
        return result if math.isfinite(result) else None


def parse_record(record: bytes) -> list[SensorRecord]:
    """The sensors in one SDR record (a compact record can stand for several); [] for records with no reading."""
    if len(record) < 5:
        raise SdrError(f"a {len(record)}-byte record")
    record_id, record_type = struct.unpack_from("<H", record)[0], record[3]
    if record_type == RECORD_FULL:
        return [_parse_full(record_id, record)]
    if record_type == RECORD_COMPACT:
        return _parse_compact(record_id, record)
    return []


def _parse_full(record_id: int, record: bytes) -> SensorRecord:
    """A full sensor record (table 43-1)."""
    if len(record) < 48:
        raise SdrError(f"a {len(record)}-byte full sensor record")
    units = record[20]
    analog_format = units >> 6
    reading_type = record[13]
    readable = record[18] & 0x3F if reading_type == READING_TYPE_THRESHOLD else 0
    if (record[11] >> 2) & 0b11 in (0b00, 0b11):  # threshold access: none, or fixed and unreadable
        readable = 0
    numeric = analog_format != ANALOG_NONE and (
        analog_format != ANALOG_UNSIGNED or reading_type == READING_TYPE_THRESHOLD or bool(readable)
    )
    m = _signed(record[24] | ((record[25] & 0xC0) << 2), 10)
    b = _signed(record[26] | ((record[27] & 0xC0) << 2), 10)
    return SensorRecord(
        record_id=record_id,
        owner=record[5],
        lun=record[6] & 0x03,
        number=record[7],
        name=decode_id_string(record[47], record[48:]),
        sensor_type=record[12],
        reading_type=reading_type,
        unit=_unit(units, record[21]) if numeric else "",
        numeric=numeric,
        readable_thresholds=readable,
        analog_format=analog_format,
        linearization=record[23] & 0x7F,
        m=m,
        b=b,
        b_exponent=_signed(record[29] & 0x0F, 4),
        r_exponent=_signed(record[29] >> 4, 4),
        entity=(record[8], record[9]),
    )


def _parse_compact(record_id: int, record: bytes) -> list[SensorRecord]:
    """A compact sensor record (table 43-2); with record sharing it stands for several sensors."""
    if len(record) < 32:
        raise SdrError(f"a {len(record)}-byte compact sensor record")
    name = decode_id_string(record[31], record[32:])
    share_count = max(1, record[23] & 0x0F)
    alpha = (record[23] >> 4) & 0b11 == 0b01
    modifier_offset = record[24] & 0x7F
    sensors = []
    for index in range(share_count):
        sensor_name = name
        if share_count > 1:
            position = modifier_offset + index
            sensor_name += chr(ord("A") + position) if alpha else str(position)
        sensors.append(
            SensorRecord(
                record_id=record_id,
                owner=record[5],
                lun=record[6] & 0x03,
                number=record[7] + index,
                name=sensor_name,
                sensor_type=record[12],
                reading_type=record[13],
                unit="",
                numeric=False,
                entity=(record[8], record[9] + (index if record[24] & 0x80 else 0)),
            )
        )
    return sensors


def _unit(units1: int, base: int) -> str:
    """A full record's unit: the base unit, or % when the percentage bit is set."""
    if units1 & 0x01:
        return "%"
    return UNITS.get(base, "")


@dataclass(frozen=True, slots=True)
class SensorReading:
    """One sensor, as last read."""

    name: str
    sensor_type: str
    unit: str
    numeric: bool
    value: float | None  # None for a state sensor, or a numeric one with no reading right now
    states: tuple[str, ...]
    health: str
    available: bool
    thresholds: dict[str, float] = field(default_factory=dict)


def decode_reading(sensor: SensorRecord, data: bytes) -> SensorReading:
    """Decode Get Sensor Reading (section 35.14) for `sensor`.

    Byte 1 is the reading, byte 2 its flags (bit 6: scanning enabled, bit 5: reading unavailable), bytes 3-4 the
    states (threshold comparisons, or the discrete state bits 0-14).
    """
    if len(data) < 2:
        raise SdrError(f"a {len(data)}-byte sensor reading")
    unavailable = bool(data[1] & 0x20) or not data[1] & 0x40
    if unavailable:
        return SensorReading(sensor.name, sensor.type_name, sensor.unit, sensor.numeric, None, (), OK, False)
    value = sensor.to_value(data[0]) if sensor.numeric else None
    bits = (data[2] if len(data) > 2 else 0) | ((data[3] & 0x7F) << 8 if len(data) > 3 else 0)
    states: list[str] = []
    healths: list[str] = []
    if sensor.reading_type == READING_TYPE_THRESHOLD:
        names = list(THRESHOLD_STATES)
        if sensor.linearization == LINEARIZATION_INVERSE:  # 1/x: a high raw byte is a low value
            names = names[3:] + names[:3]
        for bit, (text, health) in enumerate(names):
            if bits & (1 << bit):
                states.append(text)
                healths.append(health)
    else:
        for offset in range(15):
            if bits & (1 << offset):
                text, health = discrete_state(sensor.reading_type, sensor.sensor_type, offset)
                states.append(text)
                healths.append(health)
    return SensorReading(
        name=sensor.name,
        sensor_type=sensor.type_name,
        unit=sensor.unit,
        numeric=sensor.numeric,
        value=None if value is None else round(value, 3),
        states=tuple(states),
        health=worst(healths),
        available=True,
    )


def decode_thresholds(sensor: SensorRecord, data: bytes) -> dict[str, float]:
    """Decode Get Sensor Thresholds (section 35.9): a mask of the readable thresholds, then one raw byte each."""
    if len(data) < 7:
        raise SdrError(f"a {len(data)}-byte threshold reply")
    names = list(THRESHOLD_NAMES)
    if sensor.linearization == LINEARIZATION_INVERSE:
        names = names[3:] + names[:3]
    limits: dict[str, float] = {}
    for bit, name in enumerate(names):
        if data[0] & (1 << bit):
            value = sensor.to_value(data[1 + bit])
            if value is not None:
                limits[name] = round(value, 3)
    return limits
