"""A fake BMC behind a stand-in for pyghmi, so the integration can be tested with no server.

Importing this module registers stand-ins for the parts of pyghmi the integration uses (pyghmi.ipmi.command.Command,
pyghmi.ipmi.fru.FRU, pyghmi.exceptions, pyghmi.constants). Command(bmc=host, port=port, ...) connects to the
FakeBmc registered under (host, port) in BMCS.

Two boards:
- x570d4u(): an ASRock Rack X570D4U-2L2T on BMC 1.35.00, with the sensors its BMC lists, ASRock's fan commands with
  the 30..63 duty scale and the 8-step limit, and no Get Fan Mode command (as reported for that firmware).
- generic(): a plain IPMI 2.0 board (another make) with a handful of sensors, DCMI power, and no OEM commands.
"""

from dataclasses import dataclass, field
import struct
import sys
import types


def _stub(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    return module


class IpmiException(Exception):
    def __init__(self, text="", code=0):
        super().__init__(text)
        self.ipmicode = code


class Health:
    Ok = 0
    Warning, Critical, Failed = 1, 2, 4


BMCS = {}  # (host, port) -> FakeBmc


@dataclass
class FakeSensor:
    name: str
    type: str
    units: str
    value: float | None = None
    states: list = field(default_factory=list)
    health: int = Health.Ok
    unavailable: int = 0
    needs_power: bool = False  # no reading while the server is off (CPU, DIMM and fan sensors on most boards)
    undecodable: bool = False  # a reading pyghmi's decoding trips over (as one sensor on Soul's X570D4U-2L2T did)
    missing: bool = False  # listed in the SDR, but the BMC answers "not present" (0xCB) when it's read
    # limits the BMC checks, as {"upper_critical": 85, ...}; raw bytes are the values themselves (factor 1)
    thresholds: dict = field(default_factory=dict)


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
    power_on: bool = True
    restore_policy: int = 1  # previous
    identify: int = 0
    intrusion: bool = False
    cooling_fault: bool = False
    identify_reported: bool = True
    bootdev: str = "default"
    poh_counter: int = 1234
    sel: list = field(default_factory=list)
    sel_added: int = 1_700_000_000
    sel_erased: int = 0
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
    broken_bootdev: bool = False  # give a boot options reply pyghmi's decoding trips over
    flaky_writes: bool = False  # answer 0xFF ("unspecified error") to fan duty writes, though applying them
    log: list = field(default_factory=list)  # every command: (netfn, command, data)
    power_log: list = field(default_factory=list)
    logins: int = 0

    def live_duty(self):
        return [self.fan_duty[i] if self.fan_modes[i] else self.auto_duty for i in range(16)]

    def add_event(self, record):
        record = {"record_id": len(self.sel) + 1, **record}
        self.sel.append(record)
        self.sel_added += 60
        return record


class FakeSession:
    # pyghmi's Session.initting_sessions; like pyghmi 1.6.19, a session is never taken out of it on its own
    initting_sessions = {}

    def __init__(self, bmc):
        self.bmc = bmc
        self.logged_out = False
        FakeSession.initting_sessions[(id(bmc), len(FakeSession.initting_sessions))] = self

    def logout(self):
        self.logged_out = True


class Command:
    """pyghmi.ipmi.command.Command, against a FakeBmc."""

    def __init__(self, bmc=None, userid=None, password=None, port=623, **kwargs):
        fake = BMCS.get((bmc, port))
        if fake is None or not fake.reachable:
            raise IpmiException("timeout")  # what pyghmi raises when nothing answers (no completion code)
        if userid != fake.username:
            raise IpmiException("Unauthorized name")
        if password != fake.password:
            raise IpmiException("Incorrect password provided")
        fake.logins += 1
        self.fake = fake
        self.ipmi_session = FakeSession(fake)

    def _check(self):
        if not self.fake.reachable or self.ipmi_session.logged_out:
            raise IpmiException("Session no longer connected")

    # --- raw commands ---------------------------------------------------------------------------------------
    def xraw_command(self, netfn, command, bridge_request=(), data=(), **kwargs):
        self._check()
        bmc = self.fake
        data = bytes(data)
        bmc.log.append((netfn, command, data))
        reply = self._handle(bmc, netfn, command, data)
        return {"netfn": netfn + 1, "command": command, "code": 0, "data": bytearray(reply)}

    def _handle(self, bmc, netfn, command, data):
        if (netfn, command) == (0x06, 0x01):  # Get Device ID
            major, minor, aux = bmc.firmware
            mid, pid = bmc.manufacturer_id, bmc.product_id
            return bytes(
                [0x20, 0x01, major, minor, 0x02, 0xBF, mid & 0xFF, (mid >> 8) & 0xFF, mid >> 16, pid & 0xFF, pid >> 8]
            ) + bytes([aux, 0, 0, 0])
        if (netfn, command) == (0x06, 0x37):
            return bmc.guid
        if (netfn, command) == (0x06, 0x59):  # Get System Info Parameters
            if bmc.bios_version is None:
                raise IpmiException("Parameter not supported", 0x80)
            text = bmc.bios_version.encode()
            selector = data[2]
            if selector == 0:
                return bytes([0x11, 0, 0, len(text)]) + text[:14].ljust(14, b"\0")
            chunk = text[14 + (selector - 1) * 16 : 14 + selector * 16]
            return bytes([0x11, selector]) + chunk.ljust(16, b"\0")
        if (netfn, command) == (0x06, 0x02):  # Cold Reset: the BMC restarts before answering
            raise IpmiException("timeout")
        if (netfn, command) == (0x00, 0x01):  # Get Chassis Status
            power = int(bmc.power_on) | (bmc.restore_policy << 5)
            misc = int(bmc.intrusion) | (int(bmc.cooling_fault) << 3)
            if bmc.identify_reported:
                misc |= 0x40 | (bmc.identify << 4)
            return bytes([power, 0x10, misc, 0])
        if (netfn, command) == (0x00, 0x02):  # Chassis Control
            if data[0] == 0x02:
                if not bmc.power_on:
                    raise IpmiException("Command not supported in present state", 0xD5)
                bmc.power_log.append("cycle")
            return b""
        if (netfn, command) == (0x00, 0x04):
            bmc.identify = 2 if data[1] else 0
            return b""
        if (netfn, command) == (0x00, 0x06):
            bmc.restore_policy = data[0]
            return bytes([0b111])
        if (netfn, command) == (0x00, 0x0F):
            return bytes([60]) + struct.pack("<I", bmc.poh_counter)
        if (netfn, command) == (0x0A, 0x40):  # Get SEL Info
            return bytes([0x51]) + struct.pack("<HHII", len(bmc.sel), 8000, bmc.sel_added, bmc.sel_erased) + b"\x0f"
        if (netfn, command) == (0x0A, 0x42):
            return b"\x34\x12"
        if (netfn, command) == (0x0A, 0x47):  # Clear SEL
            if data != b"\x34\x12CLR\xaa":
                raise IpmiException("Invalid data field in request", 0xCC)
            bmc.sel.clear()
            bmc.sel_erased = bmc.sel_added + 1
            return b"\x01"
        if (netfn, command) == (0x2C, 0x02):  # DCMI power reading
            if bmc.dcmi_watts is None:
                raise IpmiException("Invalid command", 0xC1)
            return bytes([0xDC]) + struct.pack("<HHHH", bmc.dcmi_watts, 50, 300, 120) + bytes(8) + bytes([0x40])
        if netfn == 0x3A and bmc.asrock:
            return self._asrock(bmc, command, data)
        raise IpmiException("Invalid command", 0xC1)

    def _asrock(self, bmc, command, data):
        low, high = (30, 63) if bmc.fan_scale == "x570" else (20, 100)
        if command == 0xDA:
            return bytes(bmc.live_duty())
        if command == 0xD7:
            return bytes(bmc.fan_duty)
        if command == 0xD9:
            if not bmc.fan_mode_command:
                raise IpmiException("Invalid command", 0xC1)
            return bytes(bmc.fan_modes)
        if command == 0xD8:
            if len(data) != 16:
                raise IpmiException("Request data length invalid", 0xC7)
            bmc.fan_modes = list(data)
            return b""
        if command == 0xD6:
            if len(data) != 16 or any(not low <= value <= high for value in data):
                raise IpmiException("Invalid data field in request", 0xCC)
            if bmc.fan_scale == "x570":
                current = bmc.live_duty()
                if any(abs(new - old) > 8 for new, old in zip(data, current)):
                    raise IpmiException("Invalid data field in request", 0xCC)
            bmc.fan_duty = list(data)
            if bmc.flaky_writes:
                raise IpmiException("Unspecified error", 0xFF)
            return b""
        raise IpmiException("Invalid command", 0xC1)

    # --- pyghmi helpers -------------------------------------------------------------------------------------
    def init_sdr(self):
        self._check()
        if self.fake.no_sdr:
            raise IpmiException("Invalid command", 0xC1)
        self._sdr = FakeSdr(self.fake.sensors)

    def oem_init(self):
        self._oem = types.SimpleNamespace(get_sensor_data=lambda: iter(()))  # pyghmi's generic handler: none

    def raw_command(self, netfn, command, bridge_request=(), data=(), rslun=0, **kwargs):
        """pyghmi's raw_command: errors come back in the reply rather than raised. Only Get Sensor Reading."""
        if not self.fake.reachable or self.ipmi_session.logged_out:
            return {"error": "timeout", "code": 0xFFFF}
        if netfn == 0x04 and command == 0x27:  # Get Sensor Thresholds
            sensor = self.fake.sensors[data[0]]
            names = ("lower_non_critical", "lower_critical", "lower_non_recoverable", "upper_non_critical")
            names += ("upper_critical", "upper_non_recoverable")
            mask = sum(1 << bit for bit, name in enumerate(names) if name in sensor.thresholds)
            values = tuple(int(sensor.thresholds.get(name, 0)) for name in names)
            self.fake.log.append((netfn, command, tuple(data)))
            return {"netfn": netfn + 1, "command": command, "code": 0, "data": (mask, *values)}
        if (netfn, command) != (0x04, 0x2D):
            return {"error": "Invalid command", "code": 0xC1}
        sensor = self.fake.sensors[data[0]]
        if sensor.missing:
            return {"error": "Requested sensor, data, or record not present", "code": 0xCB}
        unavailable = sensor.needs_power and not self.fake.power_on
        return {"netfn": netfn + 1, "command": command, "code": 0, "data": (data[0], unavailable)}

    def set_power(self, powerstate, wait=False, bridge_request=None):
        self._check()
        bmc = self.fake
        bmc.power_log.append(powerstate)
        if powerstate == "on":
            bmc.power_on = True
        elif powerstate in ("off", "shutdown"):
            bmc.power_on = False
        return {"pendingpowerstate": powerstate}

    def get_bootdev(self):
        self._check()
        if self.fake.broken_bootdev:
            raise AssertionError  # what pyghmi's get_bootdev does with a reply it doesn't expect
        if self.fake.bootdev == "default":
            return {"bootdev": "default", "persistent": True}
        return {"bootdev": self.fake.bootdev, "persistent": False, "uefimode": True}

    def set_bootdev(self, bootdev, persist=False, uefiboot=False):
        self._check()
        names = {"network": "network", "hd": "hd", "safe": "safe", "optical": "optical", "usb": "floppy"}
        names |= {"setup": "setup", "default": "default"}
        self.fake.bootdev = names[bootdev]
        return {"bootdev": bootdev}

    def get_event_log(self, clear=False):
        self._check()
        return [dict(record) for record in self.fake.sel]

    def get_net_configuration(self, channel=None, gateway_macs=True):
        self._check()
        return {"ipv4_address": "192.0.2.20/24", "mac_address": "a8:a1:59:00:00:01", "ipv4_configuration": "Static"}


class FakeSdr:
    """pyghmi.ipmi.sdr.SDR: sensor numbers, each with its record."""

    def __init__(self, sensors):
        self.sensors = {number: FakeSensorRecord(number, sensor) for number, sensor in enumerate(sensors)}

    def get_sensor_numbers(self):
        return iter(self.sensors)


class FakeSensorRecord:
    """pyghmi.ipmi.sdr.SDREntry for one sensor."""

    def __init__(self, number, sensor):
        self.sensor_number, self.sensor_lun, self.name, self.sensor = number, 0, sensor.name, sensor
        self.has_thresholds = bool(sensor.thresholds)

    def decode_value(self, ipmicmd, value):
        return float(value)

    def decode_sensor_reading(self, ipmicmd, reading):
        if self.sensor.undecodable:
            raise TypeError("'<' not supported between instances of 'float' and 'NoneType'")
        return FakeReading(self.sensor, unavailable=bool(reading[1]))


class FakeReading:
    """pyghmi.ipmi.sdr.SensorReading."""

    def __init__(self, sensor, unavailable=False):
        self.name, self.type, self.units = sensor.name, sensor.type, sensor.units
        if unavailable:
            self.value, self.states, self.health, self.unavailable = None, [], Health.Ok, 1
        else:
            self.value, self.states, self.health = sensor.value, list(sensor.states), sensor.health
            self.unavailable = sensor.unavailable
        self.imprecision = None


class FRU:
    """pyghmi.ipmi.fru.FRU: the board's FRU 0."""

    def __init__(self, ipmicmd=None, fruid=0, sdr=None, rawdata=None):
        ipmicmd._check()
        self.info = dict(ipmicmd.fake.fru)


_stub("pyghmi")
_stub("pyghmi.exceptions", IpmiException=IpmiException, PyghmiException=Exception)
_stub("pyghmi.constants", Health=Health)
_stub("pyghmi.ipmi")
_stub("pyghmi.ipmi.command", Command=Command)
_stub("pyghmi.ipmi.fru", FRU=FRU)
sys.modules["pyghmi"].exceptions = sys.modules["pyghmi.exceptions"]
sys.modules["pyghmi"].constants = sys.modules["pyghmi.constants"]
sys.modules["pyghmi"].ipmi = sys.modules["pyghmi.ipmi"]
sys.modules["pyghmi.ipmi"].command = sys.modules["pyghmi.ipmi.command"]
sys.modules["pyghmi.ipmi"].fru = sys.modules["pyghmi.ipmi.fru"]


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


def _state(name, sensor_type, states=(), health=Health.Ok):
    return FakeSensor(name, sensor_type, "", None, list(states), health)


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
            "Board manufacturer": "ASRockRack",
            "Board product name": "X570D4U-2L2T",
            "Board serial number": "BSN123",
            "Manufacturer": "To Be Filled By O.E.M.",
            "Product name": "To Be Filled By O.E.M.",
            "Asset Number": "LAB-SRV-01",
        },
        sensors=sensors,
        bios_version="L2.22",
        asrock=True,
        sel=[
            {
                "record_id": 1,
                "timestamp": "2026-11-20T10:00:00",
                "component": "PSU1 AC lost",
                "component_type": "Power Supply",
                "event": "Power Supply AC lost",
                "severity": Health.Critical,
                "deassertion": False,
            },
        ],
    )
    BMCS[(host, port)] = bmc
    return bmc


def generic(host="192.0.2.30", port=623):
    """A plain IPMI 2.0 board from another maker: no OEM commands, DCMI power, identify state not reported."""
    sensors = [
        _t("CPU1 Temp", 55, True),
        _t("System Temp", 30),
        _fan("FANA", 3000),
        _v("12V", 12.0),
        FakeSensor("PS1 Status", "Power Supply", "", None, ["Presence detected", "Power Supply Failure detected"], 2),
        FakeSensor("Chassis Airflow", "Other", "CFM", 25.0),
    ]
    bmc = FakeBmc(
        username="ADMIN",
        password="ADMIN",
        manufacturer_id=10876,
        product_id=0x0A0B,
        firmware=(3, 0x10, 0x00),
        fru={"Board manufacturer": "Example", "Board product name": "EX-1"},
        sensors=sensors,
        guid=bytes(16),  # blank GUID: the BMC's MAC address identifies it instead
        identify_reported=False,
        dcmi_watts=118,
    )
    BMCS[(host, port)] = bmc
    return bmc
