"""Download diagnostics: the readings are there, and nothing in TO_REDACT survives."""

from conftest import set_options
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi.diagnostics import TO_REDACT, async_get_config_entry_diagnostics


def redacted_keys(node: object, found: set[str]) -> set[str]:
    """Every key in TO_REDACT whose value isn't the redaction marker, anywhere in `node`."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in TO_REDACT and value not in ("**REDACTED**", None):
                found.add(key)
            redacted_keys(value, found)
    elif isinstance(node, list):
        for value in node:
            redacted_keys(value, found)
    return found


async def test_diagnostics(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Secrets, addresses, serials and the dashboard's location settings are removed; the readings stay."""
    await set_options(
        hass,
        loaded,
        {"dashboard": {"location": "Rack A, U12", "asset_tag": "LAB-1", "web_url": "https://truenas-01.lan"}},
    )
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded)
    assert redacted_keys(diagnostics, set()) == set()
    text = str(diagnostics)
    for secret in ("secret", "BSN123", "192.0.2.20", "Rack A", "LAB-1", "LAB-SRV-01", "truenas-01", "a8:a1:59"):
        assert secret not in text, secret
    assert diagnostics["data"]["readings"]["CPU Temp"]["value"] == 47
