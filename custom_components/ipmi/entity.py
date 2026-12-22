"""The base entity (one device per server), and adding entities as the BMC reveals them.

Two kinds of entity:
- Fixed ones (Power, Health, the buttons...) have a translation key; their names are in translations/en.json and
  their icons in icons.json. Their unique ID is <server ID>_<key>.
- One for each sensor the BMC lists in its sensor data records (CPU Temp, FAN1, 12V, PSU1 Status...). Those
  names come from the BMC, so they're used as they are. Their unique ID is <server ID>_sdr_<sensor name>.

Some only exist once the BMC has said something about them: a sensor that has no reading while the server is off
can't be told apart as a number or a state until it has one, and a BMC may only answer some optional commands. So
each platform describes its entities as a function of the latest data, and async_add_when_present() adds the new
ones after each update.

Every entity belongs to a group (Temperatures, Fans, Power controls...) that the Configure form can hide; a few
(Powered on, Problem, Health) belong to none and are always there. Hiding a group removes its entities from Home
Assistant, so they don't linger as unavailable.
"""

from collections.abc import Callable
from typing import Any, override
from urllib.parse import urlsplit

from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .client import Reading
from .const import (
    CONF_BMC_URL,
    CONF_DASHBOARD,
    CONF_GROUPS,
    DEFAULT_GROUPS,
    DOMAIN,
    GROUP_FANS,
    GROUP_POWER_READINGS,
    GROUP_STATUS_SENSORS,
    GROUP_TEMPERATURES,
    GROUP_VOLTAGES,
)
from .coordinator import IpmiConfigEntry, IpmiCoordinator


def server_id(coordinator: IpmiCoordinator) -> str:
    """The server's stable ID: the config entry's unique ID (the system GUID), set by the config flow."""
    entry = coordinator.config_entry
    return entry.unique_id or entry.entry_id


def web_address(url: str) -> bool:
    """Whether `url` is a web page address (http or https, with a host)."""
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def bmc_url(entry: IpmiConfigEntry) -> str:
    """The BMC's web page: the address set in Configure, or https:// and the BMC's address."""
    custom = entry.options.get(CONF_DASHBOARD, {}).get(CONF_BMC_URL)
    if custom:
        return str(custom).strip()
    host = entry.data[CONF_HOST]
    return f"https://{host}" if ":" not in host else f"https://[{host}]"


def device_info(coordinator: IpmiCoordinator) -> DeviceInfo:
    """The server as a device: its board, serial number, BMC firmware, and a link to the BMC's web page.

    (The BIOS version is a sensor of its own: Home Assistant's device page has one firmware field, the BMC's.)
    """
    info = coordinator.client.info
    identifiers = {(DOMAIN, server_id(coordinator))}
    name = coordinator.config_entry.title
    configuration_url = bmc_url(coordinator.config_entry)
    if info is None:
        return DeviceInfo(identifiers=identifiers, name=name, configuration_url=configuration_url)
    # Built whole: device infos are dataclasses now, and setting a field as an item is deprecated (an error from
    # Home Assistant 2027.12).
    return DeviceInfo(
        identifiers=identifiers,
        name=name,
        configuration_url=configuration_url,
        manufacturer=info.manufacturer,
        model=info.model,
        serial_number=info.serial,
        sw_version=info.bmc_firmware,
        connections={(CONNECTION_NETWORK_MAC, format_mac(info.mac_address))} if info.mac_address else set(),
    )


class IpmiBaseEntity(CoordinatorEntity[IpmiCoordinator]):
    """What every IPMI entity shares: named by Home Assistant's rules, and renamed in place."""

    _attr_has_entity_name = True

    @override
    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Opt in to Home Assistant 2026.11's in-place rename: when the user changes the entity ID, the entity is
        updated instead of removed and added again (mandatory from 2027.11).

        Nothing here is keyed on the entity ID (the event log and the dashboard find entities through the
        coordinator and the entity registry), so there is nothing to re-key.
        """
        super().async_entity_id_changed(old_entity_id)


class IpmiEntity(IpmiBaseEntity):
    """Base for every entity with a fixed role (Power, Health, the buttons...): shared device, naming, unique ID."""

    def __init__(self, coordinator: IpmiCoordinator, key: str) -> None:
        """An entity with a translation key `key` (its name and icon come from the translations)."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{server_id(coordinator)}_{key}"
        self._attr_device_info = device_info(coordinator)
        self._attr_translation_key = key


class SdrEntity(IpmiBaseEntity):
    """Base for an entity made from one of the BMC's sensors; named as the BMC names it."""

    def __init__(self, coordinator: IpmiCoordinator, key: str) -> None:
        """The entity for the sensor `key` (its name in the SDR)."""
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = f"{server_id(coordinator)}_sdr_{slugify(key)}"
        self._attr_device_info = device_info(coordinator)
        self._attr_name = key

    @property
    def reading(self) -> Reading | None:
        """The sensor's latest reading (None if the BMC stopped listing it)."""
        return self.coordinator.data.readings.get(self.key)

    @override
    @property
    def available(self) -> bool:
        """Available while the BMC answers and has a reading for this sensor."""
        reading = self.reading
        return super().available and reading is not None and reading.available

    @override
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The sensor's IPMI type, health and asserted states (thresholds crossed, presence, failures)."""
        reading = self.reading
        if reading is None:
            return {}
        # plus the limits the BMC checks it against (upper_critical...), which the Home Lab dashboard shows
        return {
            "sensor_type": reading.sensor_type,
            "health": reading.health,
            "states": list(reading.states),
            **reading.thresholds,
        }


def reading_group(reading: Reading) -> str:
    """The group a BMC sensor belongs to, from its unit (or its IPMI type when it has no unit)."""
    if reading.kind == "discrete":
        return GROUP_STATUS_SENSORS
    if reading.unit in ("°C", "°F", "K") or reading.sensor_type == "Temperature":
        return GROUP_TEMPERATURES
    if reading.unit == "RPM" or reading.sensor_type == "Fan":
        return GROUP_FANS
    if reading.unit == "V" or reading.sensor_type == "Voltage":
        return GROUP_VOLTAGES
    if reading.unit in ("A", "W", "VA") or reading.sensor_type in ("Current", "Power Supply", "Power Unit"):
        return GROUP_POWER_READINGS
    return GROUP_STATUS_SENSORS


def shown_groups(entry: IpmiConfigEntry) -> set[str]:
    """The groups the Configure form has turned on."""
    return set(entry.options.get(CONF_GROUPS, DEFAULT_GROUPS))


# {key: (group, or None for always shown; function that makes the entity)}
type EntityFactories = dict[str, tuple[str | None, Callable[[], Entity]]]


@callback
def async_add_when_present(
    entry: IpmiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    platform: str,
    factories: Callable[[IpmiCoordinator], EntityFactories],
) -> None:
    """Add each entity `factories(coordinator)` names, now and after every update that names a new one.

    An entity in a group the Configure form hides isn't added, and is removed from the entity registry if an
    earlier setup added it.
    """
    coordinator = entry.runtime_data
    groups = shown_groups(entry)
    registry = er.async_get(coordinator.hass)
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new: list[Entity] = []
        for key, (group, make) in factories(coordinator).items():
            if key in known:
                continue
            known.add(key)
            entity = make()
            if group is None or group in groups:
                new.append(entity)
            elif entity.unique_id and (entity_id := registry.async_get_entity_id(platform, DOMAIN, entity.unique_id)):
                registry.async_remove(entity_id)
        if new:
            async_add_entities(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
