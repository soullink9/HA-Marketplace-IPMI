"""The decoders for what a BMC sends: sensor records and readings (sdr.py), event log entries (sel.py), FRU data
(fru.py) and the state tables (states.py), down to the edge cases the fake BMCs don't reach."""

import struct

import pytest

from custom_components.ipmi import fru, sdr, sel, states

TEMP = sdr.SensorRecord(
    record_id=1, owner=0x20, lun=0, number=0x10, name="CPU Temp", sensor_type=0x01, reading_type=0x01, unit="°C",
    numeric=True, readable_thresholds=0x3F,
)  # fmt: skip


def full_record(
    *,
    name: bytes = b"\xc4Temp",
    units: int = 0x00,
    base: int = 1,
    linearization: int = 0,
    m: int = 1,
    b: int = 0,
    exponents: int = 0,
    reading_type: int = 0x01,
    access: int = 0x08,
    readable: int = 0x3F,
) -> bytes:
    """A full sensor record (table 43-1) with the fields these tests vary."""
    body = bytes([0x20, 0x00, 0x30, 0x07, 0x01, 0x7F, access, 0x01, reading_type])
    body += bytes(4) + bytes([readable, readable])
    body += bytes([units, base, 0x00, linearization])
    body += bytes([m & 0xFF, (m >> 2) & 0xC0, b & 0xFF, (b >> 2) & 0xC0, 0, exponents])
    body += bytes(17) + name
    return struct.pack("<HBB", 7, 0x51, 0x01) + bytes([len(body)]) + body


def compact_record(share: int, modifier: int, name: bytes = b"\xc3DIM") -> bytes:
    """A compact sensor record (table 43-2) standing for `share` sensors."""
    body = bytes([0x20, 0x00, 0x40, 0x20, 0x01, 0x7F, 0x40, 0x0C, 0x6F]) + bytes(9)
    body += bytes([share, modifier, 0, 0, 0, 0, 0, 0]) + name
    return struct.pack("<HBB", 9, 0x51, 0x02) + bytes([len(body)]) + body


# --- strings ---------------------------------------------------------------------------------------------------
def test_id_strings() -> None:
    """8-bit text, 6-bit packed ASCII and BCD plus; a FRU length has 6 bits, an SDR one 5."""
    assert sdr.decode_id_string(0xC4, b"Fan1\x00") == "Fan1"
    packed = sdr.decode_id_string(0x83, bytes([0x29, 0xDC, 0xA6]))  # "IPMI" packed four characters in three bytes
    assert packed == "IPMI"
    assert sdr.decode_id_string(0x43, bytes([0x12, 0xB3, 0xCA])) == "12-3."
    assert sdr.decode_id_string(0xE1, b"x" * 40, fru=True) == "x" * 33
    assert sdr.decode_id_string(0xE1, b"x" * 40) == "x"


# --- sensor records --------------------------------------------------------------------------------------------
def test_parse_full_record() -> None:
    """Units, factors, the percentage bit, readable thresholds, and which records count as numeric."""
    (sensor,) = sdr.parse_record(full_record(m=2, b=-3, exponents=0x01 | 0xF0))
    assert (sensor.name, sensor.unit, sensor.m, sensor.b, sensor.b_exponent, sensor.r_exponent) == (
        "Temp", "°C", 2, -3, 1, -1
    )  # fmt: skip
    assert sensor.to_value(10) == pytest.approx((2 * 10 + -3 * 10) / 10)
    (percent,) = sdr.parse_record(full_record(units=0x01))
    assert percent.unit == "%"
    (fixed,) = sdr.parse_record(full_record(access=0x0C))
    assert fixed.readable_thresholds == 0, "fixed, unreadable thresholds"
    (none,) = sdr.parse_record(full_record(units=0xC0))
    assert not none.numeric and none.unit == "" and none.to_value(5) is None
    (discrete,) = sdr.parse_record(full_record(reading_type=0x6F, readable=0))
    assert not discrete.numeric, "an unsigned discrete sensor with no thresholds has no reading"


def test_parse_compact_record_sharing() -> None:
    """Record sharing: one compact record for several sensors, named with numbers or letters."""
    numbered = sdr.parse_record(compact_record(share=3, modifier=1))
    assert [sensor.name for sensor in numbered] == ["DIM1", "DIM2", "DIM3"]
    assert [sensor.number for sensor in numbered] == [0x40, 0x41, 0x42]
    lettered = sdr.parse_record(compact_record(share=0x12, modifier=0x80))
    assert [sensor.name for sensor in lettered] == ["DIMA", "DIMB"]
    assert [sensor.entity for sensor in lettered] == [(0x20, 0x01), (0x20, 0x02)], "entity instance counts up"


def test_parse_bad_records() -> None:
    """Records too short to read raise SdrError; records that aren't sensors are skipped."""
    for record in (b"\x01\x00", full_record()[:40], compact_record(1, 0)[:20]):
        with pytest.raises(sdr.SdrError):
            sdr.parse_record(record)
    assert sdr.parse_record(struct.pack("<HBB", 3, 0x51, 0x12) + b"\x10" + bytes(16)) == []


def test_conversions() -> None:
    """Signed formats and the linearization functions; a value a function can't take is no value."""
    ones = sdr.SensorRecord(**{**_fields(TEMP), "analog_format": sdr.ANALOG_ONES_COMPLEMENT})
    assert ones.to_value(0xFE) == -1
    twos = sdr.SensorRecord(**{**_fields(TEMP), "analog_format": sdr.ANALOG_TWOS_COMPLEMENT})
    assert twos.to_value(0xFE) == -2
    log = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 1})
    assert log.to_value(0) is None, "ln(0)"
    inverse = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 7})
    assert inverse.to_value(0) is None and inverse.to_value(4) == 0.25
    exp = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 4})
    assert exp.to_value(255) is not None
    huge = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 6, "m": 511})
    assert huge.to_value(255) is None, "too big to show"
    oem = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 0x71})
    assert oem.to_value(5) == 5, "OEM non-linear is shown as linear"


def _fields(record: sdr.SensorRecord) -> dict:
    return {name: getattr(record, name) for name in sdr.SensorRecord.__slots__}


# --- readings and thresholds -----------------------------------------------------------------------------------
def test_readings() -> None:
    """Threshold states (swapped for 1/x sensors), discrete states, unavailable readings, short replies."""
    reading = sdr.decode_reading(TEMP, bytes([96, 0x40, 0x18]))
    assert reading.value == 96 and reading.states == ("upper non-critical threshold", "upper critical threshold")
    assert reading.health == states.CRITICAL
    inverse = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 7})
    assert sdr.decode_reading(inverse, bytes([4, 0x40, 0x01])).states == ("upper non-critical threshold",)
    assert not sdr.decode_reading(TEMP, bytes([0, 0x60])).available, "reading unavailable"
    assert not sdr.decode_reading(TEMP, bytes([0, 0x00])).available, "scanning disabled"
    psu = sdr.SensorRecord(**{**_fields(TEMP), "sensor_type": 0x08, "reading_type": 0x6F, "numeric": False})
    supply = sdr.decode_reading(psu, bytes([0, 0x40, 0x03, 0x80]))
    assert supply.value is None and supply.states == ("Presence detected", "Power Supply Failure detected")
    with pytest.raises(sdr.SdrError):
        sdr.decode_reading(TEMP, b"\x00")


def test_thresholds() -> None:
    """Only the readable thresholds, in the sensor's unit; swapped for 1/x sensors; short replies raise."""
    assert sdr.decode_thresholds(TEMP, bytes([0x30, 1, 2, 3, 4, 90, 95])) == {
        "upper_critical": 90,
        "upper_non_recoverable": 95,
    }
    inverse = sdr.SensorRecord(**{**_fields(TEMP), "linearization": 7})
    assert sdr.decode_thresholds(inverse, bytes([0x01, 4, 0, 0, 0, 0, 0])) == {"upper_non_critical": 0.25}
    with pytest.raises(sdr.SdrError):
        sdr.decode_thresholds(TEMP, bytes(3))


# --- state tables ----------------------------------------------------------------------------------------------
def test_state_names() -> None:
    """Sensor types and states the tables don't name still get a readable name."""
    assert states.sensor_type_name(0x01) == "Temperature"
    assert states.sensor_type_name(0xC5) == "OEM (C5h)"
    assert states.sensor_type_name(0x60) == "Unknown (60h)"
    assert states.discrete_state(0x75, 0xC0, 2) == ("OEM state 2", states.OK)
    assert states.discrete_state(0x6F, 0xC0, 2) == ("State 2 asserted", states.OK)
    assert states.worst([]) == states.OK
    assert states.worst([states.WARNING, states.FAILED, states.CRITICAL]) == states.FAILED


# --- event log -------------------------------------------------------------------------------------------------
def event(record_type: int = 0x02, timestamp: int = 0x60000000, reading_type: int = 0x01, data1: int = 0x59) -> bytes:
    """A 16-byte event log entry from sensor 10h (a temperature sensor)."""
    return struct.pack("<HBI", 5, record_type, timestamp) + bytes(
        [0x20, 0x00, 0x04, 0x01, 0x10, reading_type, data1, 96, 95]
    )


def test_event_times() -> None:
    """The BMC's clock corrected to UTC; no time for entries logged before the clock was set."""
    assert sel.bmc_time(0x60000000, -3600) == "2021-01-14T07:25:36+00:00"
    assert sel.bmc_time(0x10000000, 0) is None
    assert sel.bmc_time(0xFFFFFFFF, 0) is None


def test_describe_events() -> None:
    """Threshold events with their reading, unknown sensors and offsets, deasserted events, OEM entries."""
    found = sel.describe_event(sel.SelRecord(5, 6, event()), [TEMP], 0)
    assert found["event"] == "Upper critical going high" and found["details"] == "reading 96 °C, threshold 95 °C"
    unknown = sel.describe_event(sel.SelRecord(5, 6, event(data1=0x0F)), [], 0)
    assert unknown["sensor"] == "Sensor 0x10" and unknown["event"] == "Threshold 15" and unknown["details"] is None
    cleared = sel.describe_event(sel.SelRecord(5, 6, event(reading_type=0x81)), [TEMP], 0)
    assert cleared["deasserted"] and cleared["severity"] == states.OK
    oem = sel.describe_event(sel.SelRecord(5, 6, event(record_type=0xC1)), [TEMP], 0)
    assert oem["event"] == "OEM record C1h" and oem["timestamp"] is not None
    oem_e0 = sel.describe_event(sel.SelRecord(5, 6, event(record_type=0xE0)), [TEMP], 0)
    assert oem_e0["timestamp"] is None and oem_e0["details"].startswith("00 00 00 60")
    with pytest.raises(ValueError):
        sel.describe_event(sel.SelRecord(5, 6, b"\x00" * 8), [], 0)


def test_find_sensor() -> None:
    """An event's sensor by owner and number, or by number alone when the owner doesn't match."""
    other = sdr.SensorRecord(**{**_fields(TEMP), "owner": 0x2C, "name": "Other"})
    assert sel.find_sensor([other, TEMP], 0x20, 0x10) is TEMP
    assert sel.find_sensor([other], 0x20, 0x10) is other
    assert sel.find_sensor([TEMP], 0x20, 0x11) is None


# --- FRU -------------------------------------------------------------------------------------------------------
def test_fru_header() -> None:
    """A FRU whose header checksum or version is wrong isn't read."""
    with pytest.raises(ValueError):
        fru.area_offsets(bytes([0x01, 0, 0, 1, 2, 0, 0, 0]))
    with pytest.raises(ValueError):
        fru.parse_fru(bytes(4))
