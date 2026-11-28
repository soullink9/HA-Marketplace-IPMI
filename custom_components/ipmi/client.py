"""Talks to one BMC over IPMI 2.0 on the network (RMCP+, what ipmitool calls "lanplus"), using pyghmi.

Everything here blocks: pyghmi does its own network I/O and waits for each reply, so Home Assistant calls these
methods in its executor (hass.async_add_executor_job), never in the event loop. A lock keeps the calls to one BMC
one at a time, because a pyghmi session carries one request and reply at a time.

Most of what's read uses the standard IPMI commands directly (Get Chassis Status, Get SEL Info...), with pyghmi
for the session, the sensor data records (SDR) and decoding the event log. The commands are in const.py with the
section of the IPMI 2.0 specification they come from.

ASRock Rack boards also get fan control through ASRock's own (OEM) commands; see docs/ASRock-Rack.md.
"""

from dataclasses import dataclass, field
import re
import struct
import threading
import time
from typing import Any
import uuid

from pyghmi import constants as pyghmi_constants, exceptions as pyghmi_exceptions
from pyghmi.ipmi import command as ipmi_command, fru as ipmi_fru

from .const import (
    ASROCK_FAN_SLOTS,
    ASROCK_GET_FAN_MODE,
    ASROCK_GET_LIVE_DUTY,
    ASROCK_MANUFACTURER_ID,
    ASROCK_MIN_DUTY,
    ASROCK_MODE_AUTO,
    ASROCK_MODE_MANUAL,
    ASROCK_SCALE_PERCENT,
    ASROCK_SCALE_X570,
    ASROCK_SET_FAN_DUTY,
    ASROCK_SET_FAN_MODE,
    ASROCK_WRITE_DELAY,
    ASROCK_X570_MAX_STEP,
    ASROCK_X570_RAW_MAX,
    ASROCK_X570_RAW_MIN,
    BOOT_DEVICE_NAMES,
    BOOT_DEVICES,
    CHASSIS_POWER_CYCLE,
    CMD_CHASSIS_CONTROL,
    CMD_CHASSIS_IDENTIFY,
    CMD_CLEAR_SEL,
    CMD_COLD_RESET,
    CMD_DCMI_GET_POWER_READING,
    CMD_GET_CHASSIS_STATUS,
    CMD_GET_DEVICE_ID,
    CMD_GET_POH_COUNTER,
    CMD_GET_SEL_INFO,
    CMD_GET_SENSOR_READING,
    CMD_GET_SENSOR_THRESHOLDS,
    CMD_GET_SYSTEM_GUID,
    CMD_GET_SYSTEM_INFO,
    CMD_RESERVE_SEL,
    CMD_SET_POWER_RESTORE_POLICY,
    DCMI_GROUP,
    FAN_SENSOR_PATTERN,
    IDENTIFY_STATES,
    LOGGER,
    NETFN_APP,
    NETFN_ASROCK,
    NETFN_CHASSIS,
    NETFN_DCMI,
    NETFN_SENSOR,
    NETFN_STORAGE,
    NO_ANSWER_CODE,
    RESTORE_POLICIES,
    SEL_KEEP,
    THRESHOLD_NAMES,
)

# What pyghmi says when the BMC turns the login down because of the user name, password or the user's rights
# (RAKP status codes, IPMI 2.0 table 13-15, and pyghmi's own message for a wrong password).
AUTH_ERRORS = (
    "unauthorized name",
    "incorrect password",
    "invalid role",
    "unauthorized role",
    "invalid username length",
    "insufficient privilege",
)
# Completion codes that mean "this BMC doesn't do that" rather than "something went wrong" (IPMI 2.0 table 5-2):
# invalid command, command not supported for this LUN, parameter not supported, data not present, and
# "destination unavailable" which some BMCs return for a command they don't have.
UNSUPPORTED_CODES = {0xC1, 0xC2, 0x80, 0xCB, 0xD3}
COMPLETION_UNSPECIFIED = 0xFF
# What pyghmi raises when a reply isn't shaped the way it expects (it decodes with struct and asserts)
MALFORMED = (struct.error, AssertionError, IndexError, KeyError, TypeError, ValueError)

# pyghmi's health bits, worst first
_HEALTH_ORDER = (
    (pyghmi_constants.Health.Failed, "failed"),
    (pyghmi_constants.Health.Critical, "critical"),
    (pyghmi_constants.Health.Warning, "warning"),
)


class IpmiError(Exception):
    """The BMC couldn't be reached, or it refused or failed a command."""

    def __init__(self, message: str, code: int = 0) -> None:
        """Keep the IPMI completion code (0 when the BMC didn't answer at all)."""
        super().__init__(message)
        self.code = code


class IpmiAuthError(IpmiError):
    """The BMC refused the user name or password, or the user may not do this."""


class IpmiUnsupportedError(IpmiError):
    """The BMC answered that it doesn't support the command."""


def health_name(bits: int) -> str:
    """pyghmi's health bit mask as one word: ok, warning, critical or failed."""
    for bit, name in _HEALTH_ORDER:
        if bits & bit:
            return name
    return "ok"


@dataclass(frozen=True, slots=True)
class Reading:
    """One sensor from the BMC's sensor data records, as last read."""

    name: str
    sensor_type: str  # IPMI sensor type: Temperature, Voltage, Fan, Power Supply, Physical Security...
    unit: str  # pyghmi's unit text: "°C", "V", "RPM", "W", "A", "%" or "" for a state sensor
    value: float | None  # None for a state (discrete) sensor, or a numeric one with no reading right now
    states: tuple[str, ...]  # asserted states, e.g. ("Presence detected",) or ("Upper critical threshold",)
    health: str  # ok, warning, critical or failed
    available: bool  # False when the BMC has no reading, e.g. most sensors while the server is off
    # The limits the BMC checks the reading against (THRESHOLD_NAMES), for a sensor that has them
    thresholds: dict[str, float] = field(default_factory=dict)

    @property
    def kind(self) -> str | None:
        """'numeric', 'discrete', or None when that can't be told yet (no reading and no unit)."""
        if self.value is not None or (not self.available and self.unit):
            return "numeric"
        if self.available:
            return "discrete"
        return None


@dataclass(slots=True)
class ChassisStatus:
    """Get Chassis Status (IPMI 2.0 section 28.2)."""

    power_on: bool
    restore_policy: str | None  # always_off, previous, always_on, or None if the BMC doesn't say
    power_overload: bool
    power_interlock: bool
    main_power_fault: bool
    power_control_fault: bool
    last_power_event: list[str]
    intrusion: bool
    front_panel_lockout: bool
    drive_fault: bool
    cooling_fault: bool
    identify: str | None  # off, temporary, on, or None when the BMC doesn't report it


@dataclass(slots=True)
class SelState:
    """The System Event Log: how full it is and its newest entries."""

    entries: int
    free_bytes: int
    last_added: int | None  # BMC timestamp of the newest entry (seconds); None if never
    events: list[dict[str, Any]] = field(default_factory=list)  # newest last, at most SEL_KEEP
    new_events: list[dict[str, Any]] = field(default_factory=list)  # added since the previous read


@dataclass(slots=True)
class FanState:
    """ASRock Rack fan control: what each fan header is doing."""

    scale: str  # how the BMC encodes duty: ASROCK_SCALE_PERCENT or ASROCK_SCALE_X570
    headers: tuple[int, ...]  # fan headers that have a fan sensor (1 = FAN1)
    duty: dict[int, int]  # header -> current duty in percent
    manual: bool | None  # True once the fans are under manual control; None if the BMC can't say


@dataclass(slots=True)
class BmcInfo:
    """What identifies the server and its BMC. Read when connecting."""

    guid: str | None
    manufacturer_id: int
    product_id: int
    bmc_firmware: str
    ipmi_version: str
    manufacturer: str | None
    model: str | None
    serial: str | None
    bios_version: str | None
    ipv4_address: str | None = None
    mac_address: str | None = None
    asset_tag: str | None = None

    @property
    def unique_id(self) -> str | None:
        """A stable ID for the server: the system GUID, or the BMC's MAC address if there's no GUID."""
        if self.guid:
            return self.guid
        if self.mac_address:
            return f"mac-{self.mac_address.lower()}"
        return None

    @property
    def is_asrock(self) -> bool:
        """Whether this is an ASRock Rack board, which has the OEM fan commands."""
        names = f"{self.manufacturer or ''}".lower()
        return self.manufacturer_id == ASROCK_MANUFACTURER_ID or "asrock" in names


@dataclass(slots=True)
class BmcData:
    """Everything one update reads. The coordinator keeps the latest; every entity reads from it."""

    chassis: ChassisStatus
    readings: dict[str, Reading]
    health: str
    health_problems: list[str]
    sel: SelState | None
    power_on_hours: float | None
    power_watts: float | None
    boot_device: str | None
    boot_persistent: bool | None
    fans: FanState | None
    ipv4_address: str | None
    mac_address: str | None


# ---------------------------------------------------------------------------------------------------------------
# Decoding replies. Plain functions over bytes, so they're easy to test.
# ---------------------------------------------------------------------------------------------------------------
def parse_chassis_status(data: bytes) -> ChassisStatus:
    """Decode Get Chassis Status (IPMI 2.0 table 28-3)."""
    if len(data) < 3:
        raise IpmiError(f"chassis status reply too short ({len(data)} bytes)")
    power, last, misc = data[0], data[1], data[2]
    events = []
    for bit, name in ((0, "ac_failed"), (1, "overload"), (2, "interlock"), (3, "fault"), (4, "ipmi_command")):
        if last & (1 << bit):
            events.append(name)
    identify = IDENTIFY_STATES.get((misc >> 4) & 0b11) if misc & 0x40 else None
    return ChassisStatus(
        power_on=bool(power & 0x01),
        restore_policy=RESTORE_POLICIES.get((power >> 5) & 0b11),
        power_overload=bool(power & 0x02),
        power_interlock=bool(power & 0x04),
        main_power_fault=bool(power & 0x08),
        power_control_fault=bool(power & 0x10),
        last_power_event=events,
        intrusion=bool(misc & 0x01),
        front_panel_lockout=bool(misc & 0x02),
        drive_fault=bool(misc & 0x04),
        cooling_fault=bool(misc & 0x08),
        identify=identify,
    )


def parse_device_id(data: bytes) -> tuple[int, int, str, str]:
    """Decode Get Device ID (IPMI 2.0 table 20-2): manufacturer, product, firmware version, IPMI version.

    The firmware version is major.minor (the minor in BCD, so 0x35 is 35); when the BMC gives auxiliary firmware
    information its first byte is added, which is how AMI BMCs show "1.35.00".
    """
    if len(data) < 11:
        raise IpmiError(f"device ID reply too short ({len(data)} bytes)")
    firmware = f"{data[2] & 0x7F}.{data[3]:02x}"
    if len(data) >= 12:
        firmware += f".{data[11]:02x}"
    ipmi_version = f"{data[4] & 0x0F}.{data[4] >> 4}"
    manufacturer_id = data[6] | (data[7] << 8) | ((data[8] & 0x0F) << 16)
    product_id = data[9] | (data[10] << 8)
    return manufacturer_id, product_id, firmware, ipmi_version


def parse_guid(data: bytes) -> str | None:
    """Decode Get System GUID; None when the BMC returns a blank one (all zeros or all ones)."""
    raw = bytes(data[:16])
    if len(raw) < 16 or raw in (bytes(16), b"\xff" * 16):
        return None
    return str(uuid.UUID(bytes_le=raw))


def parse_poh(data: bytes) -> float:
    """Decode Get POH Counter (IPMI 2.0 section 28.14) into hours."""
    minutes_per_count = data[0]
    counter = struct.unpack_from("<I", bytes(data), 1)[0]
    return round(counter * minutes_per_count / 60, 1)


def parse_sel_info(data: bytes) -> tuple[int, int, int | None, int | None]:
    """Decode Get SEL Info (IPMI 2.0 section 31.2): entries, free bytes, last addition and last erase times."""
    entries, free = struct.unpack_from("<HH", bytes(data), 1)
    added, erased = struct.unpack_from("<II", bytes(data), 5)
    blank = (0, 0xFFFFFFFF)
    return entries, free, None if added in blank else added, None if erased in blank else erased


def parse_dcmi_power(data: bytes) -> float | None:
    """Decode the DCMI Get Power Reading reply; None when the BMC says power measurement isn't active."""
    if len(data) < 18 or data[0] != DCMI_GROUP:
        raise IpmiError("not a DCMI power reading reply")
    watts = struct.unpack_from("<H", bytes(data), 1)[0]
    active = bool(data[17] & 0x40)
    return float(watts) if active else None


def parse_system_firmware(blocks: list[bytes]) -> str | None:
    """Decode the System Firmware Version system info parameter (IPMI 2.0 table 22-16a) from its set blocks.

    Block 0 starts with the encoding and the string's length; later blocks carry 16 more bytes each.
    Each block arrives as [parameter revision, set selector, data...].
    """
    if not blocks or len(blocks[0]) < 4:
        return None
    encoding, length = blocks[0][2] & 0x0F, blocks[0][3]
    text = bytes(blocks[0][4:])
    for block in blocks[1:]:
        text += bytes(block[2:])
    text = text[:length]
    codec = {0: "latin-1", 1: "utf-8", 2: "utf-16-le"}.get(encoding, "latin-1")
    value = text.decode(codec, errors="replace").strip("\x00 ").strip()
    return value or None


def fan_headers(readings: dict[str, Reading]) -> tuple[int, ...]:
    """The fan header numbers that have a fan sensor (FAN1, FAN4_1...), in order."""
    headers = set()
    for reading in readings.values():
        match = re.match(FAN_SENSOR_PATTERN, reading.name.strip().upper())
        if match and 1 <= int(match[1]) <= ASROCK_FAN_SLOTS:
            headers.add(int(match[1]))
    return tuple(sorted(headers))


def duty_to_percent(raw: int, scale: str) -> int:
    """An ASRock duty byte as a percentage."""
    if scale == ASROCK_SCALE_X570:
        span = ASROCK_X570_RAW_MAX - ASROCK_X570_RAW_MIN
        percent = ASROCK_MIN_DUTY + (raw - ASROCK_X570_RAW_MIN) * (100 - ASROCK_MIN_DUTY) / span
        return max(0, min(100, round(percent)))
    return max(0, min(100, raw))


def percent_to_duty(percent: float, scale: str) -> int:
    """A percentage as an ASRock duty byte, held to what the BMC accepts (it rejects the whole write otherwise)."""
    percent = max(ASROCK_MIN_DUTY, min(100, percent))
    if scale == ASROCK_SCALE_X570:
        span = ASROCK_X570_RAW_MAX - ASROCK_X570_RAW_MIN
        return round(ASROCK_X570_RAW_MIN + (percent - ASROCK_MIN_DUTY) * span / (100 - ASROCK_MIN_DUTY))
    return round(percent)


def valid_duty(raw: int, scale: str) -> int:
    """Any duty byte (including slots with no fan) brought into the range the BMC accepts."""
    if scale == ASROCK_SCALE_X570:
        return max(ASROCK_X570_RAW_MIN, min(ASROCK_X570_RAW_MAX, raw))
    return max(ASROCK_MIN_DUTY, min(100, raw))


def duty_steps(current: list[int], target: list[int], scale: str) -> list[list[int]]:
    """The writes that take the duty bytes from `current` to `target`.

    X570D4U-family BMCs reject a change of more than 8 steps in one write (63 -> 40 fails, 63 -> 56 -> 48 -> 40
    works), so the change is split; the other boards take it in one write.
    """
    if scale != ASROCK_SCALE_X570:
        return [list(target)] if current != target else []
    steps, now = [], list(current)
    while now != target:
        now = [
            value + max(-ASROCK_X570_MAX_STEP, min(ASROCK_X570_MAX_STEP, goal - value))
            for value, goal in zip(now, target)
        ]
        steps.append(list(now))
    return steps


def describe_event(record: dict[str, Any]) -> dict[str, Any]:
    """One pyghmi event log record as the few plain fields Home Assistant shows."""
    severity = record.get("severity")
    return {
        "record_id": record.get("record_id"),
        "timestamp": record.get("timestamp"),
        "sensor": record.get("component"),
        "sensor_type": record.get("component_type"),
        "event": record.get("event") or "",
        "details": str(record["event_data"]) if record.get("event_data") is not None else None,
        "deasserted": bool(record.get("deassertion")),
        "severity": health_name(severity) if isinstance(severity, int) else "ok",
    }


def _reading_from(raw: Any, thresholds: dict[str, float] | None = None) -> Reading:
    """A pyghmi SensorReading as a Reading (with the sensor's thresholds, when known)."""
    value = raw.value
    if not isinstance(value, int | float) or isinstance(value, bool) or value != value:  # missing, NaN or not a number
        value = None
    return Reading(
        name=str(raw.name).strip(),
        sensor_type=str(raw.type or ""),
        unit=str(raw.units or ""),
        value=None if value is None else round(float(value), 3),
        states=tuple(str(state) for state in raw.states or ()),
        health=health_name(raw.health or 0),
        available=not raw.unavailable,
        thresholds=dict(thresholds or {}),
    )


# What boards put in FRU fields nobody filled in
PLACEHOLDERS = ("to be filled by o.e.m.", "default string", "not specified", "none", "n/a", "0123456789", "123456789")


def _real_value(text: str | None) -> str | None:
    """A FRU field, or None if it's one of the placeholders boards ship with."""
    if text is None or text.strip().lower() in PLACEHOLDERS:
        return None
    return text


def parse_thresholds(data: bytes, decode: Any) -> dict[str, float]:
    """Decode Get Sensor Thresholds (IPMI 2.0 section 35.9): a mask of the readable thresholds, then one raw byte
    each (lower non-critical, lower critical, lower non-recoverable, upper non-critical, upper critical, upper
    non-recoverable). `decode` turns a raw byte into the sensor's unit (pyghmi's SDR entry knows the formula).
    """
    if len(data) < 7:
        raise ValueError(f"a {len(data)}-byte threshold reply")
    limits: dict[str, float] = {}
    for bit, name in enumerate(THRESHOLD_NAMES):
        if data[0] & (1 << bit):
            value = decode(data[1 + bit])
            if isinstance(value, int | float) and value == value:
                limits[name] = round(float(value), 3)
    return limits


def system_power(data: "BmcData") -> tuple[float | None, str | None]:
    """The server's power draw in watts, and where it came from: the BMC's DCMI power reading, or else the sum of
    the power supplies' input (or, failing that, output) power sensors.
    """
    if data.power_watts is not None:
        return data.power_watts, "dcmi"
    watts = [r for r in data.readings.values() if r.unit == "W" and r.value is not None and r.available]
    for words, source in ((("pin", "input", "in power"), "psu_input"), (("pout", "output", "out power"), "psu_output")):
        chosen = [r.value for r in watts if any(word in r.name.lower() for word in words)]
        if chosen:
            return round(sum(chosen), 1), source
    return None, None


# ---------------------------------------------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------------------------------------------
class IpmiClient:
    """One BMC. Keeps one IPMI session open between calls, and opens a new one when it breaks."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        """Remember where the BMC is; nothing is sent until the first call."""
        self.host, self.port, self.username, self.password = host, port, username, password
        self._lock = threading.Lock()
        self._command: Any = None
        self.info: BmcInfo | None = None
        self._unsupported: set[str] = set()  # optional reads this BMC has said it doesn't support
        self._sel_key: tuple | None = None  # (entries, last added, last erased) of the last full event log read
        self._sel_seen: set[int] | None = None  # record IDs already reported
        self._sel_events: list[dict[str, Any]] = []
        self._fan_scale: str | None = None
        self._fan_manual: bool | None = None  # what we last set, for BMCs that can't report the mode
        self._fan_headers: tuple[int, ...] = ()
        self._slow: dict[str, Any] = {}
        self._thresholds: dict[int, dict[str, float]] = {}  # sensor number -> its limits, read once per login

    @property
    def fan_scale(self) -> str | None:
        """How this BMC encodes fan duty (ASRock Rack), once known."""
        return self._fan_scale

    # --- sessions and errors --------------------------------------------------------------------------------
    def _session(self) -> Any:
        """The open pyghmi Command, logging in first if needed."""
        if self._command is None:
            try:
                self._command = ipmi_command.Command(
                    bmc=self.host, userid=self.username, password=self.password, port=self.port
                )
            except pyghmi_exceptions.IpmiException as error:
                raise _classify(error) from error
            except OSError as error:  # the host name doesn't resolve, no route...
                raise IpmiError(f"can't reach {self.host}: {error}") from error
            except MALFORMED as error:  # a reply pyghmi couldn't decode (e.g. a BMC answering the login oddly)
                raise IpmiError(f"unexpected reply from {self.host} while logging in: {error!r}") from error
        return self._command

    def _drop_session(self) -> None:
        """Log out and forget the session; the next call logs in again."""
        command, self._command = self._command, None
        self._thresholds.clear()  # read them again in the next session (a BMC update may change them)
        if command is None:
            return
        session = command.ipmi_session
        try:
            session.logout()
        except Exception:  # noqa: BLE001  (the session is already broken; nothing to do about it)
            LOGGER.debug("Logging out of a broken session to %s failed", self.host, exc_info=True)
        finally:
            _forget_session(session)

    def _run(self, func: Any) -> Any:
        """Run func(command) with the lock held, turning pyghmi's errors into ours."""
        with self._lock:
            command = self._session()
            try:
                return func(command)
            except pyghmi_exceptions.IpmiException as error:
                if not getattr(error, "ipmicode", 0):
                    self._drop_session()  # no completion code: the BMC didn't answer, so the session is suspect
                raise _classify(error) from error
            except OSError as error:
                self._drop_session()
                raise IpmiError(f"lost the connection to {self.host}: {error}") from error
            except MALFORMED as error:
                self._drop_session()  # start again with a fresh session rather than trust this one
                raise IpmiError(f"unexpected reply from {self.host}: {error!r}") from error

    @staticmethod
    def _raw(command: Any, netfn: int, cmd: int, data: tuple | list | bytes = ()) -> bytes:
        """Send one IPMI command and return its reply data (without the completion code)."""
        reply = command.xraw_command(netfn=netfn, command=cmd, data=tuple(data))
        return bytes(reply["data"])

    def _optional(self, name: str, read: Any, default: Any = None) -> Any:
        """Run an optional read; a BMC that doesn't support it isn't asked again."""
        if name in self._unsupported:
            return default
        try:
            return read()
        except pyghmi_exceptions.IpmiException as error:
            code = getattr(error, "ipmicode", 0)
            if code in UNSUPPORTED_CODES:
                LOGGER.debug("%s doesn't support %s (completion code %#x)", self.host, name, code)
                self._unsupported.add(name)
                return default
            if not code:
                raise  # the BMC stopped answering: let the whole update fail
            LOGGER.debug("Reading %s from %s failed: %s", name, self.host, error)
            return default
        except (IpmiError, *MALFORMED) as error:  # a reply we (or pyghmi) couldn't make sense of
            LOGGER.debug("Reading %s from %s gave an unexpected reply: %s", name, self.host, error)
            return default

    def close(self) -> None:
        """Log out of the BMC."""
        with self._lock:
            self._drop_session()

    # --- reading ---------------------------------------------------------------------------------------------
    def read_info(self) -> BmcInfo:
        """Log in and read what identifies the server and the BMC (also proves the login works)."""
        return self._run(self._read_info)

    def _read_info(self, command: Any) -> BmcInfo:
        manufacturer_id, product_id, firmware, ipmi_version = parse_device_id(
            self._raw(command, NETFN_APP, CMD_GET_DEVICE_ID)
        )
        guid = self._optional("guid", lambda: parse_guid(self._raw(command, NETFN_APP, CMD_GET_SYSTEM_GUID)))
        fru = self._optional("fru", lambda: ipmi_fru.FRU(ipmicmd=command).info) or {}
        network = self._optional("network", command.get_net_configuration) or {}

        def first(*keys: str) -> str | None:
            for key in keys:
                value = fru.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
            return None

        info = BmcInfo(
            guid=guid,
            manufacturer_id=manufacturer_id,
            product_id=product_id,
            bmc_firmware=firmware,
            ipmi_version=ipmi_version,
            manufacturer=first("Board manufacturer", "Manufacturer"),
            # The board's own name first: on a self-built server the product fields often say "To Be Filled By O.E.M."
            model=first("Board product name", "Product name", "Model"),
            serial=first("Board serial number", "Serial Number"),
            asset_tag=next(
                filter(None, (_real_value(first(key)) for key in ("Asset Number", "Chassis asset tag"))), None
            ),
            bios_version=self._optional("bios_version", lambda: self._read_bios_version(command)),
            ipv4_address=network.get("ipv4_address"),
            mac_address=network.get("mac_address"),
        )
        self.info = info
        return info

    def _read_bios_version(self, command: Any) -> str | None:
        """The BIOS version, if the BIOS told the BMC (Get System Info Parameters, parameter 1)."""
        blocks = [self._raw(command, NETFN_APP, CMD_GET_SYSTEM_INFO, (0, 1, 0, 0))]
        if len(blocks[0]) >= 4:
            needed = blocks[0][3] - 14  # block 0 holds up to 14 characters, every later block 16
            selector = 1
            while needed > 0 and selector < 16:
                blocks.append(self._raw(command, NETFN_APP, CMD_GET_SYSTEM_INFO, (0, 1, selector, 0)))
                needed -= 16
                selector += 1
        return parse_system_firmware(blocks)

    def read(self, slow: bool) -> BmcData:
        """Read everything for one update. `slow` also refreshes what rarely changes (power-on hours, network)."""
        return self._run(lambda command: self._read(command, slow))

    def _read(self, command: Any, slow: bool) -> BmcData:
        if self.info is None:
            self._read_info(command)
        chassis = parse_chassis_status(self._raw(command, NETFN_CHASSIS, CMD_GET_CHASSIS_STATUS))
        # A BMC with no sensor repository (or one this BMC refuses) still gives power state and controls.
        readings = self._optional("sdr", lambda: self._read_sensors(command), {})
        problems = [
            f"{reading.name}: {', '.join(reading.states) or reading.health}"
            for reading in readings.values()
            if reading.health != "ok"
        ]
        worst = max((reading.health for reading in readings.values()), key=_health_rank, default="ok")

        if slow or not self._slow:
            self._slow["poh"] = self._optional(
                "poh", lambda: parse_poh(self._raw(command, NETFN_CHASSIS, CMD_GET_POH_COUNTER))
            )
            network = self._optional("network", command.get_net_configuration) or {}
            self._slow["ipv4"] = network.get("ipv4_address")
            self._slow["mac"] = network.get("mac_address")

        boot = self._optional("boot", command.get_bootdev) or {}
        boot_device = boot.get("bootdev")
        watts = self._optional(
            "dcmi_power",
            lambda: parse_dcmi_power(self._raw(command, NETFN_DCMI, CMD_DCMI_GET_POWER_READING, (DCMI_GROUP, 1, 0, 0))),
        )
        return BmcData(
            chassis=chassis,
            readings=readings,
            health=worst,
            health_problems=problems,
            sel=self._optional("sel", lambda: self._read_sel(command)),
            power_on_hours=self._slow["poh"],
            power_watts=watts,
            boot_device=BOOT_DEVICE_NAMES.get(boot_device) if isinstance(boot_device, str) else None,
            boot_persistent=boot.get("persistent") if boot_device else None,
            fans=self._optional("asrock_fans", lambda: self._read_fans(command, readings)),
            ipv4_address=self._slow["ipv4"],
            mac_address=self._slow["mac"],
        )

    def _read_sensors(self, command: Any) -> dict[str, Reading]:
        """Every sensor in the BMC's SDR, keyed by name (a repeated name gets " 2", " 3"...)."""
        readings: dict[str, Reading] = {}
        for raw, thresholds in self._sensor_readings(command):
            try:
                reading = _reading_from(raw, thresholds)
            except MALFORMED as error:
                LOGGER.debug("Skipping a sensor on %s whose reading can't be used: %r", self.host, error)
                continue
            if not reading.name:
                continue
            key, count = reading.name, 1
            while key in readings:
                count += 1
                key = f"{reading.name} {count}"
            readings[key] = reading
        return readings

    def _sensor_readings(self, command: Any) -> Any:
        """pyghmi's get_sensor_data, but one sensor at a time: a sensor the BMC won't read, or whose reading pyghmi
        can't decode, is skipped instead of ending the read for every sensor after it.
        """
        command.init_sdr()
        sdr = command._sdr  # noqa: SLF001  (pyghmi has no public way to read one sensor by number)
        for number in sdr.get_sensor_numbers():
            sensor = sdr.sensors[number]
            try:
                reply = command.raw_command(
                    netfn=NETFN_SENSOR,
                    command=CMD_GET_SENSOR_READING,
                    rslun=sensor.sensor_lun,
                    data=(sensor.sensor_number,),
                )
                if "error" in reply:
                    code = reply.get("code") or 0
                    if code in (0, NO_ANSWER_CODE):  # the BMC stopped answering: let the whole update fail
                        raise pyghmi_exceptions.IpmiException(reply["error"])
                    LOGGER.debug(
                        "%s didn't read sensor %s: %s", self.host, getattr(sensor, "name", number), reply["error"]
                    )
                    continue
                reading = sensor.decode_sensor_reading(command, reply["data"])
            except MALFORMED as error:
                LOGGER.debug("Skipping sensor %s on %s: %r", getattr(sensor, "name", number), self.host, error)
                continue
            yield reading, self._sensor_thresholds(command, number, sensor)
        # Sensors pyghmi's maker-specific support adds (none for most boards, ASRock Rack included)
        try:
            command.oem_init()
            for reading in list(command._oem.get_sensor_data()):  # noqa: SLF001
                yield reading, {}
        except MALFORMED as error:
            LOGGER.debug("Skipping the maker-specific sensors on %s: %r", self.host, error)

    def _sensor_thresholds(self, command: Any, number: int, sensor: Any) -> dict[str, float]:
        """A sensor's limits (upper critical...), read the first time it's seen in a session: they rarely change."""
        if number in self._thresholds:
            return self._thresholds[number]
        limits: dict[str, float] = {}
        if getattr(sensor, "has_thresholds", False):
            try:
                reply = command.raw_command(
                    netfn=NETFN_SENSOR,
                    command=CMD_GET_SENSOR_THRESHOLDS,
                    rslun=sensor.sensor_lun,
                    data=(sensor.sensor_number,),
                )
                if "error" in reply:
                    if (reply.get("code") or 0) in (0, NO_ANSWER_CODE):
                        raise pyghmi_exceptions.IpmiException(reply["error"])
                else:
                    limits = parse_thresholds(bytes(reply["data"]), lambda raw: sensor.decode_value(command, raw))
            except MALFORMED as error:
                LOGGER.debug("No thresholds for sensor %s on %s: %r", getattr(sensor, "name", number), self.host, error)
        self._thresholds[number] = limits
        return limits

    def _read_sel(self, command: Any) -> SelState:
        """The event log's size, and its entries when it has changed since the last read.

        Get SEL Info is one small request; the entries are only fetched (one request each) when the count or the
        last addition or erase time has changed.
        """
        entries, free, added, erased = parse_sel_info(self._raw(command, NETFN_STORAGE, CMD_GET_SEL_INFO))
        key = (entries, added, erased)
        new_events: list[dict[str, Any]] = []
        if key != self._sel_key:
            records = [describe_event(record) for record in command.get_event_log()]
            ids = {record["record_id"] for record in records}
            if self._sel_seen is not None:
                new_events = [record for record in records if record["record_id"] not in self._sel_seen]
            self._sel_seen = ids
            self._sel_events = records[-SEL_KEEP:]
            self._sel_key = key
        return SelState(
            entries=entries, free_bytes=free, last_added=added, events=list(self._sel_events), new_events=new_events
        )

    # --- ASRock Rack fan control -----------------------------------------------------------------------------
    def _read_fans(self, command: Any, readings: dict[str, Reading]) -> FanState | None:
        """The fans' duty and mode, on ASRock Rack boards."""
        if self.info is None or not self.info.is_asrock:
            return None
        headers = fan_headers(readings)
        if not headers:
            return None
        self._fan_headers = headers
        live = list(self._raw(command, NETFN_ASROCK, ASROCK_GET_LIVE_DUTY))
        if len(live) < max(headers):
            raise IpmiError(f"fan duty reply too short ({len(live)} bytes)")
        scale = self._duty_scale(live, headers)
        manual = self._optional("asrock_fan_mode", lambda: self._read_fan_mode(command, headers))
        if manual is None:
            manual = self._fan_manual
        return FanState(
            scale=scale,
            headers=headers,
            duty={header: duty_to_percent(live[header - 1], scale) for header in headers},
            manual=manual,
        )

    def _duty_scale(self, live: list[int], headers: tuple[int, ...]) -> str:
        """Work out how this BMC encodes duty, from the board and what it reports.

        X570D4U-family boards on BMC 1.x use 30..63; others report the percentage. A value above 63 can only be a
        percentage, so seeing one settles it for good.
        """
        if self._fan_scale == ASROCK_SCALE_PERCENT:
            return self._fan_scale
        if any(live[header - 1] > ASROCK_X570_RAW_MAX for header in headers):
            self._fan_scale = ASROCK_SCALE_PERCENT
        elif self._fan_scale is None:
            model = (self.info.model or "").upper() if self.info else ""
            old_firmware = bool(self.info) and self.info.bmc_firmware.startswith("1.")
            self._fan_scale = ASROCK_SCALE_X570 if "X570D4U" in model and old_firmware else ASROCK_SCALE_PERCENT
        return self._fan_scale

    def _read_fan_mode(self, command: Any, headers: tuple[int, ...]) -> bool | None:
        """True when any fan is under manual control (Get Fan Mode, 0x3A 0xD9)."""
        modes = list(self._raw(command, NETFN_ASROCK, ASROCK_GET_FAN_MODE))
        if len(modes) < max(headers) or any(mode > 2 for mode in modes[: max(headers)]):
            return None  # not the reply this command gives on the boards it's known from
        return any(modes[header - 1] != ASROCK_MODE_AUTO for header in headers)

    def set_fans_auto(self) -> None:
        """Hand every fan back to the BMC's own fan curve."""

        def apply(command: Any) -> None:
            self._write(command, ASROCK_SET_FAN_MODE, [ASROCK_MODE_AUTO] * ASROCK_FAN_SLOTS)
            self._fan_manual = False

        self._run(apply)

    def set_fans_manual(self) -> None:
        """Put the fans under manual control, each held at the speed it's running at now."""
        self._run(lambda command: self._make_manual(command, self._live_duty(command)))

    def set_fan_duty(self, header: int, percent: float) -> None:
        """Run one fan header at a fixed duty (20-100 %), switching the fans to manual control if needed.

        The other fans keep the speed they're running at, so switching to manual doesn't change them.
        """

        def apply(command: Any) -> None:
            if not self._fan_manual_now(command):
                self._make_manual(command, self._live_duty(command))
            current = self._live_duty(command)
            target = list(current)
            target[header - 1] = percent_to_duty(percent, self._fan_scale or ASROCK_SCALE_PERCENT)
            self._ramp(command, current, target)

        self._run(apply)

    def _live_duty(self, command: Any) -> list[int]:
        """The 16 duty bytes as the fans run now, each brought into the range a write may use."""
        if self._fan_scale is None:
            raise IpmiError("fan control isn't available on this BMC")
        live = list(self._raw(command, NETFN_ASROCK, ASROCK_GET_LIVE_DUTY))[:ASROCK_FAN_SLOTS]
        live += [0] * (ASROCK_FAN_SLOTS - len(live))
        return [valid_duty(value, self._fan_scale) for value in live]

    def _fan_manual_now(self, command: Any) -> bool:
        """Whether the fans are under manual control now (as last set, when the BMC can't report it)."""
        headers = self._fan_headers or tuple(range(1, ASROCK_FAN_SLOTS + 1))
        manual = self._optional("asrock_fan_mode", lambda: self._read_fan_mode(command, headers))
        return bool(self._fan_manual if manual is None else manual)

    def _make_manual(self, command: Any, hold: list[int]) -> None:
        """Switch to manual control, then bring each fan back to `hold` (the duty it ran at under auto).

        In manual mode the BMC runs each fan at the duty last set for it, which can be far from where the fan curve
        had it, so the duty is set again straight away (in steps, where the BMC needs them).
        """
        self._write(command, ASROCK_SET_FAN_MODE, [ASROCK_MODE_MANUAL] * ASROCK_FAN_SLOTS)
        self._fan_manual = True
        time.sleep(ASROCK_WRITE_DELAY)
        self._ramp(command, self._live_duty(command), hold)

    def _ramp(self, command: Any, current: list[int], target: list[int]) -> None:
        """Take the duty bytes from `current` to `target`, in as many writes as the BMC needs."""
        for step in duty_steps(current, target, self._fan_scale or ASROCK_SCALE_PERCENT):
            self._write(command, ASROCK_SET_FAN_DUTY, step, check=step)
            time.sleep(ASROCK_WRITE_DELAY)

    def _write(self, command: Any, cmd: int, data: list[int], check: list[int] | None = None) -> None:
        """Send one fan write.

        These BMCs sometimes answer "unspecified error" (0xFF) to a write they did apply; when that happens, a duty
        write is read back and counts as done if the duty matches.
        """
        try:
            self._raw(command, NETFN_ASROCK, cmd, data)
        except pyghmi_exceptions.IpmiException as error:
            if getattr(error, "ipmicode", 0) != COMPLETION_UNSPECIFIED or check is None:
                raise
            time.sleep(ASROCK_WRITE_DELAY)
            if self._live_duty(command) != [valid_duty(value, self._fan_scale) for value in check]:
                raise

    # --- control ---------------------------------------------------------------------------------------------
    def power(self, action: str) -> None:
        """Power the server: on, off (immediately), shutdown (ask the OS), reset, cycle or diag (NMI)."""

        def apply(command: Any) -> None:
            if action == "cycle":
                self._raw(command, NETFN_CHASSIS, CMD_CHASSIS_CONTROL, (CHASSIS_POWER_CYCLE,))
            else:
                command.set_power(action, wait=False)

        self._run(apply)

    def identify(self, on: bool) -> None:
        """Turn the identify LED on until turned off, or off (Chassis Identify with "force on")."""
        data = (0, 1) if on else (0, 0)
        self._run(lambda command: self._raw(command, NETFN_CHASSIS, CMD_CHASSIS_IDENTIFY, data))

    def set_restore_policy(self, policy: str) -> None:
        """What the server does when mains power comes back: always_off, previous or always_on."""
        code = {name: value for value, name in RESTORE_POLICIES.items()}[policy]
        self._run(lambda command: self._raw(command, NETFN_CHASSIS, CMD_SET_POWER_RESTORE_POLICY, (code,)))

    def set_boot_device(self, device: str, persistent: bool = False) -> None:
        """The device to boot from next (or every time, if `persistent`), or "default" to clear the override."""
        name = BOOT_DEVICES[device]

        def apply(command: Any) -> None:
            reply = command.set_bootdev(name, persist=persistent, uefiboot=True)
            if isinstance(reply, dict) and "error" in reply:
                raise IpmiError(str(reply["error"]))

        self._run(apply)

    def clear_sel(self) -> None:
        """Empty the event log (Reserve SEL, then Clear SEL with the 'CLR' signature, IPMI 2.0 section 31.9)."""

        def apply(command: Any) -> None:
            reservation = self._raw(command, NETFN_STORAGE, CMD_RESERVE_SEL)[:2]
            self._raw(command, NETFN_STORAGE, CMD_CLEAR_SEL, bytes(reservation) + b"CLR\xaa")

        self._run(apply)

    def reset_bmc(self) -> None:
        """Restart the BMC itself (Cold Reset). The server keeps running; the BMC is gone for a minute or two."""

        def apply(command: Any) -> None:
            try:
                self._raw(command, NETFN_APP, CMD_COLD_RESET)
            except pyghmi_exceptions.IpmiException as error:
                if getattr(error, "ipmicode", 0):
                    raise
                # Many BMCs restart before they answer; that's success.
            self._drop_session()

        self._run(apply)


def _health_rank(health: str) -> int:
    """Order for health words, best first."""
    return ["ok", "warning", "critical", "failed"].index(health)


def _forget_session(session: Any) -> None:
    """Make sure pyghmi never hands a logged-out session to the next login to the same BMC.

    pyghmi keeps every session it starts in Session.initting_sessions, keyed by (BMC, user, password, port, Kg), and
    is meant to drop it once the login is under way; but it builds that key from the user name and password as given
    for the lookup and as bytes for the removal, so the entry stays. After a logout, the next Command to the same BMC
    with the same login is given that dead session back, and its first command fails inside pyghmi with
    "'<' not supported between instances of 'float' and 'NoneType'". That is what happened when Home Assistant set
    up a server just after the config flow had logged in to check it (and on every reload).
    """
    pending = getattr(type(session), "initting_sessions", None)
    if isinstance(pending, dict):
        for key, value in list(pending.items()):
            if value is session:
                pending.pop(key, None)


def _classify(error: Exception) -> IpmiError:
    """A pyghmi error as IpmiAuthError, IpmiUnsupportedError or IpmiError."""
    message = str(error)
    if message in ("", "None", "timeout"):  # pyghmi's words when nothing answered
        message = "no answer from the BMC"
    code = getattr(error, "ipmicode", 0) or 0
    if any(text in message.lower() for text in AUTH_ERRORS) or code == 0xD4:
        return IpmiAuthError(message, code)
    if code in UNSUPPORTED_CODES:
        return IpmiUnsupportedError(message, code)
    return IpmiError(message, code)
