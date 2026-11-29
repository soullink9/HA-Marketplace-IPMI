"""Selects: next boot device, what to do after a power cut, and the ASRock fan mode."""

from conftest import PREFIX, set_options, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi.const import GROUPS


async def select(hass: HomeAssistant, key: str, option: str) -> None:
    """Pick an option on one of the server's selects."""
    await hass.services.async_call(
        "select", "select_option", {"entity_id": f"select.{PREFIX}_{key}", "option": option}, blocking=True
    )
    await hass.async_block_till_done()


async def test_boot_and_power_cut(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """Both read the BMC's settings and change them."""
    assert state(hass, f"select.{PREFIX}_next_boot_device") == "default"
    assert state(hass, f"select.{PREFIX}_after_a_power_cut") == "previous"
    await select(hass, "next_boot_device", "network")
    assert state(hass, f"select.{PREFIX}_next_boot_device") == "network"
    await select(hass, "after_a_power_cut", "always_on")
    assert bmc.restore_policy == 2


async def test_fan_mode(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """With Fan control shown, the fan mode goes back to automatic for every fan."""
    await set_options(hass, loaded, {"groups": list(GROUPS)})
    bmc.fan_modes = [1] * 16
    await select(hass, "fan_mode", "auto")
    assert bmc.fan_modes == [0] * 16 and state(hass, f"select.{PREFIX}_fan_mode") == "auto"
