"""The config flow (adding a server, reauthentication, reconfiguring) and the Configure form, every error path."""

from conftest import GUID, LOGIN, PREFIX, state
import fake_bmc
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi.const import DOMAIN


async def test_user_flow(hass: HomeAssistant, bmc: fake_bmc.FakeBmc) -> None:
    """Add Soul's board: a wrong password and a wrong address show errors, then the entry is made."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM and flow["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "password": "nope"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "host": "192.0.2.99"})
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "host": " 192.0.2.20 "})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "X570D4U-2L2T (192.0.2.20)"
    assert result["data"] == LOGIN, "the address is stored without stray spaces"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.unique_id == GUID, "identified by the system GUID"
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert state(hass, f"sensor.{PREFIX}_cpu_temp") == "47.0"


async def test_same_server_twice(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The same server can't be added twice; at a new address, the entry's address is updated instead."""
    fake_bmc.BMCS[("192.0.2.40", 623)] = fake_bmc.BMCS[("192.0.2.20", 623)]
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**LOGIN, "host": "192.0.2.40"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert loaded.data["host"] == "192.0.2.40"


async def test_generic_board_title(hass: HomeAssistant) -> None:
    """Another make, with a blank GUID, is named after its board too."""
    fake_bmc.generic()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "192.0.2.30", "port": 623, "username": "ADMIN", "password": "ADMIN"}
    )
    await hass.async_block_till_done()
    assert result["title"] == "EX-1 (192.0.2.30)"


async def test_reauth(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """A changed password asks for the login again; the new one is checked, stored, and the entry reloaded."""
    bmc.password = "changed"
    await loaded.runtime_data.client._drop_session()  # noqa: SLF001  (a new password only matters at the next login)
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    flows = [flow for flow in hass.config_entries.flow.async_progress() if flow["context"]["source"] == "reauth"]
    assert len(flows) == 1, "reauthentication asked for"

    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"username": "admin", "password": "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"username": "admin", "password": "changed"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert loaded.state is config_entries.ConfigEntryState.LOADED and loaded.data["password"] == "changed"


async def test_reconfigure(hass: HomeAssistant, loaded: MockConfigEntry, bmc: fake_bmc.FakeBmc) -> None:
    """A new address for the same server is accepted; a different server's address is refused."""
    fake_bmc.BMCS[("192.0.2.41", 623)] = bmc
    other = fake_bmc.generic()
    other.username, other.password = "admin", "secret"

    result = await loaded.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**LOGIN, "host": "192.0.2.99"})
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**LOGIN, "host": "192.0.2.30"})
    assert result["reason"] == "wrong_server"

    result = await loaded.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**LOGIN, "host": "192.0.2.41"})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert loaded.data["host"] == "192.0.2.41"


async def test_options_errors(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The Configure form refuses a picture from another site and addresses that aren't web pages."""
    form = {"scan_interval": 30, "groups": ["temperatures"]}
    flow = await hass.config_entries.options.async_init(loaded.entry_id)
    for dashboard, error in (
        ({"picture": "https://example.com/x.png"}, "picture_not_local"),
        ({"picture": "//example.com/x.png"}, "picture_not_local"),
        ({"bmc_url": "ipmi-srv-01"}, "bad_url"),
        ({"web_url": "javascript:alert(1)"}, "bad_url"),
    ):
        result = await hass.config_entries.options.async_configure(flow["flow_id"], {**form, "dashboard": dashboard})
        assert result["errors"] == {"base": error}, dashboard

    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {**form, "dashboard": {"asset_tag": "", "order": 2.0, "web_url": " https://truenas-01.lan "}}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "asset_tag" not in loaded.options["dashboard"], "empty fields aren't stored"
    assert loaded.options["dashboard"]["order"] == 2, "the position as a whole number"
