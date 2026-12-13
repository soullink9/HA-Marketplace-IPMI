"""IPMI integration for Home Assistant: monitor and control servers through their BMC.

One config entry per server. File layout:
  const.py          option keys, defaults, IPMI command numbers and lookup tables
  rmcp.py           IPMI 2.0 sessions over the network (RMCP+), on asyncio
  client.py         what to ask the BMC, and decoding the replies (with sdr.py, sel.py, fru.py and states.py)
  coordinator.py    reads the BMC once per update for every entity, and runs the entities' commands
  entity.py         base entities (shared device, naming) and adding entities as the BMC reveals them
  sensor.py / binary_sensor.py / button.py / switch.py / select.py / number.py / event.py   the platforms
  config_flow.py    setup, reauthentication, reconfiguring, and the Configure (options) form
  discovery.py      finds BMCs on the local network (config_flow.py takes it from there)
  diagnostics.py    the Download diagnostics file
  dashboard.py      the Homelab dashboard: serves frontend/ (IPMI's own cards) and tells them what to show
"""

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .client import PRIVILEGE_ADMINISTRATOR, IpmiClient
from .const import DOMAIN
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .dashboard import async_setup_dashboard
from .discovery import async_setup_discovery

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ROLES = {3: "Operator", 2: "User", 1: "Callback"}

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the Homelab dashboard's cards (once, for every server), and start looking for BMCs."""
    await async_setup_dashboard(hass)
    async_setup_discovery(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IpmiConfigEntry) -> bool:
    """Connect to the BMC, read it once, then create the entities."""
    client = IpmiClient(
        entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
    )
    coordinator = IpmiCoordinator(hass, entry, client)
    try:
        # Raises ConfigEntryNotReady (Home Assistant retries later) or ConfigEntryAuthFailed (asks for the password).
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.close()
        raise
    entry.runtime_data = coordinator
    _check_privilege(hass, entry, client)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _check_privilege(hass: HomeAssistant, entry: IpmiConfigEntry, client: IpmiClient) -> None:
    """Raise a repair issue when the BMC gave the user less than the Administrator role; clear it once it does."""
    issue_id = f"low_privilege_{entry.entry_id}"
    if client.privilege >= PRIVILEGE_ADMINISTRATOR:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="low_privilege",
        translation_placeholders={
            "name": entry.title,
            "username": entry.data[CONF_USERNAME],
            "role": ROLES.get(client.privilege, str(client.privilege)),
        },
    )


async def async_remove_entry(hass: HomeAssistant, entry: IpmiConfigEntry) -> None:
    """The server was deleted: drop its repair issue."""
    ir.async_delete_issue(hass, DOMAIN, f"low_privilege_{entry.entry_id}")


async def async_unload_entry(hass: HomeAssistant, entry: IpmiConfigEntry) -> bool:
    """Remove the entities and log out of the BMC (also before a reload, e.g. after the Configure form)."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.client.close()
    return unloaded
