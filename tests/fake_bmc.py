"""Fake BMCs, so the integration can be tested with no server.

conftest.py replaces the client's RMCP+ session (custom_components/ipmi/rmcp.py RmcpSession) with FakeSession below,
which answers IPMI commands byte for byte the way the specification says, from a FakeBmc registered under
(host, port) in BMCS. So everything above the session (the client's requests, and the decoding in sdr.py, sel.py and
fru.py) runs as it does against a real BMC. The session itself is tested on its own, against a BMC speaking RMCP+ on
127.0.0.1 (test_rmcp.py).

The fake builds its sensor records, FRU and event log entries with its own small tables (below), not the
integration's, so a test also checks the integration decodes them as the specification means.

Two boards:
- x570d4u(): an ASRock Rack X570D4U-2L2T on BMC 1.35.00, with the sensors its BMC lists, ASRock's fan commands with
  the 30..63 duty scale and the 8-step limit, and no Get Fan Mode command (as reported for that firmware).
- generic(): a plain IPMI 2.0 board (another make) with a handful of sensors, DCMI power, and no OEM commands.
"""

from dataclasses import dataclass, field
import struct
import time

from custom_components.ipmi.rmcp import IpmiAuthError, IpmiTimeoutError, command_error

BMCS = {}  # (host, port) -> FakeBmc

# The fake's own tables (IPMI 2.0 tables 42-3 and 43-15)
SENSOR_TYPES = {"Temperature": 0x01, "Voltage": 0x02, "Current": 0x03, "Fan": 0x04, "Physical Security": 0x05}
SENSOR_TYPES |= {"Processor": 0x07, "Power Supply": 0x08, "Other": 0x0B}
UNIT_CODES = {"°C": 1, "V": 4, "A": 5, "W": 6, "CFM": 17, "RPM": 18}
# (sensor type, state) -> sensor-specific offset
STATE_OFFSETS = {
    ("Power Supply", "Presence detected"): 0,
    ("Power Supply", "Power Supply Failure detected"): 1,
    ("Power Supply", "Power Supply input lost (AC/DC)"): 3,
    ("Processor", "Thermal trip"): 1,
    ("Processor", "Processor automatically throttled"): 10,
    ("Physical Security", "General chassis intrusion"): 0,
}
THRESHOLDS = ("lower_non_critical", "lower_critical", "lower_non_recoverable")
THRESHOLDS += ("upper_non_critical", "upper_critical", "upper_non_recoverable")


@dataclass
class FakeSensor:
    name: str
    type: str
    units: str  # "" for a state sensor
    value: float | None = None
    states: list = field(default_factory=list)  # a state sensor's asserted states (STATE_OFFSETS)
    needs_power: bool = False  # no reading while the server is off (CPU, DIMM and fan sensors on most boards)
    undecodable: bool = False  # a reading reply too short to decode
    missing: bool = False  # listed in the SDR, but the BMC answers "not present" (0xCB) when it's read
    # limits the BMC checks, as {"upper_critical": 85, ...}
    thresholds: dict = field(default_factory=dict)

    def factors(self):
        """(M, R exponent) that encode the value and every threshold exactly in one byte."""
        values = [v for v in (self.value, *self.thresholds.values()) if v is not None]
        for exponent in (0, -1, -2, 1, 2, -3):
            for m in range(1, 64):
                step = m * 10.0**exponent
                if all(abs(v / step - round(v / step)) < 1e-6 and 0 <= round(v / step) <= 255 for v in values):
                    return m, exponent
        raise ValueError(f"can't encode {self.name}")

    def raw(self, value):
        m, exponent = self.factors()
        return round(value / (m * 10.0**exponent))


def id_string(text):
    data = text.encode("latin-1")
    return bytes([0xC0 | len(data)]) + data


def sensor_record(record_id, number, sensor):
    """A full (numeric) or compact (state) sensor record for `sensor` (tables 43-1 and 43-2)."""
    sensor_type = SENSOR_TYPES[sensor.type]
    if sensor.units:
        m, exponent = sensor.factors()
        mask = sum(1 << bit for bit, name in enumerate(THRESHOLDS) if name in sensor.thresholds)
        body = bytes([0x20, 0x00, number, 0x07, 0x01, 0x7F, 0x68 if mask else 0x60, sensor_type, 0x01])
        body += bytes(4) + bytes([mask, mask])  # event masks, then the readable and settable thresholds
        body += bytes([0x00, UNIT_CODES[sensor.units], 0x00, 0x00])  # unsigned, base unit, no modifier, linear
        body += bytes([m & 0xFF, (m >> 2) & 0xC0, 0, 0, 0, ((exponent & 0x0F) << 4)])  # M, B=0, Bexp=0, R
        body += bytes(17)  # analog flags, nominal/normal/sensor ranges, thresholds, hysteresis, reserved, OEM
        body += id_string(sensor.name)
        head = struct.pack("<HBB", record_id, 0x51, 0x01)
    else:
        body = bytes([0x20, 0x00, number, 0x07, 0x01, 0x7F, 0x40, sensor_type, 0x6F])
        body += bytes(6) + bytes([0xC0, 0, 0])  # event masks, no analog reading, no unit
        body += bytes([0x01, 0x00, 0, 0, 0, 0, 0, 0])  # sharing (one sensor), hysteresis, reserved, OEM
        body += id_string(sensor.name)
        head = struct.pack("<HBB", record_id, 0x51, 0x02)
    return head + bytes([len(body)]) + body


def fru_image(fields):
    """A FRU with a board area and a product area holding `fields` (missing ones left empty)."""

    def area(fixed, values):
        data = bytes([0x01, 0]) + fixed
        for value in values:
            data += id_string(value or "")
        data += b"\xc1"
        data += bytes((-(len(data) + 1)) % 8)
        data = data[:1] + bytes([(len(data) + 1) // 8]) + data[2:]
        return data + bytes([-sum(data) & 0xFF])

    board = area(
        bytes([0x19, 0, 0, 0]),
        [fields.get(k) for k in ("board_manufacturer", "board_product", "board_serial", "board_part", "")],
    )
    product = area(
        bytes([0x19]),
        [fields.get(k) for k in ("product_manufacturer", "product_name", "", "", "product_serial", "asset_tag", "")],
    )
    header = bytes([0x01, 0, 0, 1, 1 + len(board) // 8, 0, 0])
    header += bytes([-sum(header) & 0xFF])
    return header + board + product


@dataclass
class FakeBmc:
    username: str
    password: str
    manufacturer_id: int
    product_id: int
    firmware: tuple  # (major, minor BCD byte, aux byte)
    fru: dict
    sensors: list
    guid: bytes = bytes(range(1, 17))
    privilege: int = 4  # what the BMC gives the user: 4 Administrator, 3 Operator, 2 User
    power_on: bool = True
    restore_policy: int = 1  # previous
    identify: int = 0
    intrusion: bool = False
    cooling_fault: bool = False
    identify_reported: bool = True
    boot_selector: int = 0  # the boot flags' device selector byte (0: no override)
    boot_persistent: bool = False
    poh_counter: int = 1234
    sel: list = field(default_factory=list)  # each {"record_id", "sensor", "offset", "deasserted", "timestamp"...}
    sel_added: int = 1_700_000_000
    sel_erased: int = 0
    clock_offset: int = -3600  # how far the BMC's clock is behind (it keeps local time, an hour behind UTC)
    bios_version: str | None = None
    dcmi_watts: int | None = None
    asrock: bool = False
    fan_scale: str = "x570"  # "x570": 30..63, "percent": 20..100
    fan_mode_command: bool = False  # whether 0x3A 0xD9 (Get Fan Mode) exists
    fan_modes: list = field(default_factory=lambda: [0] * 16)
    fan_duty: list = field(default_factory=lambda: [40] * 16)  # what manual mode runs each slot at
    auto_duty: int = 40  # what the BMC's curve runs every fan at in auto mode
    reachable: bool = True
    no_sdr: bool = False  # answer "invalid command" to the SDR repository commands
    broken_bootdev: bool = False  # give a boot options reply too short to decode
    flaky_writes: bool = False  # answer 0xFF ("unspecified error") to fan duty writes, though applying them
    sdr_chunk_limit: int = 255  # the most bytes Get SDR and Read FRU Data return in one go (more: 0xCA)
    log: list = field(default_factory=list)  # every command: (netfn, command, data)
    power_log: list = field(default_factory=list)
    logins: int = 0

    def live_duty(self):
        return [self.fan_duty[i] if self.fan_modes[i] else self.auto_duty for i in range(16)]

    def now(self):
        return int(time.time()) + self.clock_offset

    def sensor_number(self, name):
        return next(index + 1 for index, sensor in enumerate(self.sensors) if sensor.name == name)

    def add_event(self, sensor, offset, deasserted=False, reading=None, threshold=None, timestamp=None):
        """Log an event from sensor `sensor` (its name) with event offset `offset`; returns the entry."""
        record_id = (self.sel[-1]["record_id"] + 1) if self.sel else 1
        record = {"record_id": record_id, "sensor": sensor, "offset": offset, "deasserted": deasserted}
        record |= {"reading": reading, "threshold": threshold, "timestamp": timestamp or self.now()}
        self.sel.append(record)
        self.sel_added += 60
        return record

    def sel_entry(self, record):
        """The 16 bytes of a system event record (table 32-1)."""
        number = self.sensor_number(record["sensor"])
        sensor = self.sensors[number - 1]
        reading_type = 0x01 if sensor.units else 0x6F
        data1 = record["offset"]
        data2 = data3 = 0xFF
        if record.get("reading") is not None:
            data1 |= 0x40
            data2 = sensor.raw(record["reading"])
        if record.get("threshold") is not None:
            data1 |= 0x10
            data3 = sensor.raw(record["threshold"])
        direction = 0x80 if record["deasserted"] else 0
        return struct.pack("<HBI", record["record_id"], 0x02, record["timestamp"]) + bytes(
            [0x20, 0x00, 0x04, SENSOR_TYPES[sensor.type], number, direction | reading_type, data1, data2, data3]
        )

    def sdr(self):
        return [sensor_record(index + 1, index + 1, sensor) for index, sensor in enumerate(self.sensors)]


class FakeSession:
    """custom_components.ipmi.rmcp.RmcpSession, against a FakeBmc."""

    def __init__(self, host, port, username, password):
        self.host, self.port, self.username, self.password = host, port, username, password
        self.bmc = None
        self.last_used = 0.0
        self.closed = False
        self.privilege = 0

    @property
    def is_open(self):
        return self.bmc is not None

    async def open(self):
        fake = BMCS.get((self.host, self.port))
        if fake is None or not fake.reachable:
            raise IpmiTimeoutError(f"no answer from the BMC at {self.host}")
        if self.username != fake.username:
            raise IpmiAuthError("the BMC refused the user name (status 0x0d)", 0x0D)
        if self.password != fake.password:
            raise IpmiAuthError("the password is wrong")
        fake.logins += 1
        self.bmc = fake
        self.privilege = fake.privilege
        self.last_used = time.monotonic()

    def abandon(self):
        self.closed = True

    async def close(self):
        self.closed = True

    async def sessionless(self, netfn, command, data=b""):
        fake = BMCS.get((self.host, self.port))
        if fake is None or not fake.reachable:
            raise IpmiTimeoutError(f"no answer from the BMC at {self.host}")
        reply = handle(fake, netfn, command, bytes(data))
        if isinstance(reply, int):
            raise command_error(netfn, command, reply)
        return reply

    async def command(self, netfn, command, data=b"", lun=0):
        bmc = self.bmc
        if bmc is None or self.closed or not bmc.reachable:
            raise IpmiTimeoutError(f"no answer from the BMC at {self.host}")
        data = bytes(data)
        bmc.log.append((netfn, command, data))
        self.last_used = time.monotonic()
        reply = handle(bmc, netfn, command, data)
        if isinstance(reply, int):
            raise command_error(netfn, command, reply)
        return reply


def handle(bmc, netfn, command, data):
    """The reply data to one command, or the completion code (int) of a failure."""
    if (netfn, command) == (0x06, 0x01):  # Get Device ID
        major, minor, aux = bmc.firmware
        mid, pid = bmc.manufacturer_id, bmc.product_id
        return bytes(
            [0x20, 0x01, major, minor, 0x02, 0xBF, mid & 0xFF, (mid >> 8) & 0xFF, mid >> 16, pid & 0xFF, pid >> 8]
        ) + bytes([aux, 0, 0, 0])
    if (netfn, command) == (0x06, 0x37):
        return bmc.guid
    if (netfn, command) == (0x06, 0x42):  # Get Channel Info: channel 1, 802.3 LAN
        return bytes([0x01, 0x04, 0x01, 0x80, 0xF2, 0x1B, 0x00, 0x00, 0x00])
    if (netfn, command) == (0x0C, 0x02):  # Get LAN Configuration Parameters
        parameters = {3: bytes([192, 0, 2, 20]), 5: bytes.fromhex("a8a159000001"), 6: bytes([255, 255, 255, 0])}
        return bytes([0x11]) + parameters[data[1]] if data[1] in parameters else 0x80
    if (netfn, command) == (0x06, 0x59):  # Get System Info Parameters
        if bmc.bios_version is None:
            return 0x80
        text = bmc.bios_version.encode()
        selector = data[2]
        if selector == 0:
            return bytes([0x11, 0, 0, len(text)]) + text[:14].ljust(14, b"\0")
        chunk = text[14 + (selector - 1) * 16 : 14 + selector * 16]
        return bytes([0x11, selector]) + chunk.ljust(16, b"\0")
    if (netfn, command) == (0x06, 0x02):  # Cold Reset: the BMC restarts before answering
        raise IpmiTimeoutError("no answer")
    if netfn == 0x00:
        return chassis(bmc, command, data)
    if netfn == 0x04:
        return sensor_command(bmc, command, data)
    if netfn == 0x0A:
        return storage(bmc, command, data)
    if (netfn, command) == (0x2C, 0x02):  # DCMI power reading
        if bmc.dcmi_watts is None:
            return 0xC1
        return bytes([0xDC]) + struct.pack("<HHHH", bmc.dcmi_watts, 50, 300, 120) + bytes(8) + bytes([0x40])
    if netfn == 0x3A and bmc.asrock:
        return asrock(bmc, command, data)
    return 0xC1


def chassis(bmc, command, data):
    if command == 0x01:  # Get Chassis Status
        power = int(bmc.power_on) | (bmc.restore_policy << 5)
        misc = int(bmc.intrusion) | (int(bmc.cooling_fault) << 3)
        if bmc.identify_reported:
            misc |= 0x40 | (bmc.identify << 4)
        return bytes([power, 0x10, misc, 0])
    if command == 0x02:  # Chassis Control
        action = {0: "off", 1: "on", 2: "cycle", 3: "reset", 4: "diag", 5: "shutdown"}[data[0]]
        if action in ("cycle", "reset", "diag") and not bmc.power_on:
            return 0xD5  # not in the present state
        bmc.power_log.append(action)
        if action == "on":
            bmc.power_on = True
        elif action in ("off", "shutdown"):
            bmc.power_on = False
        return b""
    if command == 0x04:
        bmc.identify = 2 if data[1] else 0
        return b""
    if command == 0x06:
        bmc.restore_policy = data[0]
        return bytes([0b111])
    if command == 0x08:  # Set System Boot Options
        if data[0] == 5:
            bmc.boot_selector = data[2] if data[1] & 0x80 else 0
            bmc.boot_persistent = bool(data[1] & 0x40)
        return b""
    if command == 0x09:  # Get System Boot Options, boot flags
        if bmc.broken_bootdev:
            return bytes([0x01])
        if not bmc.boot_selector:
            return bytes([0x01, 0x05, 0x00, 0x00, 0, 0, 0])
        flags = 0x80 | 0x20 | (0x40 if bmc.boot_persistent else 0)
        return bytes([0x01, 0x05, flags, bmc.boot_selector, 0, 0, 0])
    if command == 0x0F:
        return bytes([60]) + struct.pack("<I", bmc.poh_counter)
    return 0xC1


def sensor_command(bmc, command, data):
    if not 1 <= data[0] <= len(bmc.sensors):
        return 0xCB
    sensor = bmc.sensors[data[0] - 1]
    if command == 0x27:  # Get Sensor Thresholds
        mask = sum(1 << bit for bit, name in enumerate(THRESHOLDS) if name in sensor.thresholds)
        return bytes([mask, *(sensor.raw(sensor.thresholds.get(name, 0)) for name in THRESHOLDS)])
    if command != 0x2D:
        return 0xC1
    if sensor.missing:
        return 0xCB
    if sensor.undecodable:
        return bytes([0x00])
    if sensor.needs_power and not bmc.power_on:
        return bytes([0x00, 0x60, 0x00, 0x80])  # scanning enabled, reading unavailable
    if sensor.units:
        bits = 0
        for bit, name in enumerate(THRESHOLDS):
            limit = sensor.thresholds.get(name)
            if limit is not None and sensor.value is not None:
                if (bit < 3 and sensor.value <= limit) or (bit >= 3 and sensor.value >= limit):
                    bits |= 1 << bit
        return bytes([sensor.raw(sensor.value or 0), 0xC0, bits, 0x80])
    bits = sum(1 << STATE_OFFSETS[(sensor.type, state)] for state in sensor.states)
    return bytes([0x00, 0xC0, bits & 0xFF, 0x80 | (bits >> 8)])


def chunk(bmc, whole, offset, count):
    """Part of a record, as Get SDR and Read FRU Data return it; 0xCA past the BMC's limit."""
    if count > bmc.sdr_chunk_limit and count != 0xFF:
        return 0xCA
    return whole[offset : offset + count]


def storage(bmc, command, data):
    if command in (0x20, 0x22, 0x23) and bmc.no_sdr:
        return 0xC1
    if command == 0x10:  # Get FRU Inventory Area Info
        return struct.pack("<HB", len(fru_image(bmc.fru)), 0)
    if command == 0x11:  # Read FRU Data
        offset, count = struct.unpack_from("<HB", data, 1)
        part = chunk(bmc, fru_image(bmc.fru), offset, count)
        return part if isinstance(part, int) else bytes([len(part)]) + part
    if command == 0x20:  # Get SDR Repository Info
        return bytes([0x51]) + struct.pack("<HHIIB", len(bmc.sensors), 0x1000, 1_600_000_000, 0, 0x02)
    if command == 0x22:  # Reserve SDR Repository
        return b"\x01\x00"
    if command == 0x23:  # Get SDR
        _reservation, record_id, offset, count = struct.unpack_from("<HHBB", data)
        records = bmc.sdr()
        index = 0 if record_id == 0 else record_id - 1
        if index >= len(records):
            return 0xCB
        next_id = index + 2 if index + 1 < len(records) else 0xFFFF
        part = chunk(bmc, records[index], offset, count)
        return part if isinstance(part, int) else struct.pack("<H", next_id) + part
    if command == 0x40:  # Get SEL Info
        return bytes([0x51]) + struct.pack("<HHII", len(bmc.sel), 8000, bmc.sel_added, bmc.sel_erased) + b"\x0f"
    if command == 0x42:
        return b"\x34\x12"
    if command == 0x43:  # Get SEL Entry
        record_id = struct.unpack_from("<H", data, 2)[0]
        ids = [record["record_id"] for record in bmc.sel]
        if not ids or (record_id not in (0, 0xFFFF) and record_id not in ids):
            return 0xCB
        index = 0 if record_id == 0 else len(ids) - 1 if record_id == 0xFFFF else ids.index(record_id)
        next_id = ids[index + 1] if index + 1 < len(ids) else 0xFFFF
        return struct.pack("<H", next_id) + bmc.sel_entry(bmc.sel[index])
    if command == 0x47:  # Clear SEL
        if data != b"\x34\x12CLR\xaa":
            return 0xCC
        bmc.sel.clear()
        bmc.sel_erased = bmc.sel_added + 1
        return b"\x01"
    if command == 0x48:  # Get SEL Time
        return struct.pack("<I", bmc.now())
    return 0xC1


def asrock(bmc, command, data):
    low, high = (30, 63) if bmc.fan_scale == "x570" else (20, 100)
    if command == 0xDA:
        return bytes(bmc.live_duty())
    if command == 0xD7:
        return bytes(bmc.fan_duty)
    if command == 0xD9:
        if not bmc.fan_mode_command:
            return 0xC1
        return bytes(bmc.fan_modes)
    if command == 0xD8:
        if len(data) != 16:
            return 0xC7
        bmc.fan_modes = list(data)
        return b""
    if command == 0xD6:
        if len(data) != 16 or any(not low <= value <= high for value in data):
            return 0xCC
        if bmc.fan_scale == "x570":
            current = bmc.live_duty()
            if any(abs(new - old) > 8 for new, old in zip(data, current)):
                return 0xCC
        bmc.fan_duty = list(data)
        if bmc.flaky_writes:
            return 0xFF
        return b""
    return 0xC1


# ---------------------------------------------------------------------------------------------------------------
# The boards
# ---------------------------------------------------------------------------------------------------------------
def _t(name, value, needs_power=False, critical=None):
    limits = {"upper_non_critical": critical - 10, "upper_critical": critical} if critical else {}
    return FakeSensor(name, "Temperature", "°C", value, needs_power=needs_power, thresholds=limits)


def _v(name, value, needs_power=False):
    return FakeSensor(name, "Voltage", "V", value, needs_power=needs_power)


def _fan(name, rpm):
    return FakeSensor(name, "Fan", "RPM", rpm, needs_power=True)


def _state(name, sensor_type, states=()):
    return FakeSensor(name, sensor_type, "", None, list(states))


def x570d4u(host="192.0.2.20", port=623):
    """An ASRock Rack X570D4U-2L2T on BMC 1.35.00 with two PSUs on the PSU SMBus header."""
    sensors = [
        _v("3VSB", 3.38),
        _v("5VSB", 5.07),
        _v("VCPU", 1.36, True),
        _v("VSOC", 1.1, True),
        _v("VCCM", 1.2, True),
        _v("APU_VDDP", 0.9, True),
        _v("PM_VDDCR_S5", 0.78),
        _v("PM_VDD_CLDO", 0.9),
        _v("PM_VDDCR", 0.75),
        _v("BAT", 3.1),
        _v("3V", 3.34, True),
        _v("5V", 5.04, True),
        _v("12V", 12.1, True),
        _t("MB Temp", 34, critical=70),
        _t("Card Side Temp", 41),
        _t("CPU Temp", 47, True, critical=95),
        _t("X570 Temp", 52, True),
        _t("DDR4_A1_Temp", 38, True),
        _t("DDR4_B1_Temp", 37, True),
        _t("TR1", 30),
        _t("PSU1 Temp", 33),
        _fan("FAN1", 1100),
        _fan("FAN2", 1200),
        _fan("FAN3", 900),
        _fan("FAN4_1", 800),
        _fan("FAN4_2", 790),
        _fan("FAN5_1", 0),
        _fan("FAN6_1", 1400),
        FakeSensor("PSU1 VIN", "Voltage", "V", 230.0),
        FakeSensor("PSU1 IOUT", "Current", "A", 8.5),
        FakeSensor("PSU1 PIN", "Power Supply", "W", 112.0),
        FakeSensor("PSU1 POUT", "Power Supply", "W", 101.0),
        _state("PSU1 Status", "Power Supply", ["Presence detected"]),
        _state("PSU1 AC lost", "Power Supply"),
        _state("CPU_PROCHOT", "Processor"),
        _state("CPU_THERMTRIP", "Processor"),
        _state("ChassisIntr", "Physical Security"),
    ]
    bmc = FakeBmc(
        username="admin",
        password="secret",
        manufacturer_id=49622,
        product_id=0x1005,
        firmware=(1, 0x35, 0x00),
        fru={
            "board_manufacturer": "ASRockRack",
            "board_product": "X570D4U-2L2T",
            "board_serial": "BSN123",
            "product_manufacturer": "To Be Filled By O.E.M.",
            "product_name": "To Be Filled By O.E.M.",
            "asset_tag": "LAB-SRV-01",
        },
        sensors=sensors,
        bios_version="L2.22",
        asrock=True,
    )
    # PSU1 lost its input once, at 10:00 UTC on 20 November 2026 (the BMC's clock is an hour behind)
    bmc.add_event("PSU1 AC lost", 3, timestamp=1_795_168_800 + bmc.clock_offset)
    BMCS[(host, port)] = bmc
    return bmc


def generic(host="192.0.2.30", port=623):
    """A plain IPMI 2.0 board from another maker: no OEM commands, DCMI power, identify state not reported."""
    sensors = [
        _t("CPU1 Temp", 55, True),
        _t("System Temp", 30),
        _fan("FANA", 3000),
        _v("12V", 12.0),
        _state("PS1 Status", "Power Supply", ["Presence detected", "Power Supply Failure detected"]),
        FakeSensor("Chassis Airflow", "Other", "CFM", 25.0),
    ]
    bmc = FakeBmc(
        username="ADMIN",
        password="ADMIN",
        manufacturer_id=10876,
        product_id=0x0A0B,
        firmware=(3, 0x10, 0x00),
        fru={"board_manufacturer": "Example", "board_product": "EX-1"},
        sensors=sensors,
        guid=bytes(16),  # blank GUID: the BMC's MAC address identifies it instead
        identify_reported=False,
        dcmi_watts=118,
        sdr_chunk_limit=8,  # a BMC that refuses 16-byte reads
    )
    BMCS[(host, port)] = bmc
    return bmc
