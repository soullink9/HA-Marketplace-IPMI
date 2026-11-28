"""The BMC client (custom_components/ipmi/client.py) against fake BMCs: what it reads, the commands it sends, ASRock
Rack fan control, and how it handles errors. Needs no Home Assistant: the client doesn't use it.

Run:  python3 tests/test_client.py   (prints PASS/FAIL per check, exits non-zero if any failed)
"""

from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True  # keep __pycache__ out of the repository (and out of the release zip)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_bmc  # noqa: E402,I001  (registers the pyghmi stand-in before the client imports pyghmi)

# Import the client without running the package's __init__.py (which needs Home Assistant).
for name, path in (
    ("custom_components", ROOT / "custom_components"),
    ("custom_components.ipmi", ROOT / "custom_components" / "ipmi"),
):
    package = types.ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package
from custom_components.ipmi import client as ipmi_client, const  # noqa: E402

FAILURES = []


def check(ok, message):
    """Print one result and remember failures."""
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        FAILURES.append(message)


def raises(func, kind, code=None):
    """Whether func() raises `kind` (with IPMI completion code `code`, if given)."""
    try:
        func()
    except kind as error:
        return code is None or error.code == code
    except Exception:  # noqa: BLE001
        return False
    return False


def connect(bmc_host, username, password, port=623):
    """A client for a fake BMC."""
    return ipmi_client.IpmiClient(bmc_host, port, username, password)


def test_x570d4u():
    """Soul's board: ASRock Rack X570D4U-2L2T, BMC 1.35.00."""
    bmc = fake_bmc.x570d4u()
    client = connect("192.0.2.20", "admin", "secret")
    info = client.read_info()
    check(info.manufacturer == "ASRockRack" and info.model == "X570D4U-2L2T", f"board from the FRU ({info.model})")
    check(info.bmc_firmware == "1.35.00", f"BMC firmware shown as the web page shows it ({info.bmc_firmware})")
    check(info.bios_version == "L2.22", f"BIOS version from the system info parameters ({info.bios_version})")
    check(info.is_asrock and info.guid == "04030201-0605-0807-090a-0b0c0d0e0f10", f"ASRock board, GUID ({info.guid})")
    check(info.unique_id == info.guid, "identified by its GUID")
    check(info.asset_tag == "LAB-SRV-01", f"asset tag from the FRU ({info.asset_tag})")

    data = client.read(slow=True)
    readings = data.readings
    check(len(readings) == len(bmc.sensors), f"every SDR sensor read ({len(readings)})")
    check(readings["CPU Temp"].value == 47 and readings["CPU Temp"].kind == "numeric", "CPU Temp: 47 °C, numeric")
    check(readings["PSU1 POUT"].unit == "W" and readings["PSU1 IOUT"].unit == "A", "PSU power and current units")
    check(readings["PSU1 Status"].kind == "discrete", "PSU1 Status: a state sensor")
    check(readings["ChassisIntr"].kind == "discrete", "ChassisIntr: a state sensor")
    check(data.health == "ok" and data.health_problems == [], "healthy")
    check(data.chassis.power_on and data.chassis.restore_policy == "previous", "powered on; restore policy previous")
    check(data.chassis.identify == "off", "identify LED off")
    check(data.power_on_hours == 1234.0, f"power-on hours ({data.power_on_hours})")
    check(data.power_watts is None, "no DCMI power reading on this board")
    check(
        ipmi_client.system_power(data) == (112.0, "psu_input"),
        f"power draw: PSU1 PIN ({ipmi_client.system_power(data)})",
    )
    check(
        readings["CPU Temp"].thresholds == {"upper_non_critical": 85, "upper_critical": 95},
        f"CPU Temp's limits ({readings['CPU Temp'].thresholds})",
    )
    check(readings["PSU1 PIN"].thresholds == {}, "no limits where the BMC has none")
    check(data.boot_device == "default", "no boot override")
    check(data.ipv4_address == "192.0.2.20/24" and data.mac_address == "a8:a1:59:00:00:01", "BMC network settings")
    check(data.sel is not None and data.sel.entries == 1 and data.sel.new_events == [], "event log: 1 old entry")
    check(data.sel.events[-1]["severity"] == "critical", "event severity as a word")

    fans = data.fans
    check(fans is not None and fans.scale == const.ASROCK_SCALE_X570, "fan control: X570D4U duty scale (30..63)")
    check(fans.headers == (1, 2, 3, 4, 5, 6), f"fan headers from the FAN sensors ({fans.headers})")
    check(fans.duty[1] == 44 and fans.manual is None, f"raw 40 is 44 %; mode unknown until set ({fans.duty[1]})")

    # --- the event log -------------------------------------------------------------------------------------
    requests = len(bmc.log)
    data = client.read(slow=False)
    sel_reads = [entry for entry in bmc.log[requests:] if entry[:2] == (0x0A, 0x43)]
    check(not sel_reads and data.sel.new_events == [], "unchanged log: only Get SEL Info, no entries fetched again")
    record = bmc.add_event({"component": "CPU Temp", "event": "Upper critical threshold", "severity": 2})
    data = client.read(slow=False)
    check(
        [event["record_id"] for event in data.sel.new_events] == [record["record_id"]],
        "a new entry is reported once as new",
    )
    check(client.read(slow=False).sel.new_events == [], "…and not again")
    client.clear_sel()
    data = client.read(slow=False)
    check(bmc.sel == [] and data.sel.entries == 0, "Clear event log empties it (with the reservation and CLR)")

    # --- fan control ---------------------------------------------------------------------------------------
    bmc.log.clear()
    client.set_fan_duty(1, 100)
    writes = [data for netfn, command, data in bmc.log if (netfn, command) == (0x3A, 0xD6)]
    check(bmc.fan_modes == [1] * 16, "setting a duty switches the fans to manual (all 16 slots)")
    check(
        [write[0] for write in writes] == [48, 56, 63],
        f"100 % is raw 63, reached in steps of at most 8 ({[write[0] for write in writes]})",
    )
    check(bmc.fan_duty[1:6] == [40] * 5, "the other fans keep their speed")
    data = client.read(slow=False)
    check(data.fans.duty[1] == 100 and data.fans.manual is True, "reads back 100 %, mode manual (remembered)")
    client.set_fan_duty(2, 5)
    check(bmc.fan_duty[1] == 30, "below 20 % is held at 20 % (raw 30): the BMC refuses less")
    client.set_fan_duty(1, 20)
    check(bmc.fan_duty[0] == 30, "down from 100 % to 20 % in steps too")
    bmc.flaky_writes = True
    client.set_fan_duty(3, 50)
    check(bmc.fan_duty[2] == 42, "an 'unspecified error' answer to a write it did apply counts as done")
    bmc.flaky_writes = False
    client.set_fans_auto()
    data = client.read(slow=False)
    check(bmc.fan_modes == [0] * 16 and data.fans.manual is False, "auto hands every fan back to the BMC")
    client.set_fans_manual()
    check(bmc.fan_modes == [1] * 16 and bmc.fan_duty[:6] == [40] * 6, "manual holds each fan at its current speed")
    client.set_fans_auto()

    # --- power and chassis ---------------------------------------------------------------------------------
    client.power("shutdown")
    data = client.read(slow=False)
    check(bmc.power_log[-1] == "shutdown" and not data.chassis.power_on, "Shut down asks the OS, and the server is off")
    off = data.readings["CPU Temp"]
    check(not off.available and off.kind == "numeric", "off: CPU Temp has no reading, but is still a numeric sensor")
    check(data.readings["MB Temp"].available, "off: standby sensors still read")
    check(raises(lambda: client.power("cycle"), ipmi_client.IpmiError, 0xD5), "Power cycle while off: refused")
    client.power("on")
    check(client.read(slow=False).chassis.power_on, "Power on")
    client.power("cycle")
    check(bmc.power_log[-1] == "cycle", "Power cycle (Chassis Control 02h)")
    client.identify(True)
    check(client.read(slow=False).chassis.identify == "on", "identify LED on")
    client.identify(False)
    client.set_restore_policy("always_on")
    check(client.read(slow=False).chassis.restore_policy == "always_on", "restore policy set to always on")
    client.set_boot_device("bios_setup")
    check(client.read(slow=False).boot_device == "bios_setup", "next boot: BIOS setup")
    client.set_boot_device("removable")
    check(client.read(slow=False).boot_device == "removable", "next boot: USB")

    # --- connection trouble --------------------------------------------------------------------------------
    bmc.reachable = False
    check(raises(lambda: client.read(slow=False), ipmi_client.IpmiError), "BMC gone: the update fails")
    bmc.reachable = True
    logins = bmc.logins
    check(client.read(slow=False).chassis.power_on and bmc.logins == logins + 1, "BMC back: logs in again")
    client.reset_bmc()
    check(client.read(slow=False) is not None, "Restart BMC: no reply is fine, and the next read logs in again")
    client.close()


def test_generic():
    """Another make of board: no OEM commands, a blank GUID, a failed PSU."""
    bmc = fake_bmc.generic()
    client = connect("192.0.2.30", "ADMIN", "ADMIN")
    info = client.read_info()
    check(
        info.guid is None and info.unique_id == "mac-a8:a1:59:00:00:01",
        f"blank GUID: identified by MAC ({info.unique_id})",
    )
    check(
        not info.is_asrock and info.bmc_firmware == "3.10.00" and info.bios_version is None, "not ASRock; no BIOS info"
    )
    data = client.read(slow=True)
    check(data.fans is None, "no fan control")
    check(not any(netfn == 0x3A for netfn, _, _ in bmc.log), "never sends ASRock's OEM commands to another make")
    check(data.power_watts == 118.0, "DCMI power reading")
    check(ipmi_client.system_power(data) == (118.0, "dcmi"), "power draw: DCMI first")
    check(info.asset_tag is None, "no asset tag")
    check(data.chassis.identify is None, "identify state not reported")
    check(data.health == "critical", f"a failed PSU makes the health critical ({data.health})")
    check(any("PS1 Status" in problem for problem in data.health_problems), "…and is listed as the problem")
    check(data.readings["Chassis Airflow"].unit == "CFM", "other units come through")
    client.close()


def test_odd_bmcs():
    """A BMC with no sensor repository, and one whose replies pyghmi can't decode, still give what they can."""
    bmc = fake_bmc.generic(host="192.0.2.31")
    bmc.no_sdr = True
    bmc.broken_bootdev = True
    client = connect("192.0.2.31", "ADMIN", "ADMIN")
    data = client.read(slow=True)
    check(data.readings == {} and data.health == "ok", "no SDR: no sensors, but the update works")
    check(data.chassis.power_on and data.boot_device is None, "a boot reply pyghmi can't decode: no boot device")
    client.power("off")
    check(not client.read(slow=False).chassis.power_on, "…and the power controls still work")


def test_bad_sensors():
    """One sensor the BMC won't read, or whose reading pyghmi can't decode, is skipped; everything else still works."""
    bmc = fake_bmc.x570d4u(host="192.0.2.32")
    bad, gone = bmc.sensors[1], bmc.sensors[2]
    bad.undecodable = True
    gone.missing = True
    client = connect("192.0.2.32", "admin", "secret")
    data = client.read(slow=True)
    names = set(data.readings)
    check(
        bad.name not in names and gone.name not in names, f"the two bad sensors are skipped ({bad.name}, {gone.name})"
    )
    check(len(names) == len(bmc.sensors) - 2, f"…and every other sensor is read ({len(names)})")
    check(data.chassis.power_on and data.health == "ok", "…and the update works")

    weird = fake_bmc.FakeReading(fake_bmc.FakeSensor("Odd", "Temperature", "°C", value="n/a"))
    check(ipmi_client._reading_from(weird).value is None, "a reading that isn't a number has no value")  # noqa: SLF001


def test_login_again():
    """Logging in again after a logout, as Home Assistant does right after the config flow, and on every reload.

    Real pyghmi kept the logged-out session and handed it to the next login (tests/test_pyghmi.py checks that against
    pyghmi itself); here, the client must take it out of pyghmi's list of logins in progress when it logs out.
    """
    fake_bmc.x570d4u(host="192.0.2.33")
    flow = connect("192.0.2.33", "admin", "secret")
    flow.read_info()
    session = flow._command.ipmi_session  # noqa: SLF001
    check(session in fake_bmc.FakeSession.initting_sessions.values(), "pyghmi lists the new session as logging in")
    flow.close()
    check(session not in fake_bmc.FakeSession.initting_sessions.values(), "…and the client takes it out on logout")
    entry = connect("192.0.2.33", "admin", "secret")
    check(entry.read(slow=True).chassis.power_on, "…so the next login works")
    entry.close()


def test_login():
    """Wrong login, nothing listening."""
    fake_bmc.x570d4u(host="192.0.2.21")
    check(
        raises(lambda: connect("192.0.2.21", "admin", "wrong").read_info(), ipmi_client.IpmiAuthError),
        "wrong password: an authentication error",
    )
    check(
        raises(lambda: connect("192.0.2.21", "nobody", "secret").read_info(), ipmi_client.IpmiAuthError),
        "unknown user: an authentication error",
    )
    error = None
    try:
        connect("192.0.2.99", "admin", "secret").read_info()
    except ipmi_client.IpmiError as caught:
        error = caught
    check(
        error is not None and not isinstance(error, ipmi_client.IpmiAuthError), "nothing at that address: can't connect"
    )


def test_percent_board():
    """An ASRock Rack board whose BMC reports duty as a percentage (and has Get Fan Mode)."""
    bmc = fake_bmc.x570d4u(host="192.0.2.22")
    bmc.fru["Board product name"] = "ROMED8-2T"
    bmc.firmware = (2, 0x02, 0x00)
    bmc.fan_scale = "percent"
    bmc.fan_mode_command = True
    bmc.auto_duty = 35
    bmc.fan_duty = [100] * 16
    client = connect("192.0.2.22", "admin", "secret")
    client.read_info()
    data = client.read(slow=True)
    check(data.fans.scale == const.ASROCK_SCALE_PERCENT and data.fans.duty[1] == 35, "percent scale: 35 is 35 %")
    check(data.fans.manual is False, "mode read from the BMC (Get Fan Mode)")
    bmc.log.clear()
    client.set_fan_duty(2, 75)
    writes = [data for netfn, command, data in bmc.log if (netfn, command) == (0x3A, 0xD6)]
    check(bmc.fan_duty[1] == 75 and len(writes) == 2, "75 % in one write (after holding the others)")
    check(client.read(slow=False).fans.manual is True, "mode read back as manual")


def test_parsers():
    """Reply decoding edge cases."""
    long_bios = "American Megatrends Inc. 2.22.1282"
    first = bytes([0x11, 0, 0, len(long_bios)]) + long_bios.encode()[:14]
    second = bytes([0x11, 1]) + long_bios.encode()[14:30]
    third = bytes([0x11, 2]) + long_bios.encode()[30:].ljust(16, b"\0")
    check(ipmi_client.parse_system_firmware([first, second, third]) == long_bios, "a BIOS version over three blocks")
    check(ipmi_client.parse_guid(b"\xff" * 16) is None, "an all-ones GUID is blank")
    status = ipmi_client.parse_chassis_status(bytes([0b0100_1001, 0x01, 0b0100_1101]))
    check(
        status.power_on and status.main_power_fault and status.restore_policy == "always_on",
        "chassis status: power, fault, policy",
    )
    check(
        status.intrusion and status.drive_fault and status.cooling_fault and status.identify == "off",
        "chassis status: intrusion, drive and cooling faults",
    )
    check(status.last_power_event == ["ac_failed"], "last power event")
    steps = ipmi_client.duty_steps([63, 30], [30, 63], const.ASROCK_SCALE_X570)
    check(
        all(abs(a - b) <= 8 for prev, now in zip([[63, 30], *steps], steps) for a, b in zip(prev, now)),
        "every step changes a fan by 8 at most",
    )
    check(steps[-1] == [30, 63], "and ends at the target")
    check(
        [ipmi_client.percent_to_duty(p, const.ASROCK_SCALE_X570) for p in (0, 20, 60, 100, 150)]
        == [30, 30, 46, 63, 63],
        "percent to the X570 scale, held to 30..63",
    )
    check(
        ipmi_client.duty_to_percent(ipmi_client.percent_to_duty(73, const.ASROCK_SCALE_X570), const.ASROCK_SCALE_X570)
        in (72, 73, 74),
        "and back, within a step",
    )
    check(ipmi_client.health_name(0b110) == "failed", "the worst health bit wins")


if __name__ == "__main__":
    test_x570d4u()
    test_generic()
    test_odd_bmcs()
    test_bad_sensors()
    test_login_again()
    test_login()
    test_percent_board()
    test_parsers()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        sys.exit(1)
    print("All checks passed.")
