"""Binary sensors: powered on, problem, chassis status and the BMC's state sensors."""

from conftest import PREFIX, refresh, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def test_states(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """A healthy, powered-on X570D4U-2L2T; then intrusion and a powered-off server."""
    for key, value in {
        "powered_on": "on",
        "problem": "off",
        "chassis_intrusion": "off",
        "psu1_status": "off",
        "cpu_prochot": "off",
    }.items():
        assert state(hass, f"binary_sensor.{PREFIX}_{key}") == value, key

    bmc.intrusion = True
    bmc.power_on = False
    await refresh(hass, loaded)
    assert state(hass, f"binary_sensor.{PREFIX}_chassis_intrusion") == "on"
    assert state(hass, f"binary_sensor.{PREFIX}_powered_on") == "off"
