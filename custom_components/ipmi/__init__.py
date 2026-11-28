"""IPMI integration for Home Assistant: monitor and control servers through their BMC.

One config entry per server. File layout:
  const.py          option keys, defaults, IPMI command numbers and lookup tables
  client.py         talks to the BMC (pyghmi), decodes the replies; blocking, so it runs in the executor
  coordinator.py    reads the BMC once per update for every entity, and runs the entities' commands
  entity.py         base entities (shared device, naming) and adding entities as the BMC reveals them
  sensor.py / binary_sensor.py / button.py / switch.py / select.py / number.py / event.py   the platforms
  config_flow.py    setup, reauthentication, reconfiguring, and the Configure (options) form
  diagnostics.py    the Download diagnostics file
  dashboard.py      the Homelab dashboard: serves frontend/ (IPMI's own cards) and tells them what to show
"""

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .client import IpmiClient
from .const import DOMAIN
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .dashboard import async_setup_dashboard

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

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
    """Serve the Homelab dashboard's cards (once, for every server)."""
    await async_setup_dashboard(hass)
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
        await hass.async_add_executor_job(client.close)
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IpmiConfigEntry) -> bool:
    """Remove the entities and log out of the BMC (also before a reload, e.g. after the Configure form)."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await hass.async_add_executor_job(entry.runtime_data.client.close)
    return unloaded
