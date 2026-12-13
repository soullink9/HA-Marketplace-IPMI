"""The Event log entity: a new entry in the BMC's event log fires it."""

from conftest import PREFIX, refresh, state
import fake_bmc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry


async def test_new_entry(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """The event carries its severity and sensor, and Last event and the entry count follow."""
    assert state(hass, f"event.{PREFIX}_event_log") == "unknown", "old entries don't fire"
    bmc.add_event("CPU Temp", 9, reading=96, threshold=95)  # upper critical going high
    await refresh(hass, loaded)
    event = hass.states.get(f"event.{PREFIX}_event_log")
    assert event.attributes["event_type"] == "critical"
    assert event.attributes["sensor"] == "CPU Temp"
    assert event.attributes["details"] == "reading 96 °C, threshold 95 °C"
    assert state(hass, f"sensor.{PREFIX}_last_event") == "CPU Temp: Upper critical going high"
    assert state(hass, f"sensor.{PREFIX}_event_log_entries") == "2"
