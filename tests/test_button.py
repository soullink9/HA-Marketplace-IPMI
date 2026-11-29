"""Buttons: power commands reach the BMC, the states follow, and a refused command shows the BMC's reason."""

from conftest import PREFIX, refresh, state
import fake_bmc
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def press(hass: HomeAssistant, key: str) -> None:
    """Press one of the server's buttons."""
    await hass.services.async_call("button", "press", {"entity_id": f"button.{PREFIX}_{key}"}, blocking=True)
    await hass.async_block_till_done()


async def test_shut_down(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """Shut down asks the OS to shut down, and Powered on follows straight away."""
    await press(hass, "shut_down")
    assert bmc.power_log[-1] == "shutdown"
    assert state(hass, f"binary_sensor.{PREFIX}_powered_on") == "off"


async def test_refused(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """Power cycle on a server that's off: the BMC refuses, and the error says so."""
    bmc.power_on = False
    await refresh(hass, loaded)
    with pytest.raises(HomeAssistantError, match="didn't carry out"):
        await press(hass, "power_cycle")


async def test_clear_event_log(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Clear event log empties it."""
    assert state(hass, f"sensor.{PREFIX}_event_log_entries") == "1"
    await press(hass, "clear_event_log")
    assert state(hass, f"sensor.{PREFIX}_event_log_entries") == "0"
