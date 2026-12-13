"""Event: one event for each new entry in the BMC's System Event Log, for automations ("notify me when the
event log records a critical event")."""

from typing import Any, override

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import GROUP_EVENT_LOG, HEALTH_STATES
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, async_add_when_present

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the event log entity if the BMC has an event log."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        if coordinator.data.sel is None:
            return {}
        return {"event_log": (GROUP_EVENT_LOG, lambda: EventLogEvent(coordinator))}

    async_add_when_present(entry, async_add_entities, "event", factories)


class EventLogEvent(IpmiEntity, EventEntity):
    """Fires for each new event log entry. The event type is its severity (ok, warning, critical, failed); the
    entry's fields (sensor, event, timestamp...) are the event's attributes.

    Entries already in the log when Home Assistant starts aren't fired again.
    """

    _attr_event_types = HEALTH_STATES

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The event log entity."""
        super().__init__(coordinator, "event_log")

    @override
    async def async_added_to_hass(self) -> None:
        """Listen for new entries."""
        await super().async_added_to_hass()
        self.coordinator.sel_listeners.append(self._new_entry)
        self.async_on_remove(lambda: self.coordinator.sel_listeners.remove(self._new_entry))

    @override
    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Renamed in place (see IpmiBaseEntity): the listener added above is the entity itself, not its ID."""
        super().async_entity_id_changed(old_entity_id)

    @callback
    def _new_entry(self, entry: dict[str, Any]) -> None:
        """Fire the event for one new entry."""
        attributes = {key: value for key, value in entry.items() if key != "severity"}
        self._trigger_event(entry["severity"], attributes)
        self.async_write_ha_state()
