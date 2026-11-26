"""Sensors: one for each numeric sensor the BMC has (temperatures, fans, voltages, currents, power...), plus
Health, the event log, power-on hours, DCMI power, ASRock Rack fan duty, and the BMC's details."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .client import BmcData
from .const import (
    GROUP_BMC_DETAILS,
    GROUP_EVENT_LOG,
    GROUP_FANS,
    GROUP_POWER_READINGS,
    HEALTH_STATES,
)
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, SdrEntity, async_add_when_present, reading_group

PARALLEL_UPDATES = 0  # every entity reads the coordinator's data; nothing is sent per entity

# pyghmi's unit text -> (device class, Home Assistant unit). A unit not listed is shown as the BMC gives it.
UNITS: dict[str, tuple[SensorDeviceClass | None, str]] = {
    "°C": (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "°F": (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.FAHRENHEIT),
    "K": (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.KELVIN),
    "V": (SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT),
    "A": (SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE),
    "W": (SensorDeviceClass.POWER, UnitOfPower.WATT),
    "VA": (SensorDeviceClass.APPARENT_POWER, UnitOfApparentPower.VOLT_AMPERE),
    "Hz": (SensorDeviceClass.FREQUENCY, UnitOfFrequency.HERTZ),
    "kPa": (SensorDeviceClass.PRESSURE, UnitOfPressure.KPA),
    "CFM": (SensorDeviceClass.VOLUME_FLOW_RATE, UnitOfVolumeFlowRate.CUBIC_FEET_PER_MINUTE),
    "RPM": (None, REVOLUTIONS_PER_MINUTE),
    "%": (None, PERCENTAGE),
}


@dataclass(frozen=True, kw_only=True)
class IpmiSensorDescription(SensorEntityDescription):
    """A fixed sensor: how to read its value (and attributes), whether this BMC has it, and its group."""

    value_fn: Callable[[IpmiCoordinator, BmcData], Any]
    exists_fn: Callable[[IpmiCoordinator, BmcData], bool] = lambda coordinator, data: True
    attributes_fn: Callable[[BmcData], dict[str, Any]] | None = None
    group: str | None = None  # None: always shown


def _last_event(data: BmcData) -> dict[str, Any] | None:
    """The newest event log entry."""
    return data.sel.events[-1] if data.sel and data.sel.events else None


def _event_time(event: dict[str, Any] | None) -> datetime | None:
    """An event's timestamp (pyghmi gives it as local ISO 8601 text)."""
    if not event or not event.get("timestamp"):
        return None
    parsed = dt_util.parse_datetime(str(event["timestamp"]))
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_util.get_default_time_zone())


def _event_text(event: dict[str, Any] | None) -> str | None:
    """'CPU Temp: Upper critical threshold' style text for an event (at most 255 characters)."""
    if not event:
        return None
    text = event["event"] or "Event"
    if event.get("sensor"):
        text = f"{event['sensor']}: {text}"
    if event.get("deasserted"):
        text += " (cleared)"
    return text[:255]


SENSORS: tuple[IpmiSensorDescription, ...] = (
    IpmiSensorDescription(
        key="health",
        device_class=SensorDeviceClass.ENUM,
        options=HEALTH_STATES,
        value_fn=lambda coordinator, data: data.health,
        attributes_fn=lambda data: {"problems": data.health_problems},
    ),
    IpmiSensorDescription(
        key="power_consumption",
        group=GROUP_POWER_READINGS,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator, data: data.power_watts,
        exists_fn=lambda coordinator, data: data.power_watts is not None,
    ),
    IpmiSensorDescription(
        key="last_event",
        group=GROUP_EVENT_LOG,
        value_fn=lambda coordinator, data: _event_text(_last_event(data)),
        exists_fn=lambda coordinator, data: data.sel is not None,
        attributes_fn=lambda data: dict(_last_event(data) or {}),
    ),
    IpmiSensorDescription(
        key="last_event_time",
        group=GROUP_EVENT_LOG,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda coordinator, data: _event_time(_last_event(data)),
        exists_fn=lambda coordinator, data: data.sel is not None,
    ),
    IpmiSensorDescription(
        key="event_log_entries",
        group=GROUP_EVENT_LOG,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, data: data.sel.entries if data.sel else None,
        exists_fn=lambda coordinator, data: data.sel is not None,
        attributes_fn=lambda data: {"free_bytes": data.sel.free_bytes if data.sel else None},
    ),
    IpmiSensorDescription(
        key="power_on_hours",
        group=GROUP_BMC_DETAILS,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, data: data.power_on_hours,
        exists_fn=lambda coordinator, data: data.power_on_hours is not None,
    ),
    IpmiSensorDescription(
        key="bmc_firmware",
        group=GROUP_BMC_DETAILS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, data: coordinator.client.info.bmc_firmware if coordinator.client.info else None,
    ),
    IpmiSensorDescription(
        key="bios_version",
        group=GROUP_BMC_DETAILS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, data: coordinator.client.info.bios_version if coordinator.client.info else None,
        exists_fn=lambda coordinator, data: bool(coordinator.client.info and coordinator.client.info.bios_version),
    ),
    IpmiSensorDescription(
        key="bmc_ip_address",
        group=GROUP_BMC_DETAILS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, data: data.ipv4_address,
        exists_fn=lambda coordinator, data: data.ipv4_address is not None,
    ),
    IpmiSensorDescription(
        key="bmc_mac_address",
        group=GROUP_BMC_DETAILS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda coordinator, data: data.mac_address,
        exists_fn=lambda coordinator, data: data.mac_address is not None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the fixed sensors, one per numeric BMC sensor, and the fan duty sensors."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        data = coordinator.data
        found: EntityFactories = {}
        for description in SENSORS:
            if description.exists_fn(coordinator, data):
                found[description.key] = (
                    description.group,
                    lambda description=description: IpmiSensor(coordinator, description),
                )
        for key, reading in data.readings.items():
            if reading.kind == "numeric":
                found[f"sdr_{key}"] = (reading_group(reading), lambda key=key: SdrSensor(coordinator, key))
        if data.fans:
            for header in data.fans.headers:
                found[f"fan_duty_{header}"] = (GROUP_FANS, lambda header=header: FanDutySensor(coordinator, header))
        return found

    async_add_when_present(entry, async_add_entities, "sensor", factories)


class IpmiSensor(IpmiEntity, SensorEntity):
    """A fixed sensor."""

    entity_description: IpmiSensorDescription

    def __init__(self, coordinator: IpmiCoordinator, description: IpmiSensorDescription) -> None:
        """The sensor `description` describes."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """The value, from the latest data."""
        return self.entity_description.value_fn(self.coordinator, self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Extra detail (the health problems, the event's fields...)."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)


class SdrSensor(SdrEntity, SensorEntity):
    """A numeric sensor from the BMC (CPU Temp, FAN1, 12V, PSU1 POUT...)."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: IpmiCoordinator, key: str) -> None:
        """The sensor named `key`, with its unit and device class from the BMC's unit."""
        super().__init__(coordinator, key)
        reading = coordinator.data.readings[key]
        device_class, unit = UNITS.get(reading.unit, (None, reading.unit or None))
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        if reading.unit == "RPM":
            self._attr_icon = "mdi:fan"

    @property
    def native_value(self) -> float | None:
        """The latest reading."""
        reading = self.reading
        return reading.value if reading else None


class FanDutySensor(IpmiEntity, SensorEntity):
    """How hard an ASRock Rack fan header is being driven, in percent (read with ASRock's OEM command)."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: IpmiCoordinator, header: int) -> None:
        """The duty sensor for fan header `header` (1 = FAN1)."""
        super().__init__(coordinator, "fan_duty")
        self.header = header
        self._attr_unique_id = f"{self._attr_unique_id}_{header}"
        self._attr_translation_placeholders = {"fan": f"FAN{header}"}

    @property
    def native_value(self) -> int | None:
        """The duty the BMC is running the header at now."""
        fans = self.coordinator.data.fans
        return fans.duty.get(self.header) if fans else None

    @property
    def available(self) -> bool:
        """Available while the fan duty can be read."""
        return super().available and self.coordinator.data.fans is not None
