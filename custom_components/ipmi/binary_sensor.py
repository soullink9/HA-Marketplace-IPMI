"""Binary sensors: power, overall problem, the chassis status flags (intrusion, cooling, drive and power faults),
and one for each state sensor the BMC has (PSU status, chassis intrusion, CPU PROCHOT and THERMTRIP...)."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any, override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import BmcData
from .const import GROUP_CHASSIS
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, SdrEntity, async_add_when_present, reading_group

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class IpmiBinarySensorDescription(BinarySensorEntityDescription):
    """A fixed binary sensor, how to read it, and its group."""

    is_on_fn: Callable[[BmcData], bool]
    group: str | None = GROUP_CHASSIS


BINARY_SENSORS: tuple[IpmiBinarySensorDescription, ...] = (
    IpmiBinarySensorDescription(
        key="power",
        device_class=BinarySensorDeviceClass.POWER,
        group=None,
        is_on_fn=lambda data: data.chassis.power_on,
    ),
    IpmiBinarySensorDescription(
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        group=None,
        is_on_fn=lambda data: data.health != "ok",
    ),
    IpmiBinarySensorDescription(
        key="chassis_intrusion",
        device_class=BinarySensorDeviceClass.TAMPER,
        is_on_fn=lambda data: data.chassis.intrusion,
    ),
    IpmiBinarySensorDescription(
        key="cooling_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.chassis.cooling_fault,
    ),
    IpmiBinarySensorDescription(
        key="drive_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.chassis.drive_fault,
    ),
    IpmiBinarySensorDescription(
        key="power_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.chassis.main_power_fault or data.chassis.power_control_fault,
    ),
    IpmiBinarySensorDescription(
        key="power_overload",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.chassis.power_overload,
    ),
    IpmiBinarySensorDescription(
        key="power_interlock",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.chassis.power_interlock,
    ),
    IpmiBinarySensorDescription(
        key="front_panel_lockout",
        device_class=BinarySensorDeviceClass.LOCK,
        entity_category=EntityCategory.DIAGNOSTIC,
        # Home Assistant's lock class reads "on" as unlocked, so the buttons being usable is "on".
        is_on_fn=lambda data: not data.chassis.front_panel_lockout,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the fixed binary sensors and one per state sensor of the BMC."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        found: EntityFactories = {
            description.key: (
                description.group,
                partial(IpmiBinarySensor, coordinator, description),
            )
            for description in BINARY_SENSORS
        }
        for key, reading in coordinator.data.readings.items():
            if reading.kind == "discrete":
                found[f"sdr_{key}"] = (reading_group(reading), partial(SdrProblemSensor, coordinator, key))
        return found

    async_add_when_present(entry, async_add_entities, "binary_sensor", factories)


class IpmiBinarySensor(IpmiEntity, BinarySensorEntity):
    """A fixed binary sensor."""

    entity_description: IpmiBinarySensorDescription

    def __init__(self, coordinator: IpmiCoordinator, description: IpmiBinarySensorDescription) -> None:
        """The binary sensor `description` describes."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @override
    @property
    def is_on(self) -> bool:
        """The state, from the latest data."""
        return self.entity_description.is_on_fn(self.coordinator.data)

    @override
    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The problems behind Problem, and the last power event behind Power."""
        data = self.coordinator.data
        if self.entity_description.key == "problem":
            return {"problems": data.health_problems}
        if self.entity_description.key == "power":
            return {"last_power_event": data.chassis.last_power_event}
        return None


class SdrProblemSensor(SdrEntity, BinarySensorEntity):
    """A state sensor from the BMC (PSU1 Status, ChassisIntr, CPU_PROCHOT...): on when the BMC rates what it
    asserts as a warning or worse. What it asserts is in the `states` attribute."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @override
    @property
    def is_on(self) -> bool | None:
        """On when the sensor's health isn't OK."""
        reading = self.reading
        return None if reading is None else reading.health != "ok"
