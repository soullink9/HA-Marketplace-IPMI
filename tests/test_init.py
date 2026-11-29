"""Setting up and unloading a server, a BMC that can't be reached or refuses the login, and the Configure form's
groups (which entities exist)."""

from conftest import PREFIX, set_options, state
import fake_bmc
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi.const import DEFAULT_GROUPS


async def test_setup_and_unload(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """The entry loads, its entities appear, and unloading logs out of the BMC."""
    assert loaded.state is ConfigEntryState.LOADED
    assert state(hass, f"binary_sensor.{PREFIX}_powered_on") == "on"
    session = loaded.runtime_data.client._command.ipmi_session  # noqa: SLF001
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED
    assert session.logged_out, "logged out of the BMC"


async def test_bmc_unreachable(hass: HomeAssistant, bmc: fake_bmc.FakeBmc, entry: MockConfigEntry) -> None:
    """A BMC that doesn't answer: Home Assistant retries setup later."""
    bmc.reachable = False
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_login_refused(hass: HomeAssistant, bmc: fake_bmc.FakeBmc, entry: MockConfigEntry) -> None:
    """A refused login at setup starts reauthentication."""
    bmc.password = "changed"
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(flow["context"]["source"] == "reauth" for flow in hass.config_entries.flow.async_progress())


async def test_update_failure(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """A BMC that stops answering makes the entities unavailable, and they come back with it."""
    bmc.reachable = False
    loaded.runtime_data.client._drop_session()  # noqa: SLF001
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") == "unavailable"
    bmc.reachable = True
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") == "47.0"


async def test_groups(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Hiding a group removes its entities (from the registry too); showing one adds them; the interval applies."""
    registry = er.async_get(hass)
    assert state(hass, f"select.{PREFIX}_fan_mode") is None, "fan control is hidden until chosen"
    assert state(hass, f"number.{PREFIX}_fan1_duty_control") is None

    groups = [group for group in DEFAULT_GROUPS if group != "temperatures"]
    await set_options(hass, loaded, {"scan_interval": 15, "groups": [*groups, "fan_control"]})
    assert loaded.runtime_data.update_interval.total_seconds() == 15
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") is None
    assert registry.async_get(f"sensor.{PREFIX}_cpu_temp") is None, "removed from the entity registry"
    assert state(hass, f"sensor.{PREFIX}_fan1") == "1100.0"
    assert state(hass, f"select.{PREFIX}_fan_mode") == "unknown", "unknown until set on this BMC"

    await set_options(hass, loaded, {"groups": [*groups, "temperatures"]})
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") == "47.0"
    assert state(hass, f"select.{PREFIX}_fan_mode") is None
