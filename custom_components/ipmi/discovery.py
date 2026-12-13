"""Finding BMCs on the local network: an ASF presence ping to each broadcast address once Home Assistant has started
and then every hour. Each BMC that answers is offered as a discovered server (config_flow.py asks it for its GUID
and skips the ones already set up, or follows a known one to its new address).

Only the BMCs' own answers are read; nothing is sent anywhere outside the local network.
"""

from datetime import datetime, timedelta

from homeassistant.components import network
from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started

from .const import DEFAULT_PORT, DOMAIN, LOGGER
from .rmcp import find_bmcs

SCAN_INTERVAL = timedelta(hours=1)


async def async_scan(hass: HomeAssistant) -> None:
    """Ping the local networks and offer each BMC that answers."""
    addresses = sorted(str(address) for address in await network.async_get_ipv4_broadcast_addresses(hass))
    try:
        found = await find_bmcs(addresses, DEFAULT_PORT)
    except OSError as error:
        LOGGER.debug("Can't look for BMCs on %s: %s", addresses, error)
        return
    for host in sorted(found):
        discovery_flow.async_create_flow(
            hass, DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={CONF_HOST: host}
        )


@callback
def async_setup_discovery(hass: HomeAssistant) -> None:
    """Look for BMCs once Home Assistant has started, then every hour."""

    async def scan(now: datetime) -> None:
        await async_scan(hass)

    async def start(hass: HomeAssistant) -> None:
        hass.async_create_background_task(async_scan(hass), "ipmi discovery", eager_start=False)
        cancel = async_track_time_interval(hass, scan, SCAN_INTERVAL, name="ipmi discovery")

        @callback
        def stop(event: Event) -> None:
            cancel()

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)

    async_at_started(hass, start)
