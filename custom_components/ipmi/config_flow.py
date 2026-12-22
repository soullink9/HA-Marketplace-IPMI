"""Config flow: add a server (its BMC's address and login), reauthenticate, reconfigure, and the Configure form.

Each server is identified by its system GUID (read from the BMC), so the same server can't be added twice, and
a BMC that moves to a new address is recognised. Servers are also found: discovery.py pings the network for BMCs
(integration discovery), and Home Assistant's DHCP watcher reports a known BMC's new address (dhcp).
"""

from collections.abc import Mapping
import ipaddress
from typing import Any, override

from homeassistant.config_entries import (
    SOURCE_IGNORE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow, section
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
import probatio

from .client import BmcInfo, IpmiAuthError, IpmiClient, IpmiError, probe_guid
from .const import (
    CONF_ASSET_TAG,
    CONF_BMC_URL,
    CONF_DASHBOARD,
    CONF_ENERGY_ENTITY,
    CONF_GROUPS,
    CONF_LOCATION,
    CONF_ORDER,
    CONF_PICTURE,
    CONF_POWER_ENTITY,
    CONF_SCAN_INTERVAL,
    CONF_SHOW_ON_DASHBOARD,
    CONF_UPTIME_ENTITY,
    CONF_WEB_URL,
    DEFAULT_GROUPS,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    GROUPS,
    LOGGER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import IpmiConfigEntry
from .entity import web_address

PORT_SELECTOR = NumberSelector(NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX))
PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

# Field labels and help text are in translations/en.json under config.step.<step>.
USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): PORT_SELECTOR,
        probatio.Required(CONF_USERNAME): TextSelector(),
        probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD_SELECTOR,
    }
)
REAUTH_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): TextSelector(),
        probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD_SELECTOR,
    }
)
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                step=1,
                unit_of_measurement="s",
                mode=NumberSelectorMode.BOX,
            )
        ),
        # Which groups of entities to show; the labels are in translations/en.json under selector.groups.
        probatio.Required(CONF_GROUPS, default=DEFAULT_GROUPS): SelectSelector(
            SelectSelectorConfig(options=GROUPS, multiple=True, translation_key=CONF_GROUPS)
        ),
        # The Home Lab dashboard: where to take what IPMI can't read (each falls back to IPMI's own data)
        probatio.Required(CONF_DASHBOARD): section(
            probatio.Schema(
                {
                    probatio.Required(CONF_SHOW_ON_DASHBOARD, default=True): BooleanSelector(),
                    probatio.Optional(CONF_ORDER): NumberSelector(
                        NumberSelectorConfig(min=1, max=99, step=1, mode=NumberSelectorMode.BOX)
                    ),
                    probatio.Optional(CONF_BMC_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                    probatio.Optional(CONF_WEB_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                    probatio.Optional(CONF_POWER_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="power")
                    ),
                    probatio.Optional(CONF_ENERGY_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="energy")
                    ),
                    probatio.Optional(CONF_UPTIME_ENTITY): EntitySelector(EntitySelectorConfig(domain="sensor")),
                    probatio.Optional(CONF_LOCATION): TextSelector(),
                    probatio.Optional(CONF_ASSET_TAG): TextSelector(),
                    probatio.Optional(CONF_PICTURE): TextSelector(),
                }
            ),
            {"collapsed": True},
        ),
    }
)


async def _check(data: Mapping[str, Any]) -> tuple[BmcInfo | None, dict[str, str]]:
    """Log in with `data` and read the BMC's details; returns them, or the form errors."""
    client = IpmiClient(data[CONF_HOST], int(data[CONF_PORT]), data[CONF_USERNAME], data[CONF_PASSWORD])
    try:
        return await client.read_info(), {}
    except IpmiAuthError:
        return None, {"base": "invalid_auth"}
    except IpmiError as error:
        LOGGER.debug("Can't connect to %s: %s", data[CONF_HOST], error)
        return None, {"base": "cannot_connect"}
    finally:
        await client.close()


def _clean(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """The form's input as the entry stores it (the port as a whole number, no stray spaces in the address)."""
    cleaned = dict(user_input)
    if CONF_HOST in cleaned:
        cleaned[CONF_HOST] = cleaned[CONF_HOST].strip()
    if CONF_PORT in cleaned:
        cleaned[CONF_PORT] = int(cleaned[CONF_PORT])
    return cleaned


def _is_ip(host: str) -> bool:
    """Whether `host` is an IP address (which discovery may update) rather than a name (which it leaves alone)."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _title(info: BmcInfo, host: str) -> str:
    """The entry's name: the board's model and the BMC's address, e.g. "X570D4U-2L2T (192.168.1.20)"."""
    return f"{info.model} ({host})" if info.model else f"IPMI {host}"


class IpmiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a server by its BMC's address and login."""

    # What entry.data and entry.options hold. Any change to them bumps one of these and adds a step to
    # async_migrate_entry in __init__.py, so existing servers upgrade in place (none yet: 1.1 is the first shape).
    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """A new flow."""
        self._host = ""  # the BMC that discovery found

    def _follow_address(self, entry: ConfigEntry[Any], host: str) -> None:
        """A known server's BMC answered at `host`: store the new address if the entry has an IP address (a host
        name is left alone, it may resolve differently from here), then end this flow."""
        if entry.source != SOURCE_IGNORE and _is_ip(entry.data[CONF_HOST]) and entry.data[CONF_HOST] != host:
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_HOST: host})
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        raise AbortFlow("already_configured")

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the BMC's address and login, and check them."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            info, errors = await _check(data)
            if info is not None:
                await self.async_set_unique_id(info.unique_id or data[CONF_HOST])
                # The same server at a new address: update the address instead of adding it twice.
                self._abort_if_unique_id_configured(updates={CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT]})
                return self.async_create_entry(title=_title(info, data[CONF_HOST]), data=data)
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input), errors=errors
        )

    @override
    async def async_step_integration_discovery(self, discovery_info: dict[str, Any]) -> ConfigFlowResult:
        """discovery.py found a BMC: ask it for its GUID (no login needed), skip it if it's already set up."""
        host = self._host = discovery_info[CONF_HOST]
        self._async_abort_entries_match({CONF_HOST: host})
        try:
            guid = await probe_guid(host, DEFAULT_PORT)
        except IpmiError:
            return self.async_abort(reason="cannot_connect")
        # Without a GUID (blank on some boards) the address stands in until the login reads the MAC address.
        await self.async_set_unique_id(guid or f"host-{host}")
        if guid is not None and (entry := self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, guid)):
            self._follow_address(entry, host)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"host": host}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the login of the BMC discovery found."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_HOST: self._host, CONF_PORT: DEFAULT_PORT, **user_input}
            info, errors = await _check(data)
            if info is not None:
                await self.async_set_unique_id(info.unique_id or self._host, raise_on_progress=False)
                self._abort_if_unique_id_configured(updates={CONF_HOST: self._host})
                return self.async_create_entry(title=_title(info, self._host), data=data)
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=self.add_suggested_values_to_schema(REAUTH_SCHEMA, user_input),
            description_placeholders={"host": self._host},
            errors=errors,
        )

    @override
    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Home Assistant saw a known BMC (by its MAC address) take an address from DHCP: follow it there."""
        registry = dr.async_get(self.hass)
        mac = dr.format_mac(discovery_info.macaddress)
        for entry in self._async_current_entries(include_ignore=False):
            if registry.async_get_device_by_connection((dr.CONNECTION_NETWORK_MAC, mac), entry.entry_id):
                self._follow_address(entry, discovery_info.ip)
        return self.async_abort(reason="unknown_device")

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The BMC refused the stored login: ask for it again."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the user name and password, and check them."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            info, errors = await _check(data)
            if info is not None:
                await self.async_set_unique_id(info.unique_id or data[CONF_HOST])
                self._abort_if_unique_id_mismatch(reason="wrong_server")
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        suggested = user_input or {CONF_USERNAME: entry.data[CONF_USERNAME]}
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(REAUTH_SCHEMA, suggested),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the BMC's address, port or login."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            info, errors = await _check(data)
            if info is not None:
                await self.async_set_unique_id(info.unique_id or data[CONF_HOST])
                self._abort_if_unique_id_mismatch(reason="wrong_server")
                return self.async_update_reload_and_abort(entry, data_updates=data)
        suggested = user_input or {key: value for key, value in entry.data.items() if key != CONF_PASSWORD}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, suggested),
            errors=errors,
        )

    @override
    @staticmethod
    @callback
    def async_get_options_flow(config_entry: IpmiConfigEntry) -> IpmiOptionsFlow:
        """The Configure form (how often to poll, which groups of entities to show)."""
        return IpmiOptionsFlow()


class IpmiOptionsFlow(OptionsFlowWithReload):
    """The Configure form. Saving it reloads the integration, so a change applies straight away: a hidden group's
    entities are removed, a shown group's added."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the form, or save it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            dashboard = {key: value for key, value in user_input.get(CONF_DASHBOARD, {}).items() if value != ""}
            user_input[CONF_DASHBOARD] = dashboard
            if CONF_ORDER in dashboard:
                dashboard[CONF_ORDER] = int(dashboard[CONF_ORDER])
            picture = dashboard.get(CONF_PICTURE)
            urls = [dashboard.get(key, "").strip() for key in (CONF_BMC_URL, CONF_WEB_URL)]
            # Only a picture Home Assistant serves itself (e.g. /local/...): nothing is loaded from other sites
            if picture and (not picture.startswith("/") or picture.startswith("//")):
                errors["base"] = "picture_not_local"
            elif any(url and not web_address(url) for url in urls):
                errors["base"] = "bad_url"
            else:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input if user_input is not None else self.config_entry.options
            ),
            errors=errors,
            # Home Assistant doesn't allow addresses in translations, so the examples come in as placeholders
            description_placeholders={
                "bmc_example": "https://ipmi-srv-01.lan",
                "web_example": "https://truenas-01.lan",
            },
        )
