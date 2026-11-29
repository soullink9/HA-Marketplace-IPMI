"""The Download diagnostics file: what the BMC reports, for bug reports. The login, serial numbers, addresses, the
GUID, and the dashboard settings that say where a server is or how to reach it are removed."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_ASSET_TAG, CONF_BMC_URL, CONF_LOCATION, CONF_WEB_URL
from .coordinator import IpmiConfigEntry

TO_REDACT = {
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    "guid",
    "serial",
    "ipv4_address",
    "mac_address",
    "unique_id",
    "title",
    # Configure → Dashboard, and the board's own asset tag: where the server is, and its web addresses
    CONF_ASSET_TAG,
    CONF_BMC_URL,
    CONF_LOCATION,
    CONF_WEB_URL,
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: IpmiConfigEntry) -> dict[str, Any]:
    """The entry's settings, the BMC's details and the latest data."""
    coordinator = entry.runtime_data
    client = coordinator.client
    data = asdict(coordinator.data) if coordinator.data else None
    if data and data.get("sel"):
        data["sel"]["new_events"] = []  # the same entries are in "events"
    return async_redact_data(
        {
            "entry": {"data": dict(entry.data), "options": dict(entry.options), "unique_id": entry.unique_id},
            "bmc": asdict(client.info) if client.info else None,
            "fan_scale": client.fan_scale,
            "data": data,
        },
        TO_REDACT,
    )
