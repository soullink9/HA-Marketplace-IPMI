"""Reads the BMC once per update and shares the result with every entity, and runs the entities' commands."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import BmcData, IpmiAuthError, IpmiClient, IpmiError
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    POWER_REFRESH_DELAY,
    SLOW_INTERVAL,
)

type IpmiConfigEntry = ConfigEntry[IpmiCoordinator]


class IpmiCoordinator(DataUpdateCoordinator[BmcData]):
    """One server's BMC: polls it every scan interval (30 s by default, set in the Configure form)."""

    config_entry: IpmiConfigEntry

    def __init__(self, hass: HomeAssistant, entry: IpmiConfigEntry, client: IpmiClient) -> None:
        """Poll `client` at the interval the entry's options give."""
        seconds = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"IPMI {entry.data[CONF_HOST]}",
            update_interval=timedelta(seconds=seconds),
        )
        self.client = client
        self._last_slow_read: Any = None
        # Called with each new event log entry (the Event log entity listens).
        self.sel_listeners: list[Callable[[dict[str, Any]], None]] = []

    async def _async_update_data(self) -> BmcData:
        """Read everything from the BMC (in the executor: pyghmi blocks)."""
        now = dt_util.utcnow()
        slow = self._last_slow_read is None or now - self._last_slow_read >= SLOW_INTERVAL
        try:
            data = await self.hass.async_add_executor_job(self.client.read, slow)
        except IpmiAuthError as error:
            # Home Assistant asks for the password again (the reauth step of the config flow).
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed", translation_placeholders={"error": str(error)}
            ) from error
        except IpmiError as error:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(error)},
            ) from error
        if slow:
            self._last_slow_read = now
        if data.sel is not None:
            for event in data.sel.new_events:
                for listener in list(self.sel_listeners):
                    listener(event)
        return data

    async def async_run(self, func: Callable[..., Any], *args: Any, follow_power: bool = False) -> None:
        """Run a command on the BMC, then read it again so the entities show the result.

        A power command takes a few seconds to show in the power state, so `follow_power` reads again after
        POWER_REFRESH_DELAY seconds as well.
        """
        try:
            await self.hass.async_add_executor_job(func, *args)
        except IpmiError as error:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(error)},
            ) from error
        # Read straight away (not the debounced request_refresh): the user is waiting to see the result.
        await self.async_refresh()
        if follow_power:

            @callback
            def _refresh_again(_now: Any) -> None:
                self.hass.async_create_task(self.async_request_refresh())

            self.config_entry.async_on_unload(async_call_later(self.hass, POWER_REFRESH_DELAY, _refresh_again))
