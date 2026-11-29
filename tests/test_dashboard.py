"""The Home Lab dashboard's model (what the cards are told to show) and its per-server settings."""

from conftest import PREFIX, set_options
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi import dashboard
from custom_components.ipmi.const import DOMAIN


async def test_model(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """IPMI's own data by default, and hidden entities stay on (only disabled ones drop out)."""
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, loaded.entry_id):
        registry.async_update_entity(item.entity_id, hidden_by=er.RegistryEntryHider.USER)
    model = dashboard.dashboard_model(hass)
    assert len(model["servers"]) == 1 and not model["created"]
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
