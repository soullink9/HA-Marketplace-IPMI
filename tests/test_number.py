"""Numbers: an ASRock fan header's duty control."""

from conftest import PREFIX, set_options, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi.const import GROUPS


async def test_fan_duty(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """100 % on FAN1 is raw 63 on the X570D4U's scale, and switches the fans to manual."""
    await set_options(hass, loaded, {"groups": list(GROUPS)})
    await hass.services.async_call(
        "number", "set_value", {"entity_id": f"number.{PREFIX}_fan1_duty_control", "value": 100}, blocking=True
    )
    await hass.async_block_till_done()
    assert bmc.fan_duty[0] == 63 and bmc.fan_modes == [1] * 16
    assert float(state(hass, f"number.{PREFIX}_fan1_duty_control")) == 100
    assert state(hass, f"select.{PREFIX}_fan_mode") == "manual"
