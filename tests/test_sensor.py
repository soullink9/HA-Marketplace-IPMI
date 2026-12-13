"""Sensors: the BMC's own sensors with their units and limits, health, the event log's counters, BMC details, power
and energy, on Soul's board and on another make."""

from conftest import PREFIX, refresh, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def test_x570d4u(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Every kind of sensor on the X570D4U-2L2T, as Home Assistant shows it."""
    expected = {
        "cpu_temp": "47.0",
        "fan1": "1100.0",
        "12v": "12.1",
        "psu1_pout": "101.0",
        "health": "ok",
        "fan1_duty": "44",
        "last_event": "PSU1 AC lost: Power Supply input lost (AC/DC)",
        "bios_version": "L2.22",
        "bmc_firmware": "1.35.00",
    }
    for key, value in expected.items():
        assert state(hass, f"sensor.{PREFIX}_{key}") == value, key

    temperature = hass.states.get(f"sensor.{PREFIX}_cpu_temp")
    assert temperature.attributes["unit_of_measurement"] == "°C"
    assert temperature.attributes["device_class"] == "temperature"
    assert temperature.attributes["upper_critical"] == 95, "the BMC's limits, for the dashboard"
    energy = hass.states.get(f"sensor.{PREFIX}_energy")
    assert energy.attributes["unit_of_measurement"] == "kWh"
    power = hass.states.get(f"sensor.{PREFIX}_power_consumption")
    assert power.attributes.get("source") is not None


async def test_power_off(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """While the server is off, sensors that need it on go unavailable; standby ones keep reading."""
    bmc.power_on = False
    await refresh(hass, loaded)
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") == "unavailable"
    assert state(hass, f"sensor.{PREFIX}_mb_temp") == "34.0"


async def test_generic_board(hass: HomeAssistant) -> None:
    """Another make: DCMI power, a failed PSU making the health critical, CFM airflow, no fan duty."""
    bmc = fake_bmc.generic()
    entry = MockConfigEntry(
        domain="ipmi",
        title="EX-1 (192.0.2.30)",
        unique_id="mac-00:25:90:00:00:30",
        data={"host": bmc_host(bmc), "port": 623, "username": "ADMIN", "password": "ADMIN"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    prefix = "ex_1_192_0_2_30"
    assert state(hass, f"sensor.{prefix}_power_consumption") == "118.0"
    assert state(hass, f"sensor.{prefix}_health") == "critical"
    assert state(hass, f"sensor.{prefix}_fana_duty") is None, "no fan duty on a non-ASRock board"
    airflow = hass.states.get(f"sensor.{prefix}_chassis_airflow")
    assert airflow.attributes["device_class"] == "volume_flow_rate"


def bmc_host(bmc: fake_bmc.FakeBmc) -> str:
    """The address a fake BMC is registered under."""
    return next(host for (host, _), registered in fake_bmc.BMCS.items() if registered is bmc)


async def test_every_entity_named(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Every entity has a name (from the translations, or the BMC's own sensor name)."""
    states = hass.states.async_all()
    assert states
    assert all(item.attributes.get("friendly_name") for item in states)
