"""Finding servers: the network scan offers each BMC that answers, a known server follows its BMC to a new address
(from the scan or from DHCP), and a found BMC is added after logging in."""

from datetime import timedelta
from unittest.mock import patch

from conftest import GUID, LOGIN
import fake_bmc
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ipmi import discovery
from custom_components.ipmi.const import DOMAIN

DISCOVERY = {"source": config_entries.SOURCE_INTEGRATION_DISCOVERY}


async def discover(hass: HomeAssistant, host: str) -> config_entries.ConfigFlowResult:
    """Start the flow the network scan starts for a BMC at `host`."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context=DISCOVERY, data={"host": host})
    await hass.async_block_till_done()
    return result


async def test_scan_offers_found_bmcs(hass: HomeAssistant, bmc: fake_bmc.FakeBmc, found_bmcs: set[str]) -> None:
    """Once started, and every hour after, each BMC that answers the ping is offered, named by its address."""
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN), "nothing found, nothing offered"

    found_bmcs.add("192.0.2.20")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=1, seconds=1))
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    assert flows[0]["step_id"] == "discovery_confirm"
    assert flows[0]["context"]["unique_id"] == GUID, "the GUID is read without logging in"
    assert flows[0]["context"]["title_placeholders"] == {"host": "192.0.2.20"}
    assert bmc.logins == 0


async def test_scan_without_network(hass: HomeAssistant, found_bmcs: set[str]) -> None:
    """A socket error (no network) is logged, not raised."""

    async def broken(addresses: list[str], port: int = 623, wait: float = 2.0) -> set[str]:
        raise OSError("network is unreachable")

    with patch.object(discovery, "find_bmcs", broken):
        await discovery.async_scan(hass)
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_add_found_server(hass: HomeAssistant, bmc: fake_bmc.FakeBmc) -> None:
    """A found BMC is added after logging in; a wrong password shows the error first."""
    result = await discover(hass, "192.0.2.20")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "discovery_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "admin", "password": "x"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "admin", "password": "secret"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "X570D4U-2L2T (192.0.2.20)"
    assert result["data"] == LOGIN
    assert result["result"].unique_id == GUID


async def test_found_server_without_guid(hass: HomeAssistant) -> None:
    """A board with a blank GUID is offered by its address and stored under its MAC address once logged in."""
    fake_bmc.generic()
    result = await discover(hass, "192.0.2.30")
    assert result["step_id"] == "discovery_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "ADMIN", "password": "ADMIN"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id.startswith("mac-")
    result = await discover(hass, "192.0.2.30")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_found_bmc_stops_answering(hass: HomeAssistant) -> None:
    """A BMC that answered the ping but not the GUID request isn't offered."""
    result = await discover(hass, "192.0.2.99")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "cannot_connect"


async def test_found_bmc_without_guid_command(hass: HomeAssistant, bmc: fake_bmc.FakeBmc) -> None:
    """A BMC that only answers Get System GUID inside a session is offered by its address."""
    with patch.object(fake_bmc, "handle", lambda *args: 0xC1):
        result = await discover(hass, "192.0.2.20")
    assert result["step_id"] == "discovery_confirm"
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows[0]["context"]["unique_id"] == "host-192.0.2.20"


async def test_known_server_at_new_address(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The scan finds a set-up server at a new address: the entry follows it there and isn't offered again."""
    fake_bmc.BMCS[("192.0.2.40", 623)] = fake_bmc.BMCS[("192.0.2.20", 623)]
    result = await discover(hass, "192.0.2.40")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert loaded.data["host"] == "192.0.2.40"
    assert loaded.state is config_entries.ConfigEntryState.LOADED, "reloaded at the new address"

    result = await discover(hass, "192.0.2.40")
    assert result["reason"] == "already_configured", "a server at its stored address is skipped without asking it"


async def test_known_server_by_name_stays(hass: HomeAssistant, bmc: fake_bmc.FakeBmc) -> None:
    """An entry that names its BMC by host name keeps the name, wherever the scan finds it."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=GUID, data={**LOGIN, "host": "bmc.example"})
    entry.add_to_hass(hass)
    result = await discover(hass, "192.0.2.20")
    assert result["reason"] == "already_configured"
    assert entry.data["host"] == "bmc.example"


async def test_ignored_server(hass: HomeAssistant, bmc: fake_bmc.FakeBmc) -> None:
    """A server the user chose to ignore isn't offered again."""
    MockConfigEntry(domain=DOMAIN, unique_id=GUID, source=config_entries.SOURCE_IGNORE, data={}).add_to_hass(hass)
    result = await discover(hass, "192.0.2.20")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_dhcp_follows_known_bmc(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """DHCP gives a set-up server's BMC (known by its MAC address) a new address: the entry follows it."""
    fake_bmc.BMCS[("192.0.2.41", 623)] = fake_bmc.BMCS[("192.0.2.20", 623)]
    mac = (dr.CONNECTION_NETWORK_MAC, "a8:a1:59:00:00:01")
    assert dr.async_get(hass).async_get_device_by_connection(mac, loaded.entry_id), "the device has the BMC's MAC"
    info = DhcpServiceInfo(ip="192.0.2.41", hostname="bmc", macaddress="a8a159000001")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert loaded.data["host"] == "192.0.2.41"


async def test_dhcp_unknown_device(hass: HomeAssistant) -> None:
    """DHCP news about a MAC address IPMI doesn't know is dropped."""
    info = DhcpServiceInfo(ip="192.0.2.42", hostname="other", macaddress="020000000001")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info
    )
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "unknown_device"
