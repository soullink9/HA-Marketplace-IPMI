"""Switches: the power switch and the identify LED."""

from conftest import PREFIX, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def switch(hass: HomeAssistant, key: str, service: str) -> None:
    """Turn one of the server's switches on or off."""
    await hass.services.async_call("switch", service, {"entity_id": f"switch.{PREFIX}_{key}"}, blocking=True)
    await hass.async_block_till_done()


async def test_power(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """Off is a graceful shutdown; on powers the server on."""
    assert state(hass, f"switch.{PREFIX}_power") == "on"
    await switch(hass, "power", "turn_off")
    assert bmc.power_log[-1] == "shutdown" and state(hass, f"switch.{PREFIX}_power") == "off"
    await switch(hass, "power", "turn_on")
    assert bmc.power_on and state(hass, f"switch.{PREFIX}_power") == "on"


async def test_identify_led(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """The identify LED turns on (and stays on) through the BMC."""
    assert state(hass, f"switch.{PREFIX}_identify_led") == "off"
    await switch(hass, "identify_led", "turn_on")
    assert bmc.identify == 2 and state(hass, f"switch.{PREFIX}_identify_led") == "on"
