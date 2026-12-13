"""Sensors: one for each numeric sensor the BMC has (temperatures, fans, voltages, currents, power...), plus
Health, the event log, power-on hours, DCMI power, ASRock Rack fan duty, and the BMC's details."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any, override

from homeassistant.components.sensor import (
    RestoreSensor,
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
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .client import BmcData, system_power
from .const import (
    GROUP_BMC_DETAILS,
    GROUP_EVENT_LOG,
    GROUP_FANS,
    GROUP_POWER_READINGS,
    HEALTH_STATES,
    MAX_ENERGY_GAP,
)
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, SdrEntity, async_add_when_present, reading_group

PARALLEL_UPDATES = 0  # every entity reads the coordinator's data; nothing is sent per entity

# The unit text states.UNITS gives -> (device class, Home Assistant unit). A unit not listed is shown as it is.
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
    """An event's timestamp (sel.py gives it as ISO 8601 text in UTC; one without a zone is read as local time)."""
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
        # The BMC's DCMI power reading, or the power supplies' input power added up
        value_fn=lambda coordinator, data: system_power(data)[0],
        exists_fn=lambda coordinator, data: system_power(data)[0] is not None,
        attributes_fn=lambda data: {"source": system_power(data)[1]},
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
                    partial(IpmiSensor, coordinator, description),
                )
        for key, reading in data.readings.items():
            if reading.kind == "numeric":
                found[f"sdr_{key}"] = (reading_group(reading), partial(SdrSensor, coordinator, key))
        if system_power(data)[0] is not None:
            found["energy"] = (GROUP_POWER_READINGS, lambda: EnergySensor(coordinator))
        if data.fans:
            for header in data.fans.headers:
                found[f"fan_duty_{header}"] = (GROUP_FANS, partial(FanDutySensor, coordinator, header))
        return found

    async_add_when_present(entry, async_add_entities, "sensor", factories)


class IpmiSensor(IpmiEntity, SensorEntity):
    """A fixed sensor."""

    entity_description: IpmiSensorDescription

    def __init__(self, coordinator: IpmiCoordinator, description: IpmiSensorDescription) -> None:
        """The sensor `description` describes."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @override
    @property
    def native_value(self) -> Any:
        """The value, from the latest data."""
        return self.entity_description.value_fn(self.coordinator, self.coordinator.data)

    @override
    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Extra detail (the health problems, the event's fields...)."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)


DISPLAY_PRECISION = {
    SensorDeviceClass.VOLTAGE: 2,
    SensorDeviceClass.CURRENT: 2,
    SensorDeviceClass.POWER: 0,
    SensorDeviceClass.TEMPERATURE: 1,
}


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
        # Home Assistant rounds volts to whole numbers by default, which hides 3.3 V vs 3.4 V; show what the BMC gives
        self._attr_suggested_display_precision = (
            0 if reading.unit == "RPM" else DISPLAY_PRECISION.get(device_class) if device_class else None
        )

    @override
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

    @override
    @property
    def native_value(self) -> int | None:
        """The duty the BMC is running the header at now."""
        fans = self.coordinator.data.fans
        return fans.duty.get(self.header) if fans else None

    @override
    @property
    def available(self) -> bool:
        """Available while the fan duty can be read."""
        return super().available and self.coordinator.data.fans is not None


class EnergySensor(IpmiEntity, RestoreSensor):
    """Energy used, in kWh: the Power consumption sensor's watts added up over time (the trapezoid rule, one step
    per update). Usable in Home Assistant's Energy dashboard. A gap longer than MAX_ENERGY_GAP (the BMC didn't
    answer, or Home Assistant was stopped) isn't counted, rather than guessed.
    """

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The energy sensor, starting from 0 kWh (or what it had before a restart)."""
        super().__init__(coordinator, "energy")
        self._attr_native_value = 0.0
        self._last: tuple[datetime, float] | None = None

    @override
    async def async_added_to_hass(self) -> None:
        """Carry on from the last total, and count from the current reading."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None and isinstance(last.native_value, int | float):
            self._attr_native_value = float(last.native_value)
        self._add_reading()

    @override
    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Renamed in place (see IpmiBaseEntity): the restored total and the last reading stay with the entity."""
        super().async_entity_id_changed(old_entity_id)

    @override
    @callback
    def _handle_coordinator_update(self) -> None:
        """Add the energy since the previous update."""
        self._add_reading()
        super()._handle_coordinator_update()

    def _add_reading(self) -> None:
        watts = system_power(self.coordinator.data)[0]
        now = dt_util.utcnow()
        if watts is None or not self.coordinator.last_update_success:
            self._last = None
            return
        if self._last is not None:
            then, before = self._last
            seconds = (now - then).total_seconds()
            if 0 < seconds <= MAX_ENERGY_GAP.total_seconds():
                kwh = (before + watts) / 2 * seconds / 3600 / 1000
                total = self._attr_native_value if isinstance(self._attr_native_value, float) else 0.0
                self._attr_native_value = round(total + kwh, 6)
        self._last = (now, watts)
