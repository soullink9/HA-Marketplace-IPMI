"""Talks to one BMC over IPMI 2.0 on the network (RMCP+, what ipmitool calls "lanplus"), on asyncio.

rmcp.py does the session (logging in, encryption, signing); this file decides what to ask the BMC and decodes the
answers, with sdr.py (the sensors), sel.py (the event log) and fru.py (the board's inventory) doing the decoding of
each. A lock keeps the calls to one BMC one at a time, because a session carries one request and reply at a time.

The commands are in const.py with the section of the IPMI 2.0 specification they come from.

ASRock Rack boards also get fan control through ASRock's own (OEM) commands; see docs/ASRock-Rack.md.
"""

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
from dataclasses import dataclass, field
import ipaddress
import re
import struct
import time
from typing import Any, Final, Protocol
import uuid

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
    BMC_OWNER,
    BOOT_DEVICE_NAMES,
    BOOT_DEVICES,
    BOOT_FLAGS_PARAMETER,
    BOOT_INFO_ACK_PARAMETER,
    CHASSIS_CONTROLS,
    CMD_CHASSIS_CONTROL,
    CMD_CHASSIS_IDENTIFY,
    CMD_CLEAR_SEL,
    CMD_COLD_RESET,
    CMD_DCMI_GET_POWER_READING,
    CMD_GET_BOOT_OPTIONS,
    CMD_GET_CHANNEL_INFO,
    CMD_GET_CHASSIS_STATUS,
    CMD_GET_DEVICE_ID,
    CMD_GET_FRU_INFO,
    CMD_GET_LAN_CONFIG,
    CMD_GET_POH_COUNTER,
    CMD_GET_SDR,
    CMD_GET_SDR_REPOSITORY_INFO,
    CMD_GET_SEL_ENTRY,
    CMD_GET_SEL_INFO,
    CMD_GET_SEL_TIME,
    CMD_GET_SENSOR_READING,
    CMD_GET_SENSOR_THRESHOLDS,
    CMD_GET_SYSTEM_GUID,
    CMD_GET_SYSTEM_INFO,
    CMD_READ_FRU,
    CMD_RESERVE_SDR,
    CMD_RESERVE_SEL,
    CMD_SET_BOOT_OPTIONS,
    CMD_SET_POWER_RESTORE_POLICY,
    CURRENT_CHANNEL,
    DCMI_GROUP,
    FAN_SENSOR_PATTERN,
    IDENTIFY_STATES,
    LAN_PARAMETER_IP,
    LAN_PARAMETER_MAC,
    LAN_PARAMETER_NETMASK,
    LOGGER,
    MAX_SDR_RECORDS,
    MAX_SEL_RECORDS,
    NETFN_APP,
    NETFN_ASROCK,
    NETFN_CHASSIS,
    NETFN_DCMI,
    NETFN_SENSOR,
    NETFN_STORAGE,
    NETFN_TRANSPORT,
    RESTORE_POLICIES,
    SEL_KEEP,
    SESSION_IDLE_LIMIT,
)
from .fru import HEADER_SIZE, FruInfo, area_offsets, parse_fru
from .rmcp import (
    PRIVILEGE_ADMINISTRATOR,
    IpmiAuthError,
    IpmiError,
    IpmiTimeoutError,
    IpmiUnsupportedError,
    RmcpSession,
)
from .sdr import SdrError, SensorRecord, decode_reading, decode_thresholds, parse_record
from .sel import SelRecord, describe_event
from .states import worst

__all__ = ["PRIVILEGE_ADMINISTRATOR", "IpmiAuthError", "IpmiError", "IpmiUnsupportedError"]

COMPLETION_UNSPECIFIED: Final = 0xFF
CODE_RESERVATION_CANCELLED: Final = 0xC5
CODE_CANNOT_RETURN_BYTES: Final = 0xCA
LAST_RECORD: Final = 0xFFFF
SDR_HEADER: Final = 5
SDR_CHUNKS: Final = (16, 8)  # bytes per Get SDR / Read FRU Data; some BMCs refuse 16 and take 8
MAX_FRU_SIZE: Final = 4096
# What a decoding function raises for a reply that isn't shaped the way the specification says
MALFORMED: Final = (SdrError, struct.error, IndexError, KeyError, ValueError)


@dataclass(frozen=True, slots=True)
class Reading:
    """One sensor from the BMC's sensor data records, as last read."""

    name: str
    sensor_type: str  # IPMI sensor type: Temperature, Voltage, Fan, Power Supply, Physical Security...
    unit: str  # "°C", "V", "RPM", "W", "A", "%"... (states.UNITS), or "" for a state sensor
    value: float | None  # None for a state (discrete) sensor, or a numeric one with no reading right now
    states: tuple[str, ...]  # asserted states, e.g. ("Presence detected",) or ("Upper critical threshold",)
    health: str  # ok, warning, critical or failed
    available: bool  # False when the BMC has no reading, e.g. most sensors while the server is off
    # The limits the BMC checks the reading against (THRESHOLD_NAMES), for a sensor that has them
    thresholds: dict[str, float] = field(default_factory=dict)
    # Whether the SDR says the sensor reports a number; None when not known (then the reading decides, as below)
    numeric: bool | None = None

    @property
    def kind(self) -> str | None:
        """'numeric', 'discrete', or None when that can't be told yet (no reading and no unit)."""
        if self.numeric is not None:
            return "numeric" if self.numeric else "discrete"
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
    counter: int = struct.unpack_from("<I", bytes(data), 1)[0]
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


def system_power(data: "BmcData") -> tuple[float | None, str | None]:
    """The server's power draw in watts, and where it came from: the BMC's DCMI power reading, or else the sum of
    the power supplies' input (or, failing that, output) power sensors.
    """
    if data.power_watts is not None:
        return data.power_watts, "dcmi"
    watts = [r for r in data.readings.values() if r.unit == "W" and r.value is not None and r.available]
    for words, source in ((("pin", "input", "in power"), "psu_input"), (("pout", "output", "out power"), "psu_output")):
        chosen = [r.value for r in watts if r.value is not None and any(word in r.name.lower() for word in words)]
        if chosen:
            return round(sum(chosen), 1), source
    return None, None


def parse_boot_options(data: bytes) -> tuple[str | None, bool | None]:
    """Decode Get System Boot Options, parameter 5 (boot flags, table 28-14): the next boot device and whether it's
    for every boot. ("default", True) when there's no override; (None, ...) for a device IPMI has no option for.
    """
    if len(data) < 4 or data[1] & 0x7F != BOOT_FLAGS_PARAMETER:
        raise ValueError("not a boot flags reply")
    flags, device = data[2], data[3]
    if data[1] & 0x80 or not flags & 0x80:  # parameter invalid/locked, or the flags aren't valid: no override
        return "default", True
    return BOOT_DEVICE_NAMES.get((device >> 2) & 0x0F), bool(flags & 0x40)


def parse_lan(ip: bytes, netmask: bytes | None, mac: bytes) -> tuple[str | None, str | None]:
    """The BMC's address ("192.0.2.20/24") and MAC address ("a8:a1:59:00:00:01") from Get LAN Configuration
    Parameters 3, 6 and 5 (each reply starts with the parameter revision)."""
    address = None
    if len(ip) >= 5 and any(ip[1:5]):
        address = str(ipaddress.IPv4Address(bytes(ip[1:5])))
        if netmask is not None and len(netmask) >= 5:
            try:
                prefix = ipaddress.IPv4Network(f"0.0.0.0/{ipaddress.IPv4Address(bytes(netmask[1:5]))}").prefixlen
            except ValueError:
                prefix = None
            if prefix:
                address += f"/{prefix}"
    mac_address = None
    if len(mac) >= 7 and any(mac[1:7]):
        mac_address = ":".join(f"{byte:02x}" for byte in mac[1:7])
    return address, mac_address


# ---------------------------------------------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------------------------------------------
class Command(Protocol):
    """Send one command to the BMC (RmcpSession.command): netfn, command, data, and the LUN when it isn't 0."""

    def __call__(self, netfn: int, command: int, data: bytes, lun: int = 0, /) -> Awaitable[bytes]:
        """Send it; the reply data, or IpmiError."""


async def probe_guid(host: str, port: int) -> str | None:
    """The system GUID of the BMC at `host`, asked outside a session (no login needed), for discovery.

    None when the BMC's GUID is blank or it only answers inside a session; raises IpmiError when nothing answers.
    """
    session = RmcpSession(host, port, "", "")
    try:
        return parse_guid(await session.sessionless(NETFN_APP, CMD_GET_SYSTEM_GUID))
    except IpmiUnsupportedError:
        return None
    finally:
        await session.close()


class IpmiClient:
    """One BMC. Keeps one IPMI session open between calls, and opens a new one when it breaks."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        """Remember where the BMC is; nothing is sent until the first call."""
        self.host, self.port, self.username, self.password = host, port, username, password
        self._lock = asyncio.Lock()
        self._session: RmcpSession | None = None
        self.info: BmcInfo | None = None
        self._unsupported: set[str] = set()  # optional reads this BMC has said it doesn't support
        self._sdr_key: bytes | None = None  # Get SDR Repository Info's counts and times, when the SDR was read
        self._sensors: list[SensorRecord] = []
        self._thresholds: dict[tuple[int, int], dict[str, float]] = {}  # (lun, number) -> limits, read once a login
        self._sel_key: tuple[int, int | None, int | None] | None = None  # (entries, last added, last erased)
        self._sel_seen: set[int] | None = None  # record IDs already reported
        self._sel_events: list[dict[str, Any]] = []
        self._sel_last: int | None = None  # ID of the newest entry read
        self._fan_scale: str | None = None
        self._fan_manual: bool | None = None  # what we last set, for BMCs that can't report the mode
        self._fan_headers: tuple[int, ...] = ()
        self._slow: dict[str, Any] = {}
        self.privilege = 0  # the privilege level the BMC gave the last session (4 Administrator, 3 Operator, 2 User)

    @property
    def fan_scale(self) -> str | None:
        """How this BMC encodes fan duty (ASRock Rack), once known."""
        return self._fan_scale

    # --- sessions and errors --------------------------------------------------------------------------------
    async def _open_session(self) -> RmcpSession:
        """The open session, logging in first if needed.

        A BMC closes a session after about a minute without traffic (IPMI 2.0 section 6.12.15), so a session idle for
        longer than SESSION_IDLE_LIMIT is closed and a new one opened, rather than sending into one the BMC has
        dropped and waiting for the timeout.
        """
        session = self._session
        if session is not None and time.monotonic() - session.last_used > SESSION_IDLE_LIMIT:
            await self._drop_session()
            session = None
        if session is None:
            session = RmcpSession(self.host, self.port, self.username, self.password)
            await session.open()
            self._session = session
            self.privilege = session.privilege
            self._thresholds.clear()  # read them again in the new session (a BMC update may change them)
        return session

    async def _drop_session(self) -> None:
        """Log out and forget the session; the next call logs in again."""
        session, self._session = self._session, None
        if session is not None:
            await session.close()

    async def _run[T](self, func: Callable[[Command], Awaitable[T]]) -> T:
        """Run func(command) with the lock held, logging in first if needed."""
        async with self._lock:
            session = await self._open_session()
            try:
                return await func(session.command)
            except IpmiTimeoutError:
                await self._drop_session()  # nothing came back: the session is suspect
                raise
            except MALFORMED as error:
                raise IpmiError(f"unexpected reply from {self.host}: {error!r}") from error

    async def _optional[T, D](self, name: str, read: Callable[[], Awaitable[T]], default: D) -> T | D:
        """Run an optional read; a BMC that doesn't support it isn't asked again."""
        if name in self._unsupported:
            return default
        try:
            return await read()
        except IpmiUnsupportedError as error:
            LOGGER.debug("%s doesn't support %s (completion code %#x)", self.host, name, error.code)
            self._unsupported.add(name)
            return default
        except IpmiTimeoutError:
            raise  # the BMC stopped answering: let the whole update fail
        except IpmiError as error:
            LOGGER.debug("Reading %s from %s failed: %s", name, self.host, error)
            return default
        except MALFORMED as error:
            LOGGER.debug("Reading %s from %s gave an unexpected reply: %r", name, self.host, error)
            return default

    async def close(self) -> None:
        """Log out of the BMC."""
        async with self._lock:
            await self._drop_session()

    # --- reading ---------------------------------------------------------------------------------------------
    async def read_info(self) -> "BmcInfo":
        """Log in and read what identifies the server and the BMC (also proves the login works)."""
        return await self._run(self._read_info)

    async def _read_info(self, command: Command) -> "BmcInfo":
        manufacturer_id, product_id, firmware, ipmi_version = parse_device_id(
            await command(NETFN_APP, CMD_GET_DEVICE_ID, b"")
        )

        async def guid() -> str | None:
            return parse_guid(await command(NETFN_APP, CMD_GET_SYSTEM_GUID, b""))

        system_guid = await self._optional("guid", guid, None)
        fru = await self._optional("fru", lambda: self._read_fru(command), FruInfo())
        ipv4, mac = await self._optional("network", lambda: self._read_network(command), (None, None))
        info = BmcInfo(
            guid=system_guid,
            manufacturer_id=manufacturer_id,
            product_id=product_id,
            bmc_firmware=firmware,
            ipmi_version=ipmi_version,
            manufacturer=fru.board_manufacturer or fru.product_manufacturer,
            # The board's own name first: on a self-built server the product fields often say "To Be Filled By O.E.M."
            model=fru.board_product or fru.product_name or fru.product_model,
            serial=fru.board_serial or fru.product_serial or fru.chassis_serial,
            asset_tag=fru.product_asset_tag,
            bios_version=await self._optional("bios_version", lambda: self._read_bios_version(command), None),
            ipv4_address=ipv4,
            mac_address=mac,
        )
        self.info = info
        return info

    async def _read_fru(self, command: Command) -> FruInfo:
        """FRU 0, the board's (Get FRU Inventory Area Info, then Read FRU Data for the header and each area)."""
        area = await command(NETFN_STORAGE, CMD_GET_FRU_INFO, b"\x00")
        size = min(struct.unpack_from("<H", area)[0], MAX_FRU_SIZE)
        words = bool(area[2] & 0x01)  # a few old BMCs count in 16-bit words
        image = bytearray(size)
        read: set[int] = set()

        async def fetch(start: int, length: int) -> None:
            """Read bytes start..start+length into image (once)."""
            position, end = start, min(size, start + length)
            chunk = SDR_CHUNKS[0]
            while position < end:
                if position in read:
                    position += 1
                    continue
                count = min(chunk, end - position)
                offset = position // 2 if words else position
                try:
                    reply = await command(
                        NETFN_STORAGE,
                        CMD_READ_FRU,
                        bytes([0, offset & 0xFF, offset >> 8, count // 2 if words else count]),
                    )
                except IpmiError as error:
                    if error.code in (CODE_CANNOT_RETURN_BYTES, 0xC7, 0xC8) and chunk > SDR_CHUNKS[-1]:
                        chunk = SDR_CHUNKS[-1]
                        continue
                    raise
                got = bytes(reply[1 : 1 + (reply[0] * 2 if words else reply[0])])
                if not got:
                    raise ValueError("an empty FRU read")
                image[position : position + len(got)] = got[: end - position]
                read.update(range(position, position + len(got)))
                position += len(got)

        await fetch(0, HEADER_SIZE)
        for start in area_offsets(bytes(image[:HEADER_SIZE])):
            if start and start + 2 <= size:
                await fetch(start, 2)
                await fetch(start, image[start + 1] * 8)
        return parse_fru(bytes(image))

    async def _read_network(self, command: Command) -> tuple[str | None, str | None]:
        """The BMC's own IPv4 address and MAC address, on the channel this session uses."""
        channel = (await command(NETFN_APP, CMD_GET_CHANNEL_INFO, bytes([CURRENT_CHANNEL])))[0] & 0x0F

        async def parameter(number: int) -> bytes:
            return await command(NETFN_TRANSPORT, CMD_GET_LAN_CONFIG, bytes([channel, number, 0, 0]))

        ip = await parameter(LAN_PARAMETER_IP)
        try:
            netmask: bytes | None = await parameter(LAN_PARAMETER_NETMASK)
        except IpmiUnsupportedError:
            netmask = None
        return parse_lan(ip, netmask, await parameter(LAN_PARAMETER_MAC))

    async def _read_bios_version(self, command: Command) -> str | None:
        """The BIOS version, if the BIOS told the BMC (Get System Info Parameters, parameter 1)."""
        blocks = [await command(NETFN_APP, CMD_GET_SYSTEM_INFO, bytes([0, 1, 0, 0]))]
        if len(blocks[0]) >= 4:
            needed = blocks[0][3] - 14  # block 0 holds up to 14 characters, every later block 16
            selector = 1
            while needed > 0 and selector < 16:
                blocks.append(await command(NETFN_APP, CMD_GET_SYSTEM_INFO, bytes([0, 1, selector, 0])))
                needed -= 16
                selector += 1
        return parse_system_firmware(blocks)

    async def read(self, slow: bool) -> "BmcData":
        """Read everything for one update. `slow` also refreshes what rarely changes (power-on hours, network)."""
        return await self._run(lambda command: self._read(command, slow))

    async def _read(self, command: Command, slow: bool) -> "BmcData":
        if self.info is None:
            await self._read_info(command)
        chassis = parse_chassis_status(await command(NETFN_CHASSIS, CMD_GET_CHASSIS_STATUS, b""))
        # A BMC with no sensor repository (or one this BMC refuses) still gives power state and controls.
        no_readings: dict[str, Reading] = {}
        readings = await self._optional("sdr", lambda: self._read_sensors(command), no_readings)
        problems = [
            f"{reading.name}: {', '.join(reading.states) or reading.health}"
            for reading in readings.values()
            if reading.health != "ok"
        ]
        health = worst([reading.health for reading in readings.values()])

        if slow or not self._slow:

            async def poh() -> float:
                return parse_poh(await command(NETFN_CHASSIS, CMD_GET_POH_COUNTER, b""))

            self._slow["poh"] = await self._optional("poh", poh, None)
            ipv4, mac = await self._optional("network", lambda: self._read_network(command), (None, None))
            self._slow["ipv4"], self._slow["mac"] = ipv4, mac

        async def boot() -> tuple[str | None, bool | None]:
            reply = await command(NETFN_CHASSIS, CMD_GET_BOOT_OPTIONS, bytes([BOOT_FLAGS_PARAMETER, 0, 0]))
            return parse_boot_options(reply)

        async def dcmi_power() -> float | None:
            reply = await command(NETFN_DCMI, CMD_DCMI_GET_POWER_READING, bytes([DCMI_GROUP, 1, 0, 0]))
            return parse_dcmi_power(reply)

        boot_device, boot_persistent = await self._optional("boot", boot, (None, None))
        return BmcData(
            chassis=chassis,
            readings=readings,
            health=health,
            health_problems=problems,
            sel=await self._optional("sel", lambda: self._read_sel(command), None),
            power_on_hours=self._slow["poh"],
            power_watts=await self._optional("dcmi_power", dcmi_power, None),
            boot_device=boot_device,
            boot_persistent=boot_persistent if boot_device else None,
            fans=await self._optional("asrock_fans", lambda: self._read_fans(command, readings), None),
            ipv4_address=self._slow["ipv4"],
            mac_address=self._slow["mac"],
        )

    # --- sensors ---------------------------------------------------------------------------------------------
    async def _read_sdr(self, command: Command) -> list[SensorRecord]:
        """The sensors in the BMC's SDR repository, read again only when the repository has changed."""
        repository = await command(NETFN_STORAGE, CMD_GET_SDR_REPOSITORY_INFO, b"")
        key = bytes(repository[1:3] + repository[5:13])  # record count, last addition and erase times
        if key == self._sdr_key:
            return self._sensors
        sensors: list[SensorRecord] = []
        reservation = await self._reserve(command, CMD_RESERVE_SDR)
        record_id, seen = 0, set[int]()
        while record_id != LAST_RECORD and len(seen) < MAX_SDR_RECORDS:
            seen.add(record_id)
            for attempt in range(3):
                try:
                    next_id, record = await self._read_sdr_record(command, reservation, record_id)
                    break
                except IpmiError as error:
                    if error.code != CODE_RESERVATION_CANCELLED or attempt == 2:
                        raise
                    reservation = await self._reserve(command, CMD_RESERVE_SDR)
            try:
                sensors.extend(parse_record(record))
            except SdrError as error:
                LOGGER.debug("Skipping SDR record %#06x on %s: %s", record_id, self.host, error)
            if next_id in seen:
                break  # a repository that loops back on itself
            record_id = next_id
        self._sensors, self._sdr_key = sensors, key
        return sensors

    @staticmethod
    async def _reserve(command: Command, reserve: int) -> bytes:
        """Reserve the SDR repository or the event log; the reservation ID comes back as 2 bytes."""
        return bytes((await command(NETFN_STORAGE, reserve, b""))[:2])

    async def _read_sdr_record(self, command: Command, reservation: bytes, record_id: int) -> tuple[int, bytes]:
        """One SDR record (Get SDR), its header first, then the rest in chunks most BMCs accept."""
        request = reservation + struct.pack("<H", record_id)
        reply = await command(NETFN_STORAGE, CMD_GET_SDR, request + bytes([0, SDR_HEADER]))
        next_id = struct.unpack_from("<H", reply)[0]
        record = bytearray(reply[2 : 2 + SDR_HEADER])
        if len(record) < SDR_HEADER:
            raise SdrError("a cut-short SDR record header")
        total = SDR_HEADER + record[4]
        chunk = SDR_CHUNKS[0]
        while len(record) < total:
            count = min(chunk, total - len(record))
            try:
                reply = await command(NETFN_STORAGE, CMD_GET_SDR, request + bytes([len(record), count]))
            except IpmiError as error:
                if error.code == CODE_CANNOT_RETURN_BYTES and chunk > SDR_CHUNKS[-1]:
                    chunk = SDR_CHUNKS[-1]
                    continue
                raise
            part = reply[2 : 2 + count]
            if not part:
                raise SdrError("an empty SDR read")
            record += part
        return next_id, bytes(record)

    async def _read_sensors(self, command: Command) -> dict[str, "Reading"]:
        """Every sensor in the BMC's SDR, keyed by name (a repeated name gets " 2", " 3"...).

        One sensor at a time: a sensor the BMC won't read, or whose reading can't be decoded, is skipped instead of
        failing the others. Sensors another controller owns (they'd need bridging through the BMC) aren't read.
        """
        readings: dict[str, Reading] = {}
        for sensor in await self._read_sdr(command):
            if sensor.owner != BMC_OWNER or not sensor.name:
                continue
            try:
                reply = await command(NETFN_SENSOR, CMD_GET_SENSOR_READING, bytes([sensor.number]), sensor.lun)
                decoded = decode_reading(sensor, reply)
            except IpmiTimeoutError:
                raise  # the BMC stopped answering: let the whole update fail
            except (IpmiError, *MALFORMED) as error:
                LOGGER.debug("Skipping sensor %s on %s: %s", sensor.name, self.host, error)
                continue
            key, count = sensor.name, 1
            while key in readings:
                count += 1
                key = f"{sensor.name} {count}"
            readings[key] = Reading(
                name=decoded.name,
                sensor_type=decoded.sensor_type,
                unit=decoded.unit,
                value=decoded.value,
                states=decoded.states,
                health=decoded.health,
                available=decoded.available,
                thresholds=await self._sensor_thresholds(command, sensor),
                numeric=decoded.numeric,
            )
        return readings

    async def _sensor_thresholds(self, command: Command, sensor: SensorRecord) -> dict[str, float]:
        """A sensor's limits (upper critical...), read the first time it's seen in a session: they rarely change."""
        key = (sensor.lun, sensor.number)
        if key in self._thresholds:
            return self._thresholds[key]
        limits: dict[str, float] = {}
        if sensor.readable_thresholds:
            try:
                reply = await command(NETFN_SENSOR, CMD_GET_SENSOR_THRESHOLDS, bytes([sensor.number]), sensor.lun)
                limits = decode_thresholds(sensor, reply)
            except IpmiTimeoutError:
                raise
            except (IpmiError, *MALFORMED) as error:
                LOGGER.debug("No thresholds for sensor %s on %s: %s", sensor.name, self.host, error)
        self._thresholds[key] = limits
        return limits

    # --- the event log ---------------------------------------------------------------------------------------
    async def _read_sel(self, command: Command) -> "SelState":
        """The event log's size, and its entries when it has changed since the last read.

        Get SEL Info is one small request; entries are only fetched (one request each) when the count or the last
        addition or erase time has changed, and then only the ones after the newest already read, unless the log was
        cleared since.
        """
        entries, free, added, erased = parse_sel_info(await command(NETFN_STORAGE, CMD_GET_SEL_INFO, b""))
        key = (entries, added, erased)
        new_events: list[dict[str, Any]] = []
        if key != self._sel_key:
            # How far the BMC's clock is off, so event times come out right whatever time zone the BMC keeps
            bmc_now = struct.unpack_from("<I", await command(NETFN_STORAGE, CMD_GET_SEL_TIME, b""))[0]
            clock_offset = time.time() - bmc_now
            # The same log as last time (not erased since): only the entries after the newest one already read
            incremental = self._sel_key is not None and self._sel_key[2] == erased and self._sel_last is not None
            records: list[SelRecord] | None = None
            if incremental:
                records = await self._read_sel_records(command, self._sel_last)
                if records is not None:
                    records = records[1:]  # the first is the newest entry already read
            if records is None:
                incremental = False
                records = await self._read_sel_records(command, None) or []
            described = []
            for record in records:
                try:
                    described.append(describe_event(record, self._sensors, clock_offset))
                except MALFORMED as error:
                    LOGGER.debug("Skipping event log entry %#06x on %s: %r", record.record_id, self.host, error)
            ids = {event["record_id"] for event in described}
            if self._sel_seen is not None:
                new_events = [event for event in described if event["record_id"] not in self._sel_seen]
            if incremental:
                self._sel_seen = (self._sel_seen or set()) | ids
                self._sel_events = (self._sel_events + described)[-SEL_KEEP:]
            else:
                self._sel_seen, self._sel_events = ids, described[-SEL_KEEP:]
            if records:
                self._sel_last = records[-1].record_id
            elif not incremental:
                self._sel_last = None
            self._sel_key = key
        return SelState(
            entries=entries, free_bytes=free, last_added=added, events=list(self._sel_events), new_events=new_events
        )

    async def _read_sel_records(self, command: Command, start: int | None) -> list[SelRecord] | None:
        """The event log's entries from record `start` (or the first), in order; None if `start` is gone."""
        record_id = 0 if start is None else start
        records: list[SelRecord] = []
        seen: set[int] = set()
        while record_id != LAST_RECORD and len(records) < MAX_SEL_RECORDS:
            try:
                request = struct.pack("<HHBB", 0, record_id, 0, 0xFF)  # no reservation: whole entries only
                reply = await command(NETFN_STORAGE, CMD_GET_SEL_ENTRY, request)
            except IpmiUnsupportedError:
                if start is not None and not records:
                    return None  # the entry we started from has gone (the log wrapped or was cleared)
                if not records:
                    return []  # an empty log answers "not present"
                raise
            next_id = struct.unpack_from("<H", reply)[0]
            data = bytes(reply[2:18])
            if len(data) == 16:
                records.append(SelRecord(struct.unpack_from("<H", data)[0], next_id, data))
            seen.add(record_id)
            if next_id in seen:
                break
            record_id = next_id
        return records

    # --- ASRock Rack fan control -----------------------------------------------------------------------------
    async def _read_fans(self, command: Command, readings: dict[str, "Reading"]) -> "FanState | None":
        """The fans' duty and mode, on ASRock Rack boards."""
        if self.info is None or not self.info.is_asrock:
            return None
        headers = fan_headers(readings)
        if not headers:
            return None
        self._fan_headers = headers
        live = list(await command(NETFN_ASROCK, ASROCK_GET_LIVE_DUTY, b""))
        if len(live) < max(headers):
            raise IpmiError(f"fan duty reply too short ({len(live)} bytes)")
        scale = self._duty_scale(live, headers)
        manual = await self._optional("asrock_fan_mode", lambda: self._read_fan_mode(command, headers), None)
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
            old_firmware = self.info is not None and self.info.bmc_firmware.startswith("1.")
            self._fan_scale = ASROCK_SCALE_X570 if "X570D4U" in model and old_firmware else ASROCK_SCALE_PERCENT
        return self._fan_scale

    @staticmethod
    async def _read_fan_mode(command: Command, headers: tuple[int, ...]) -> bool | None:
        """True when any fan is under manual control (Get Fan Mode, 0x3A 0xD9)."""
        modes = list(await command(NETFN_ASROCK, ASROCK_GET_FAN_MODE, b""))
        if len(modes) < max(headers) or any(mode > 2 for mode in modes[: max(headers)]):
            return None  # not the reply this command gives on the boards it's known from
        return any(modes[header - 1] != ASROCK_MODE_AUTO for header in headers)

    async def set_fans_auto(self) -> None:
        """Hand every fan back to the BMC's own fan curve."""

        async def apply(command: Command) -> None:
            await self._write(command, ASROCK_SET_FAN_MODE, [ASROCK_MODE_AUTO] * ASROCK_FAN_SLOTS)
            self._fan_manual = False

        await self._run(apply)

    async def set_fans_manual(self) -> None:
        """Put the fans under manual control, each held at the speed it's running at now."""

        async def apply(command: Command) -> None:
            await self._make_manual(command, await self._live_duty(command))

        await self._run(apply)

    async def set_fan_duty(self, header: int, percent: float) -> None:
        """Run one fan header at a fixed duty (20-100 %), switching the fans to manual control if needed.

        The other fans keep the speed they're running at, so switching to manual doesn't change them.
        """

        async def apply(command: Command) -> None:
            if not await self._fan_manual_now(command):
                await self._make_manual(command, await self._live_duty(command))
            current = await self._live_duty(command)
            target = list(current)
            target[header - 1] = percent_to_duty(percent, self._fan_scale or ASROCK_SCALE_PERCENT)
            await self._ramp(command, current, target)

        await self._run(apply)

    async def _live_duty(self, command: Command) -> list[int]:
        """The 16 duty bytes as the fans run now, each brought into the range a write may use."""
        if self._fan_scale is None:
            raise IpmiError("fan control isn't available on this BMC")
        live = list(await command(NETFN_ASROCK, ASROCK_GET_LIVE_DUTY, b""))[:ASROCK_FAN_SLOTS]
        live += [0] * (ASROCK_FAN_SLOTS - len(live))
        return [valid_duty(value, self._fan_scale) for value in live]

    async def _fan_manual_now(self, command: Command) -> bool:
        """Whether the fans are under manual control now (as last set, when the BMC can't report it)."""
        headers = self._fan_headers or tuple(range(1, ASROCK_FAN_SLOTS + 1))
        manual = await self._optional("asrock_fan_mode", lambda: self._read_fan_mode(command, headers), None)
        return bool(self._fan_manual if manual is None else manual)

    async def _make_manual(self, command: Command, hold: list[int]) -> None:
        """Switch to manual control, then bring each fan back to `hold` (the duty it ran at under auto).

        In manual mode the BMC runs each fan at the duty last set for it, which can be far from where the fan curve
        had it, so the duty is set again straight away (in steps, where the BMC needs them).
        """
        await self._write(command, ASROCK_SET_FAN_MODE, [ASROCK_MODE_MANUAL] * ASROCK_FAN_SLOTS)
        self._fan_manual = True
        await asyncio.sleep(ASROCK_WRITE_DELAY)
        await self._ramp(command, await self._live_duty(command), hold)

    async def _ramp(self, command: Command, current: list[int], target: list[int]) -> None:
        """Take the duty bytes from `current` to `target`, in as many writes as the BMC needs."""
        for step in duty_steps(current, target, self._fan_scale or ASROCK_SCALE_PERCENT):
            await self._write(command, ASROCK_SET_FAN_DUTY, step, check=step)
            await asyncio.sleep(ASROCK_WRITE_DELAY)

    async def _write(self, command: Command, cmd: int, data: list[int], check: list[int] | None = None) -> None:
        """Send one fan write.

        These BMCs sometimes answer "unspecified error" (0xFF) to a write they did apply; when that happens, a duty
        write is read back and counts as done if the duty matches.
        """
        try:
            await command(NETFN_ASROCK, cmd, bytes(data))
        except IpmiError as error:
            if error.code != COMPLETION_UNSPECIFIED or check is None:
                raise
            await asyncio.sleep(ASROCK_WRITE_DELAY)
            if await self._live_duty(command) != [valid_duty(value, self._fan_scale or "") for value in check]:
                raise

    # --- control ---------------------------------------------------------------------------------------------
    async def power(self, action: str) -> None:
        """Power the server: on, off (immediately), shutdown (ask the OS), reset, cycle or diag (NMI).

        On and off do nothing when the server is already that way (some BMCs refuse them then).
        """

        async def apply(command: Command) -> None:
            if action in ("on", "off"):
                status = parse_chassis_status(await command(NETFN_CHASSIS, CMD_GET_CHASSIS_STATUS, b""))
                if status.power_on == (action == "on"):
                    return
            await command(NETFN_CHASSIS, CMD_CHASSIS_CONTROL, bytes([CHASSIS_CONTROLS[action]]))

        await self._run(apply)

    async def identify(self, on: bool) -> None:
        """Turn the identify LED on until turned off, or off (Chassis Identify with "force on")."""
        data = bytes([0, 1]) if on else bytes([0, 0])
        await self._run(lambda command: command(NETFN_CHASSIS, CMD_CHASSIS_IDENTIFY, data))

    async def set_restore_policy(self, policy: str) -> None:
        """What the server does when mains power comes back: always_off, previous or always_on."""
        code = {name: value for value, name in RESTORE_POLICIES.items()}[policy]
        await self._run(lambda command: command(NETFN_CHASSIS, CMD_SET_POWER_RESTORE_POLICY, bytes([code])))

    async def set_boot_device(self, device: str, persistent: bool = False) -> None:
        """The device to boot from next (or every time, if `persistent`), or "default" to clear the override.

        UEFI boot is asked for: every board this targets boots UEFI, and some ignore an override without it.
        """
        selector = BOOT_DEVICES[device]
        flags = 0 if selector == 0 else 0x80 | 0x20 | (0x40 if persistent else 0)

        async def apply(command: Command) -> None:
            # Acknowledge the boot info first (the BIOS's "seen it" bit), as ipmitool and pyghmi do
            await command(NETFN_CHASSIS, CMD_SET_BOOT_OPTIONS, bytes([BOOT_INFO_ACK_PARAMETER, 0x08]))
            await command(NETFN_CHASSIS, CMD_SET_BOOT_OPTIONS, bytes([BOOT_FLAGS_PARAMETER, flags, selector, 0, 0, 0]))

        await self._run(apply)

    async def clear_sel(self) -> None:
        """Empty the event log (Clear SEL with the reservation and "CLR", initiate erase)."""

        async def apply(command: Command) -> None:
            reservation = await self._reserve(command, CMD_RESERVE_SEL)
            await command(NETFN_STORAGE, CMD_CLEAR_SEL, reservation + b"CLR\xaa")

        await self._run(apply)

    async def reset_bmc(self) -> None:
        """Restart the BMC (Cold Reset). The server keeps running; the BMC is away for a minute or two."""

        async def apply(command: Command) -> None:
            # Many BMCs restart before they answer; that's success.
            with contextlib.suppress(IpmiTimeoutError):
                await command(NETFN_APP, CMD_COLD_RESET, b"")
            # The session ends with the restart: forget it without logging out (nobody would answer)
            session, self._session = self._session, None
            if session is not None:
                session.abandon()

        await self._run(apply)
