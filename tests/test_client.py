"""The BMC client (custom_components/ipmi/client.py) against fake BMCs: what it reads, the commands it sends, ASRock
Rack fan control, and how it handles errors. The client doesn't use Home Assistant; conftest.py points its sessions
at the fakes in fake_bmc.py.
"""

import fake_bmc

from custom_components.ipmi import client as ipmi_client, const, states


async def raises(awaitable, kind, code=None):
    """Whether awaiting `awaitable` raises `kind` (with IPMI completion code `code`, if given)."""
    try:
        await awaitable
    except kind as error:
        return code is None or error.code == code
    except Exception:  # noqa: BLE001
        return False
    return False


def connect(bmc_host, username, password, port=623):
    """A client for a fake BMC."""
    return ipmi_client.IpmiClient(bmc_host, port, username, password)


async def test_x570d4u():
    """Soul's board: ASRock Rack X570D4U-2L2T, BMC 1.35.00."""
    bmc = fake_bmc.x570d4u()
    client = connect("192.0.2.20", "admin", "secret")
    info = await client.read_info()
    assert info.manufacturer == "ASRockRack" and info.model == "X570D4U-2L2T", f"board from the FRU ({info.model})"
    assert info.bmc_firmware == "1.35.00", f"BMC firmware shown as the web page shows it ({info.bmc_firmware})"
    assert info.bios_version == "L2.22", f"BIOS version from the system info parameters ({info.bios_version})"
    assert info.is_asrock and info.guid == "04030201-0605-0807-090a-0b0c0d0e0f10", f"ASRock board, GUID ({info.guid})"
    assert info.unique_id == info.guid, "identified by its GUID"
    assert info.asset_tag == "LAB-SRV-01", f"asset tag from the FRU ({info.asset_tag})"

    data = await client.read(slow=True)
    readings = data.readings
    assert len(readings) == len(bmc.sensors), f"every SDR sensor read ({len(readings)})"
    assert readings["CPU Temp"].value == 47 and readings["CPU Temp"].kind == "numeric", "CPU Temp: 47 °C, numeric"
    assert readings["PSU1 POUT"].unit == "W" and readings["PSU1 IOUT"].unit == "A", "PSU power and current units"
    assert readings["PSU1 Status"].kind == "discrete", "PSU1 Status: a state sensor"
    assert readings["ChassisIntr"].kind == "discrete", "ChassisIntr: a state sensor"
    assert data.health == "ok" and data.health_problems == [], "healthy"
    assert data.chassis.power_on and data.chassis.restore_policy == "previous", "powered on; restore policy previous"
    assert data.chassis.identify == "off", "identify LED off"
    assert data.power_on_hours == 1234.0, f"power-on hours ({data.power_on_hours})"
    assert data.power_watts is None, "no DCMI power reading on this board"
    assert ipmi_client.system_power(data) == (112.0, "psu_input"), (
        f"power draw: PSU1 PIN ({ipmi_client.system_power(data)})"
    )
    assert readings["CPU Temp"].thresholds == {"upper_non_critical": 85, "upper_critical": 95}, (
        f"CPU Temp's limits ({readings['CPU Temp'].thresholds})"
    )
    assert readings["PSU1 PIN"].thresholds == {}, "no limits where the BMC has none"
    assert data.boot_device == "default", "no boot override"
    assert data.ipv4_address == "192.0.2.20/24" and data.mac_address == "a8:a1:59:00:00:01", "BMC network settings"
    assert data.sel is not None and data.sel.entries == 1 and data.sel.new_events == [], "event log: 1 old entry"
    first = data.sel.events[-1]
    assert first["severity"] == "critical" and first["event"] == "Power Supply input lost (AC/DC)", f"event ({first})"
    assert first["sensor"] == "PSU1 AC lost" and first["sensor_type"] == "Power Supply", f"its sensor ({first})"
    assert first["timestamp"] == "2026-11-20T10:00:00+00:00", (
        f"its time in UTC, corrected for the BMC's clock being an hour behind ({first['timestamp']})"
    )

    fans = data.fans
    assert fans is not None and fans.scale == const.ASROCK_SCALE_X570, "fan control: X570D4U duty scale (30..63)"
    assert fans.headers == (1, 2, 3, 4, 5, 6), f"fan headers from the FAN sensors ({fans.headers})"
    assert fans.duty[1] == 44 and fans.manual is None, f"raw 40 is 44 %; mode unknown until set ({fans.duty[1]})"

    # --- the event log -------------------------------------------------------------------------------------
    requests = len(bmc.log)
    data = await client.read(slow=False)
    sel_reads = [entry for entry in bmc.log[requests:] if entry[:2] == (0x0A, 0x43)]
    assert not sel_reads and data.sel.new_events == [], "unchanged log: only Get SEL Info, no entries fetched again"
    record = bmc.add_event("CPU Temp", 9, reading=96, threshold=95)  # upper critical going high
    data = await client.read(slow=False)
    assert [event["record_id"] for event in data.sel.new_events] == [record["record_id"]], (
        "a new entry is reported once as new"
    )
    event = data.sel.new_events[0]
    assert event["sensor"] == "CPU Temp" and event["event"] == "Upper critical going high", f"decoded ({event})"
    assert event["severity"] == "critical" and event["details"] == "reading 96 °C, threshold 95 °C", (
        f"severity, and the reading and threshold in the sensor's unit ({event})"
    )
    requests = len(bmc.log)
    assert (await client.read(slow=False)).sel.new_events == [], "…and not again"
    record = bmc.add_event("CPU Temp", 9, deasserted=True)
    data = await client.read(slow=False)
    sel_reads = [entry for entry in bmc.log[requests:] if entry[:2] == (0x0A, 0x43)]
    assert len(sel_reads) == 2, f"only the newest known entry and the new one are fetched ({len(sel_reads)})"
    assert [event["record_id"] for event in data.sel.new_events] == [record["record_id"]], "the new one is reported"
    assert data.sel.new_events[0]["deasserted"] and data.sel.new_events[0]["severity"] == "ok", "cleared: ok"
    assert [event["record_id"] for event in data.sel.events] == [1, 2, 3], "every entry kept, oldest first"
    await client.clear_sel()
    data = await client.read(slow=False)
    assert bmc.sel == [] and data.sel.entries == 0, "Clear event log empties it (with the reservation and CLR)"

    # --- fan control ---------------------------------------------------------------------------------------
    bmc.log.clear()
    await client.set_fan_duty(1, 100)
    writes = [data for netfn, command, data in bmc.log if (netfn, command) == (0x3A, 0xD6)]
    assert bmc.fan_modes == [1] * 16, "setting a duty switches the fans to manual (all 16 slots)"
    assert [write[0] for write in writes] == [48, 56, 63], (
        f"100 % is raw 63, reached in steps of at most 8 ({[write[0] for write in writes]})"
    )
    assert bmc.fan_duty[1:6] == [40] * 5, "the other fans keep their speed"
    data = await client.read(slow=False)
    assert data.fans.duty[1] == 100 and data.fans.manual is True, "reads back 100 %, mode manual (remembered)"
    await client.set_fan_duty(2, 5)
    assert bmc.fan_duty[1] == 30, "below 20 % is held at 20 % (raw 30): the BMC refuses less"
    await client.set_fan_duty(1, 20)
    assert bmc.fan_duty[0] == 30, "down from 100 % to 20 % in steps too"
    bmc.flaky_writes = True
    await client.set_fan_duty(3, 50)
    assert bmc.fan_duty[2] == 42, "an 'unspecified error' answer to a write it did apply counts as done"
    bmc.flaky_writes = False
    await client.set_fans_auto()
    data = await client.read(slow=False)
    assert bmc.fan_modes == [0] * 16 and data.fans.manual is False, "auto hands every fan back to the BMC"
    await client.set_fans_manual()
    assert bmc.fan_modes == [1] * 16 and bmc.fan_duty[:6] == [40] * 6, "manual holds each fan at its current speed"
    await client.set_fans_auto()

    # --- power and chassis ---------------------------------------------------------------------------------
    await client.power("shutdown")
    data = await client.read(slow=False)
    assert bmc.power_log[-1] == "shutdown" and not data.chassis.power_on, "Shut down asks the OS, and the server is off"
    off = data.readings["CPU Temp"]
    assert not off.available and off.kind == "numeric", "off: CPU Temp has no reading, but is still a numeric sensor"
    assert data.readings["MB Temp"].available, "off: standby sensors still read"
    assert await raises(client.power("cycle"), ipmi_client.IpmiError, 0xD5), "Power cycle while off: refused"
    await client.power("on")
    assert (await client.read(slow=False)).chassis.power_on, "Power on"
    await client.power("cycle")
    assert bmc.power_log[-1] == "cycle", "Power cycle (Chassis Control 02h)"
    await client.identify(True)
    assert (await client.read(slow=False)).chassis.identify == "on", "identify LED on"
    await client.identify(False)
    await client.set_restore_policy("always_on")
    assert (await client.read(slow=False)).chassis.restore_policy == "always_on", "restore policy set to always on"
    await client.set_boot_device("bios_setup")
    assert (await client.read(slow=False)).boot_device == "bios_setup", "next boot: BIOS setup"
    await client.set_boot_device("removable")
    assert (await client.read(slow=False)).boot_device == "removable", "next boot: USB"

    # --- connection trouble --------------------------------------------------------------------------------
    bmc.reachable = False
    assert await raises(client.read(slow=False), ipmi_client.IpmiError), "BMC gone: the update fails"
    bmc.reachable = True
    logins = bmc.logins
    assert (await client.read(slow=False)).chassis.power_on and bmc.logins == logins + 1, "BMC back: logs in again"
    await client.reset_bmc()
    assert (await client.read(slow=False)) is not None, "Restart BMC: no reply is fine, and the next read logs in again"
    await client.close()


async def test_generic():
    """Another make of board: no OEM commands, a blank GUID, a failed PSU."""
    bmc = fake_bmc.generic()
    client = connect("192.0.2.30", "ADMIN", "ADMIN")
    info = await client.read_info()
    assert info.guid is None and info.unique_id == "mac-a8:a1:59:00:00:01", (
        f"blank GUID: identified by MAC ({info.unique_id})"
    )
    assert not info.is_asrock and info.bmc_firmware == "3.10.00" and info.bios_version is None, (
        "not ASRock; no BIOS info"
    )
    data = await client.read(slow=True)
    assert data.fans is None, "no fan control"
    assert not any(netfn == 0x3A for netfn, _, _ in bmc.log), "never sends ASRock's OEM commands to another make"
    assert data.power_watts == 118.0, "DCMI power reading"
    assert ipmi_client.system_power(data) == (118.0, "dcmi"), "power draw: DCMI first"
    assert info.asset_tag is None, "no asset tag"
    assert data.chassis.identify is None, "identify state not reported"
    assert data.health == "critical", f"a failed PSU makes the health critical ({data.health})"
    assert any("PS1 Status" in problem for problem in data.health_problems), "…and is listed as the problem"
    assert data.readings["Chassis Airflow"].unit == "CFM", "other units come through"
    await client.close()


async def test_odd_bmcs():
    """A BMC with no sensor repository, and one whose replies can't be decoded, still give what they can."""
    bmc = fake_bmc.generic(host="192.0.2.31")
    bmc.no_sdr = True
    bmc.broken_bootdev = True
    client = connect("192.0.2.31", "ADMIN", "ADMIN")
    data = await client.read(slow=True)
    assert data.readings == {} and data.health == "ok", "no SDR: no sensors, but the update works"
    assert data.chassis.power_on and data.boot_device is None, "a boot reply that can't be decoded: no boot device"
    await client.power("off")
    assert not (await client.read(slow=False)).chassis.power_on, "…and the power controls still work"


async def test_bad_sensors():
    """One sensor the BMC won't read, or whose reading can't be decoded, is skipped; everything else still works."""
    bmc = fake_bmc.x570d4u(host="192.0.2.32")
    bad, gone = bmc.sensors[1], bmc.sensors[2]
    bad.undecodable = True
    gone.missing = True
    client = connect("192.0.2.32", "admin", "secret")
    data = await client.read(slow=True)
    names = set(data.readings)
    assert bad.name not in names and gone.name not in names, (
        f"the two bad sensors are skipped ({bad.name}, {gone.name})"
    )
    assert len(names) == len(bmc.sensors) - 2, f"…and every other sensor is read ({len(names)})"
    assert data.chassis.power_on and data.health == "ok", "…and the update works"


async def test_login_again():
    """Logging out and in again, as Home Assistant does right after the config flow, and on every reload; and a
    session that sat idle longer than the BMC keeps one is replaced before it's used."""
    bmc = fake_bmc.x570d4u(host="192.0.2.33")
    flow = connect("192.0.2.33", "admin", "secret")
    await flow.read_info()
    session = flow._session  # noqa: SLF001
    await flow.close()
    assert session.closed and flow._session is None, "closing logs out"  # noqa: SLF001
    entry = connect("192.0.2.33", "admin", "secret")
    assert (await entry.read(slow=True)).chassis.power_on, "…and the next login works"
    logins = bmc.logins
    entry._session.last_used -= const.SESSION_IDLE_LIMIT + 1  # noqa: SLF001
    await entry.read(slow=False)
    assert bmc.logins == logins + 1, "an idle session is replaced by a new login"
    await entry.close()


async def test_login():
    """Wrong login, nothing listening."""
    fake_bmc.x570d4u(host="192.0.2.21")
    assert await raises(connect("192.0.2.21", "admin", "wrong").read_info(), ipmi_client.IpmiAuthError), (
        "wrong password: an authentication error"
    )
    assert await raises(connect("192.0.2.21", "nobody", "secret").read_info(), ipmi_client.IpmiAuthError), (
        "unknown user: an authentication error"
    )
    error = None
    try:
        await connect("192.0.2.99", "admin", "secret").read_info()
    except ipmi_client.IpmiError as caught:
        error = caught
    assert error is not None and not isinstance(error, ipmi_client.IpmiAuthError), (
        "nothing at that address: can't connect"
    )


async def test_percent_board():
    """An ASRock Rack board whose BMC reports duty as a percentage (and has Get Fan Mode)."""
    bmc = fake_bmc.x570d4u(host="192.0.2.22")
    bmc.fru["board_product"] = "ROMED8-2T"
    bmc.firmware = (2, 0x02, 0x00)
    bmc.fan_scale = "percent"
    bmc.fan_mode_command = True
    bmc.auto_duty = 35
    bmc.fan_duty = [100] * 16
    client = connect("192.0.2.22", "admin", "secret")
    await client.read_info()
    data = await client.read(slow=True)
    assert data.fans.scale == const.ASROCK_SCALE_PERCENT and data.fans.duty[1] == 35, "percent scale: 35 is 35 %"
    assert data.fans.manual is False, "mode read from the BMC (Get Fan Mode)"
    bmc.log.clear()
    await client.set_fan_duty(2, 75)
    writes = [data for netfn, command, data in bmc.log if (netfn, command) == (0x3A, 0xD6)]
    assert bmc.fan_duty[1] == 75 and len(writes) == 2, "75 % in one write (after holding the others)"
    assert (await client.read(slow=False)).fans.manual is True, "mode read back as manual"


async def test_parsers():
    """Reply decoding edge cases."""
    long_bios = "American Megatrends Inc. 2.22.1282"
    first = bytes([0x11, 0, 0, len(long_bios)]) + long_bios.encode()[:14]
    second = bytes([0x11, 1]) + long_bios.encode()[14:30]
    third = bytes([0x11, 2]) + long_bios.encode()[30:].ljust(16, b"\0")
    assert ipmi_client.parse_system_firmware([first, second, third]) == long_bios, "a BIOS version over three blocks"
    assert ipmi_client.parse_guid(b"\xff" * 16) is None, "an all-ones GUID is blank"
    status = ipmi_client.parse_chassis_status(bytes([0b0100_1001, 0x01, 0b0100_1101]))
    assert status.power_on and status.main_power_fault and status.restore_policy == "always_on", (
        "chassis status: power, fault, policy"
    )
    assert status.intrusion and status.drive_fault and status.cooling_fault and status.identify == "off", (
        "chassis status: intrusion, drive and cooling faults"
    )
    assert status.last_power_event == ["ac_failed"], "last power event"
    steps = ipmi_client.duty_steps([63, 30], [30, 63], const.ASROCK_SCALE_X570)
    assert all(abs(a - b) <= 8 for prev, now in zip([[63, 30], *steps], steps) for a, b in zip(prev, now)), (
        "every step changes a fan by 8 at most"
    )
    assert steps[-1] == [30, 63], "and ends at the target"
    assert [ipmi_client.percent_to_duty(p, const.ASROCK_SCALE_X570) for p in (0, 20, 60, 100, 150)] == [
        30,
        30,
        46,
        63,
        63,
    ], "percent to the X570 scale, held to 30..63"
    assert ipmi_client.duty_to_percent(
        ipmi_client.percent_to_duty(73, const.ASROCK_SCALE_X570), const.ASROCK_SCALE_X570
    ) in (72, 73, 74), "and back, within a step"
    assert states.worst(["warning", "failed", "critical"]) == "failed", "the worst health wins"
    assert ipmi_client.parse_lan(b"\x11" + bytes(4), None, b"\x11" + bytes(6)) == (None, None), "no address set"
    assert ipmi_client.parse_boot_options(bytes([1, 0x85, 0x80, 0x04, 0, 0, 0])) == ("default", True), (
        "boot flags locked (parameter invalid): no override"
    )
    assert ipmi_client.parse_boot_options(bytes([1, 0x05, 0xE0, 0x1C, 0, 0, 0])) == (None, True), (
        "a device IPMI has no option for (remote media): unknown"
    )
