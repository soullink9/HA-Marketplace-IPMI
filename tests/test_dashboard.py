"""The Home Lab dashboard's model (what the cards are told to show) and its per-server settings."""

from conftest import PREFIX, set_options
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi import dashboard
from custom_components.ipmi.const import DOMAIN

SERVER_KEYS = """
    entry_id device_id name host bmc_url order web_url online manufacturer model serial bmc_firmware bios_version
    ipmi_version ip_address mac_address asset_tag location picture entities temperatures fans voltages power_readings
    status chassis fan_duty fan_controls events settings_url
"""


async def test_model(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """IPMI's own data by default, and hidden entities stay on (only disabled ones drop out)."""
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, loaded.entry_id):
        registry.async_update_entity(item.entity_id, hidden_by=er.RegistryEntryHider.USER)
    model = dashboard.dashboard_model(hass)
    assert len(model["servers"]) == 1
    server = model["servers"][0]
    entities = server["entities"]
    assert entities["power_on"] == f"button.{PREFIX}_power_on"
    assert len(server["temperatures"]) == 8
    assert server["asset_tag"] == "LAB-SRV-01", "from the board's FRU"
    assert entities["power_draw"] == f"sensor.{PREFIX}_power_consumption"
    assert entities["energy_total"] == f"sensor.{PREFIX}_energy"
    assert entities["cpu_temp"] == f"sensor.{PREFIX}_cpu_temp"
    assert entities["system_temp"] == f"sensor.{PREFIX}_mb_temp"
    assert any(fan["name"] == "FAN1" for fan in server["fan_duty"])
    assert server["fan_controls"] == [], "no fan controls while the Fan control group is hidden"
    assert any(limit.get("upper_critical") == 70 for limit in server["temperatures"])


async def test_keys_the_dashboard_reads(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The dashboard is released separately, so what it already reads can't be renamed or removed."""
    model = dashboard.dashboard_model(hass)
    assert {"servers", "truenas"} <= set(model)
    assert set(SERVER_KEYS.split()) <= set(model["servers"][0]), set(SERVER_KEYS.split()) - set(model["servers"][0])


async def test_settings(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Configure → Dashboard: a chosen power entity, location, picture, position and web addresses."""
    await set_options(
        hass,
        loaded,
        {
            "dashboard": {
                "show_on_dashboard": True,
                "power_entity": f"sensor.{PREFIX}_cpu_temp",
                "location": "Rack A, U12",
                "picture": "/local/server.png",
                "order": 2.0,
                "bmc_url": "https://ipmi-srv-01.lan",
                "web_url": " https://truenas-01.lan:444 ",
            }
        },
    )
    server = dashboard.dashboard_model(hass)["servers"][0]
    assert server["entities"]["power_draw"] == f"sensor.{PREFIX}_cpu_temp"
    assert server["location"] == "Rack A, U12" and server["picture"] == "/local/server.png"
    assert server["asset_tag"] == "LAB-SRV-01", "the board's asset tag when none is set"
    assert server["order"] == 2 and server["bmc_url"] == "https://ipmi-srv-01.lan"
    assert server["web_url"] == "https://truenas-01.lan:444"
    device = dr.async_get(hass).async_get(server["device_id"])
    assert device.configuration_url == "https://ipmi-srv-01.lan", "the device page links to the BMC web page"

    await set_options(hass, loaded, {"dashboard": {"show_on_dashboard": False}})
    assert dashboard.dashboard_model(hass)["servers"] == [], "a server can be left off the dashboard"


async def test_websocket(hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client) -> None:
    """The cards ask for the model over the websocket, as an admin."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/dashboard"})
    reply = await client.receive_json()
    assert reply["success"], reply
    assert reply["result"]["servers"][0]["entities"]["cpu_temp"] == f"sensor.{PREFIX}_cpu_temp"


async def test_websocket_settings(hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client) -> None:
    """The cards save (or clear) a TrueNAS web address."""
    client = await hass_ws_client(hass)
    url = {"type": f"{DOMAIN}/dashboard/truenas_url", "entry_id": "nas"}
    await client.send_json_auto_id({**url, "url": "ftp://nas"})
    reply = await client.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"
    await client.send_json_auto_id({**url, "url": " https://nas.lan "})
    assert (await client.receive_json())["result"] == {"url": "https://nas.lan"}
    await client.send_json_auto_id({**url, "url": ""})
    assert (await client.receive_json())["result"] == {"url": None}


async def test_truenas_apps(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """TrueNAS Apps' apps, pools and system entities, read from its entities' unique IDs."""
    nas = MockConfigEntry(domain=dashboard.TRUENAS, title="NAS", data={"host": "nas.lan"})
    nas.add_to_hass(hass)
    nas.mock_state(hass, ConfigEntryState.LOADED)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    system = devices.async_get_or_create(config_entry_id=nas.entry_id, identifiers={(dashboard.TRUENAS, nas.entry_id)})
    app = devices.async_get_or_create(
        config_entry_id=nas.entry_id, identifiers={(dashboard.TRUENAS, f"{nas.entry_id}_plex")}, name="Plex"
    )

    def add(key: str, device: dr.DeviceEntry, domain: str = "sensor") -> str:
        item = entities.async_get_or_create(
            domain, dashboard.TRUENAS, f"{nas.entry_id}_{key}", config_entry=nas, device_id=device.id
        )
        return item.entity_id

    status = add("plex_status", app)
    add("plex_unknown", app)
    cpu = add("cpu", system)
    add("pool_tank", system)
    add("interface_eno1_rx", system)
    model = dashboard.dashboard_model(hass)["truenas"]
    assert len(model) == 1 and model[0]["web_url"] == "https://nas.lan"
    assert model[0]["apps"][0]["name"] == "Plex" and model[0]["apps"][0]["status"] == status
    assert model[0]["system"]["cpu"] == cpu
    assert model[0]["system"]["pools"][0]["name"] == "tank"
    assert model[0]["system"]["interfaces"][0]["name"] == "eno1_rx"
    assert not model[0]["has_logs"]

    for item in er.async_entries_for_config_entry(entities, nas.entry_id):
        entities.async_remove(item.entity_id)
    assert dashboard.dashboard_model(hass)["truenas"] == [], "nothing to show"


async def test_server_without_device(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """A server whose device was removed isn't shown."""
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, loaded.entry_id):
        devices.async_remove_device(device.id)
    assert dashboard.dashboard_model(hass)["servers"] == []
