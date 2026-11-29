"""The integration in a real Home Assistant, against the fake BMCs: setup, every platform, the Configure form's
groups, commands, the event log, the Home Lab dashboard's data and settings, reauthentication and diagnostics.

Needs Home Assistant 2026.11 installed (Python 3.14), so it isn't part of CI, which has no Home Assistant (see
CONTRIBUTING.md). Run it before every release:

    python3 -m pip install homeassistant==2026.11.3 home-assistant-frontend==20261028.8
    python3 tests/test_home_assistant.py

Prints PASS/FAIL per check, and exits non-zero if any failed.
"""

import asyncio
from pathlib import Path
import shutil
import socket
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_bmc  # noqa: E402,I001  (registers the pyghmi stand-in first)

from homeassistant import auth, bootstrap, config_entries, loader  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402

DOMAIN = "ipmi"
FAILURES = []
LOGIN = {"host": "192.0.2.20", "port": 623, "username": "admin", "password": "secret"}
PREFIX = "x570d4u_2l2t_192_0_2_20"  # entity IDs start with the device's name: "X570D4U-2L2T (192.0.2.20)"


def check(ok, message):
    """Print one result and remember failures."""
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        FAILURES.append(message)


async def refresh(hass, entry):
    """Poll the BMC now, as the next update would."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def state(hass, entity_id):
    """An entity's state, or None if it doesn't exist."""
    found = hass.states.get(entity_id)
    return found.state if found else None


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def start(config_dir):
    """A Home Assistant with this repository's integration in its custom_components/."""
    (Path(config_dir) / "custom_components").mkdir()
    (Path(config_dir) / "custom_components" / DOMAIN).symlink_to(ROOT / "custom_components" / DOMAIN)
    hass = HomeAssistant(config_dir)
    hass.config.skip_pip = True
    await hass.config.async_set_time_zone("UTC")
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await loader.async_get_custom_components(hass)
    await bootstrap.async_load_base_functionality(hass)
    hass.auth = await auth.auth_manager_from_config(hass, [{"type": "homeassistant"}], [])
    # The integration serves the dashboard's cards, so it needs the frontend (and with it http on a free port).
    for component, config in (
        ("homeassistant", {}),
        ("http", {"http": {"server_port": free_port()}}),
        ("frontend", {}),
    ):
        check(await async_setup_component(hass, component, config), f"{component} set up")
    await hass.async_start()
    return hass


async def test_flow_and_entities(hass):
    """Add Soul's board through the config flow, and check what appears."""
    bmc = fake_bmc.x570d4u()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    check(flow["type"] is FlowResultType.FORM and flow["step_id"] == "user", "setup form shown")
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "password": "nope"})
    check(result["errors"] == {"base": "invalid_auth"}, "wrong password: invalid_auth")
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "host": "192.0.2.99"})
    check(result["errors"] == {"base": "cannot_connect"}, "no BMC there: cannot_connect")
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)
    check(result["type"] is FlowResultType.CREATE_ENTRY, f"entry created ({result.get('reason') or result['type']})")
    check(result["title"] == "X570D4U-2L2T (192.0.2.20)", f"titled after the board ({result['title']})")
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    check(entry.state is config_entries.ConfigEntryState.LOADED, f"set up ({entry.state})")
    check(entry.unique_id == "04030201-0605-0807-090a-0b0c0d0e0f10", "identified by the system GUID")

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(again["flow_id"], LOGIN)
    check(result["reason"] == "already_configured", "the same server can't be added twice")

    expected = {
        f"sensor.{PREFIX}_cpu_temp": "47.0",
        f"sensor.{PREFIX}_fan1": "1100.0",
        f"sensor.{PREFIX}_12v": "12.1",
        f"sensor.{PREFIX}_psu1_pout": "101.0",
        f"sensor.{PREFIX}_health": "ok",
        f"sensor.{PREFIX}_fan1_duty": "44",
        f"sensor.{PREFIX}_last_event": "PSU1 AC lost: Power Supply AC lost",
        f"sensor.{PREFIX}_bios_version": "L2.22",
        f"sensor.{PREFIX}_bmc_firmware": "1.35.00",
        f"binary_sensor.{PREFIX}_powered_on": "on",
        f"binary_sensor.{PREFIX}_problem": "off",
        f"binary_sensor.{PREFIX}_chassis_intrusion": "off",
        f"binary_sensor.{PREFIX}_psu1_status": "off",
        f"binary_sensor.{PREFIX}_cpu_prochot": "off",
        f"switch.{PREFIX}_power": "on",
        f"switch.{PREFIX}_identify_led": "off",
        f"select.{PREFIX}_after_a_power_cut": "previous",
        f"select.{PREFIX}_next_boot_device": "default",
        f"button.{PREFIX}_power_cycle": "unknown",
        f"button.{PREFIX}_shut_down": "unknown",
        f"event.{PREFIX}_event_log": "unknown",
    }
    for entity_id, value in expected.items():
        check(state(hass, entity_id) == value, f"{entity_id} = {value} ({state(hass, entity_id)})")
    temperature = hass.states.get(f"sensor.{PREFIX}_cpu_temp")
    check(
        temperature.attributes.get("unit_of_measurement") == "°C"
        and temperature.attributes.get("device_class") == "temperature",
        "temperatures in °C with the temperature device class",
    )
    check(state(hass, f"select.{PREFIX}_fan_mode") is None, "fan control is hidden until chosen")
    check(state(hass, f"number.{PREFIX}_fan1_duty_control") is None, "…so are the fan duty controls")
    names = [s for s in hass.states.async_all() if s.entity_id.startswith(("sensor.", "binary_sensor.", "button."))]
    check(all(s.attributes.get("friendly_name") for s in names), "every entity has a name")
    return entry, bmc


async def test_commands(hass, entry, bmc):
    """Buttons, switches and selects reach the BMC, and the states follow."""
    await hass.services.async_call("button", "press", {"entity_id": f"button.{PREFIX}_shut_down"}, blocking=True)
    await hass.async_block_till_done()
    check(bmc.power_log[-1] == "shutdown", "Shut down asks the OS")
    check(state(hass, f"binary_sensor.{PREFIX}_powered_on") == "off", "Powered on follows")
    check(state(hass, f"sensor.{PREFIX}_cpu_temp") == "unavailable", "CPU Temp unavailable while off")
    check(state(hass, f"sensor.{PREFIX}_mb_temp") == "34.0", "MB Temp still reads (standby)")
    await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.{PREFIX}_power"}, blocking=True)
    await hass.async_block_till_done()
    check(bmc.power_on and state(hass, f"switch.{PREFIX}_power") == "on", "Power switch turns it on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.{PREFIX}_identify_led"}, blocking=True)
    check(bmc.identify == 2 and state(hass, f"switch.{PREFIX}_identify_led") == "on", "identify LED on")
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": f"select.{PREFIX}_next_boot_device", "option": "network"},
        blocking=True,
    )
    check(state(hass, f"select.{PREFIX}_next_boot_device") == "network", "next boot: network")
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": f"select.{PREFIX}_after_a_power_cut", "option": "always_on"},
        blocking=True,
    )
    check(bmc.restore_policy == 2, "after a power cut: power on")

    bmc.power_on = False
    await refresh(hass, entry)
    try:
        await hass.services.async_call("button", "press", {"entity_id": f"button.{PREFIX}_power_cycle"}, blocking=True)
        refused = False
    except Exception as error:  # noqa: BLE001
        refused = "didn't carry out" in str(error)
    check(refused, "a refused command shows the BMC's reason as an error")
    bmc.power_on = True
    await refresh(hass, entry)


async def test_event_log(hass, entry, bmc):
    """A new event log entry fires the event entity and updates Last event."""
    bmc.add_event({"component": "CPU Temp", "component_type": "Temperature", "event": "Upper critical threshold",
                   "severity": 2, "timestamp": "2026-11-26T15:00:00"})  # fmt: skip
    await refresh(hass, entry)
    event = hass.states.get(f"event.{PREFIX}_event_log")
    check(event.attributes.get("event_type") == "critical", f"event fired as critical ({event.attributes})")
    check(event.attributes.get("sensor") == "CPU Temp", "…with the sensor")
    check(state(hass, f"sensor.{PREFIX}_last_event") == "CPU Temp: Upper critical threshold", "Last event updated")
    check(state(hass, f"sensor.{PREFIX}_event_log_entries") == "2", "two entries")
    await hass.services.async_call("button", "press", {"entity_id": f"button.{PREFIX}_clear_event_log"}, blocking=True)
    check(state(hass, f"sensor.{PREFIX}_event_log_entries") == "0", "Clear event log")


async def test_groups(hass, entry, bmc):
    """The Configure form: hide temperatures, show fan control."""
    registry = er.async_get(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    groups = [
        "fans",
        "voltages",
        "power_readings",
        "status_sensors",
        "chassis_status",
        "event_log",
        "power_controls",
        "advanced_controls",
        "bmc_details",
        "fan_control",
    ]
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"scan_interval": 15, "groups": groups, "dashboard": {}}
    )
    check(result["type"] is FlowResultType.CREATE_ENTRY, "Configure form saved")
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    check(entry.runtime_data.update_interval.total_seconds() == 15, "new update interval applied")
    check(state(hass, f"sensor.{PREFIX}_cpu_temp") is None, "temperatures hidden")
    check(registry.async_get(f"sensor.{PREFIX}_cpu_temp") is None, "…and removed from the entity registry")
    check(state(hass, f"sensor.{PREFIX}_fan1") == "1100.0", "fans still shown")
    check(state(hass, f"select.{PREFIX}_fan_mode") == "unknown", "fan mode shown (unknown until set on this BMC)")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": f"number.{PREFIX}_fan1_duty_control", "value": 100}, blocking=True
    )
    check(bmc.fan_duty[0] == 63 and bmc.fan_modes == [1] * 16, "FAN1 at 100 % (raw 63), manual mode")
    check(float(state(hass, f"number.{PREFIX}_fan1_duty_control")) == 100, "duty control reads back 100")
    check(state(hass, f"select.{PREFIX}_fan_mode") == "manual", "fan mode: manual")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": f"select.{PREFIX}_fan_mode", "option": "auto"}, blocking=True
    )
    check(bmc.fan_modes == [0] * 16 and state(hass, f"select.{PREFIX}_fan_mode") == "auto", "fan mode back to auto")

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(flow["flow_id"], {"scan_interval": 30, "groups": groups[:-1] + ["temperatures"], "dashboard": {}})  # fmt: skip
    await hass.async_block_till_done()
    check(state(hass, f"sensor.{PREFIX}_cpu_temp") == "47.0", "temperatures back")
    check(state(hass, f"select.{PREFIX}_fan_mode") is None, "fan control hidden again")
    return hass.config_entries.async_entries(DOMAIN)[0]


async def test_dashboard(hass, entry):
    """The Home Lab dashboard's model, the energy sensor, and the per-server dashboard settings."""
    from custom_components.ipmi import dashboard  # noqa: PLC0415

    energy = hass.states.get(f"sensor.{PREFIX}_energy")
    check(energy is not None and energy.attributes.get("unit_of_measurement") == "kWh", "energy sensor in kWh")
    power = hass.states.get(f"sensor.{PREFIX}_power_consumption")
    check(
        power is not None and power.attributes.get("source") is not None, f"power source ({power and power.attributes})"
    )
    cpu = hass.states.get(f"sensor.{PREFIX}_cpu_temp")
    check(cpu.attributes.get("upper_critical") == 95, f"CPU Temp's critical limit ({cpu.attributes})")

    # Hide every entity, as people do to keep them off Home Assistant's automatic dashboards: still on this one
    registry = er.async_get(hass)
    own = er.async_entries_for_config_entry(registry, entry.entry_id)
    for item in own:
        registry.async_update_entity(item.entity_id, hidden_by=er.RegistryEntryHider.USER)
    model = dashboard.dashboard_model(hass)
    check(len(model["servers"]) == 1 and not model["created"], "one server in the dashboard model, not created yet")
    hidden = model["servers"][0]
    check(
        hidden["entities"].get("power_on") == f"button.{PREFIX}_power_on" and len(hidden["temperatures"]) == 8,
        f"hidden entities still on the dashboard ({len(hidden['temperatures'])} temperatures)",
    )
    for item in own:
        registry.async_update_entity(item.entity_id, hidden_by=None)
    server = model["servers"][0]
    entities = server["entities"]
    check(server["asset_tag"] == "LAB-SRV-01", f"asset tag from the board ({server['asset_tag']})")
    check(entities["power_draw"] == f"sensor.{PREFIX}_power_consumption", "power draw: IPMI's own by default")
    check(entities["energy_total"] == f"sensor.{PREFIX}_energy", "energy: IPMI's own by default")
    check(entities["cpu_temp"] == f"sensor.{PREFIX}_cpu_temp", f"CPU temperature ({entities['cpu_temp']})")
    check(entities["system_temp"] == f"sensor.{PREFIX}_mb_temp", f"system temperature ({entities['system_temp']})")
    check(entities.get("power_on") == f"button.{PREFIX}_power_on", "power on button")
    check(any(fan["name"] == "FAN1" for fan in server["fan_duty"]), "fan duties listed")
    check(server["fan_controls"] == [], "no fan controls while the Fan control group is hidden")
    check(any(t.get("upper_critical") == 70 for t in server["temperatures"]), "temperature limits listed")
    check(server["events"] == [], "no recent events after the event log was cleared")

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    options = {"scan_interval": 30, "groups": entry.options["groups"]}
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {**options, "dashboard": {"picture": "https://example.com/x.png"}}
    )
    check(result["errors"] == {"base": "picture_not_local"}, "a picture from another site is refused")
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {**options, "dashboard": {"bmc_url": "ipmi-srv-01"}}
    )
    check(result["errors"] == {"base": "bad_url"}, "a BMC web page that isn't a web address is refused")
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {**options, "dashboard": {"web_url": "javascript:alert(1)"}}
    )
    check(result["errors"] == {"base": "bad_url"}, "a Web UI address that isn't a web page is refused")
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            **options,
            "dashboard": {
                "show_on_dashboard": True,
                "power_entity": f"sensor.{PREFIX}_cpu_temp",
                "location": "Rack A, U12",
                "asset_tag": "",
                "picture": "/local/server.png",
                "order": 2.0,
                "bmc_url": "https://ipmi-srv-01.lan",
                "web_url": " https://truenas-01.lan:444 ",
            },
        },
    )
    check(result["type"] is FlowResultType.CREATE_ENTRY, "dashboard settings saved")
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    check("asset_tag" not in entry.options["dashboard"], "empty settings aren't stored")
    server = dashboard.dashboard_model(hass)["servers"][0]
    check(server["entities"]["power_draw"] == f"sensor.{PREFIX}_cpu_temp", "a chosen power entity is used")
    check(server["location"] == "Rack A, U12" and server["picture"] == "/local/server.png", "location and picture")
    check(server["asset_tag"] == "LAB-SRV-01", "the board's asset tag when none is set")
    check(server["order"] == 2 and server["bmc_url"] == "https://ipmi-srv-01.lan", "position and BMC web page")
    check(server["web_url"] == "https://truenas-01.lan:444", f"the server's own web UI ({server['web_url']})")
    device = dr.async_get(hass).async_get(server["device_id"])
    check(device.configuration_url == "https://ipmi-srv-01.lan", "the device page links to the BMC web page set")

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(flow["flow_id"], {**options, "dashboard": {"show_on_dashboard": False}})  # fmt: skip
    await hass.async_block_till_done()
    check(dashboard.dashboard_model(hass)["servers"] == [], "a server can be left off the dashboard")
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(flow["flow_id"], {**options, "dashboard": {}})
    await hass.async_block_till_done()

    script = (ROOT / "custom_components" / DOMAIN / "frontend" / "ipmi-dashboard.js").stat().st_size
    check(script > 0, "the cards are there to serve")
    return hass.config_entries.async_entries(DOMAIN)[0]


async def test_reauth_and_diagnostics(hass, entry, bmc):
    """A changed password asks for the login again; diagnostics leave out secrets."""
    from custom_components.ipmi.diagnostics import async_get_config_entry_diagnostics  # noqa: PLC0415

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diagnostics)
    check("secret" not in text and "BSN123" not in text and "192.0.2.20" not in text, "diagnostics: no secrets")
    check(diagnostics["data"]["readings"]["CPU Temp"]["value"] == 47, "diagnostics: the readings")

    bmc.password = "changed"
    entry.runtime_data.client._drop_session()  # noqa: SLF001  (a new password only matters at the next login)
    await refresh(hass, entry)
    flows = [flow for flow in hass.config_entries.flow.async_progress() if flow["context"]["source"] == "reauth"]
    check(len(flows) == 1, "reauthentication asked for")
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"username": "admin", "password": "changed"}
    )
    check(result["reason"] == "reauth_successful", f"new password accepted ({result.get('reason')})")
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    check(entry.state is config_entries.ConfigEntryState.LOADED and entry.data["password"] == "changed", "reloaded")


async def test_generic(hass):
    """Another make: a blank GUID, DCMI power, a failed PSU, no fan control."""
    fake_bmc.generic()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "192.0.2.30", "port": 623, "username": "ADMIN", "password": "ADMIN"}
    )
    await hass.async_block_till_done()
    check(result["title"] == "EX-1 (192.0.2.30)", f"second server added ({result.get('title')})")
    prefix = "ex_1_192_0_2_30"
    check(state(hass, f"sensor.{prefix}_power_consumption") == "118.0", "DCMI power consumption")
    check(state(hass, f"sensor.{prefix}_health") == "critical", "health critical (failed PSU)")
    check(state(hass, f"binary_sensor.{prefix}_ps1_status") == "on", "PS1 Status: problem")
    check(state(hass, f"binary_sensor.{prefix}_problem") == "on", "Problem on")
    check(state(hass, f"sensor.{prefix}_fana_duty") is None, "no fan duty on a non-ASRock board")
    airflow = hass.states.get(f"sensor.{prefix}_chassis_airflow")
    check(
        airflow is not None and airflow.attributes.get("device_class") == "volume_flow_rate",
        f"CFM as a volume flow rate ({airflow and airflow.state} {airflow and airflow.attributes.get('unit_of_measurement')})",
    )


async def main():
    """Run everything in one Home Assistant."""
    config_dir = tempfile.mkdtemp()
    hass = await start(config_dir)
    try:
        entry, bmc = await test_flow_and_entities(hass)
        await test_commands(hass, entry, bmc)
        await test_event_log(hass, entry, bmc)
        entry = await test_groups(hass, entry, bmc)
        entry = await test_dashboard(hass, entry)
        await test_reauth_and_diagnostics(hass, entry, bmc)
        await test_generic(hass)
        for entry in hass.config_entries.async_entries(DOMAIN):
            check(await hass.config_entries.async_unload(entry.entry_id), f"{entry.title} unloads")
    finally:
        await hass.async_stop(force=True)
        shutil.rmtree(config_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        sys.exit(1)
    print("All checks passed.")
