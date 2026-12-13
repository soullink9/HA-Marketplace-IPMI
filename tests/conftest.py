"""Shared fixtures: custom integrations on, the client's sessions pointed at the fake BMCs, and a server set up the way
Home Assistant sets one up (a config entry added, then set up through the config entries manager)."""

from collections.abc import Iterator

import fake_bmc
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi import client as ipmi_client, discovery
from custom_components.ipmi.const import DEFAULT_GROUPS, DOMAIN

# Soul's board as the config flow stores it; entity IDs start with the device's name, "X570D4U-2L2T (192.0.2.20)"
LOGIN = {"host": "192.0.2.20", "port": 623, "username": "admin", "password": "secret"}
GUID = "04030201-0605-0807-090a-0b0c0d0e0f10"
PREFIX = "x570d4u_2l2t_192_0_2_20"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load custom_components/ipmi in every test."""


@pytest.fixture(autouse=True)
def fake_sessions(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Send every login and command to the fake BMCs instead of the network (test_rmcp.py tests the real session
    against a BMC on 127.0.0.1)."""
    monkeypatch.setattr(ipmi_client, "RmcpSession", fake_bmc.FakeSession)
    fake_bmc.BMCS.clear()
    yield
    fake_bmc.BMCS.clear()


@pytest.fixture(autouse=True)
def found_bmcs(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """What discovery's network ping finds (nothing unless a test adds addresses); the ping itself is tested in
    test_rmcp.py."""
    found: set[str] = set()

    async def find_bmcs(addresses: list[str], port: int = 623, wait: float = 2.0) -> set[str]:
        return set(found)

    monkeypatch.setattr(discovery, "find_bmcs", find_bmcs)
    return found


@pytest.fixture(autouse=True)
def no_deprecated_calls(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """Fail any test in which IPMI calls something Home Assistant has deprecated, so a deprecation shows up here
    rather than as a warning in someone's log."""
    yield
    detected = [r.getMessage() for r in caplog.get_records("call") if "custom integration 'ipmi'" in r.getMessage()]
    assert not detected, detected


@pytest.fixture
def bmc() -> fake_bmc.FakeBmc:
    """Soul's board: an ASRock Rack X570D4U-2L2T on BMC 1.35.00, at LOGIN's address."""
    return fake_bmc.x570d4u()


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry for the X570D4U-2L2T, as the config flow would have made it."""
    config_entry = MockConfigEntry(
        domain=DOMAIN, title="X570D4U-2L2T (192.0.2.20)", unique_id=GUID, data=dict(LOGIN), version=1, minor_version=1
    )
    config_entry.add_to_hass(hass)
    return config_entry


@pytest.fixture
async def loaded(hass: HomeAssistant, bmc: fake_bmc.FakeBmc, entry: MockConfigEntry) -> MockConfigEntry:
    """The X570D4U-2L2T set up in Home Assistant, every default group shown."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Poll the BMC now, as the next update would."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    """An entity's state, or None if it doesn't exist."""
    found = hass.states.get(entity_id)
    return found.state if found else None


async def set_options(hass: HomeAssistant, entry: MockConfigEntry, options: dict) -> MockConfigEntry:
    """Save the Configure form with `options` (merged over the defaults), as a user would, and wait for the reload."""
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = {"scan_interval": 30, "groups": entry.options.get("groups", list(DEFAULT_GROUPS)), "dashboard": {}}
    result = await hass.config_entries.options.async_configure(flow["flow_id"], {**form, **options})
    await hass.async_block_till_done()
    assert "errors" not in result or not result["errors"], result
    return entry
