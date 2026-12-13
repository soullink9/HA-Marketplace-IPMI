"""Switches: Power (on powers on, off asks the operating system to shut down) and the identify LED."""

from typing import Any, override

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import GROUP_ADVANCED_CONTROLS, GROUP_POWER_CONTROLS
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, async_add_when_present

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the power switch and the identify LED, if their groups are shown."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        return {
            "power_switch": (GROUP_POWER_CONTROLS, lambda: PowerSwitch(coordinator)),
            "identify": (GROUP_ADVANCED_CONTROLS, lambda: IdentifySwitch(coordinator)),
        }

    async_add_when_present(entry, async_add_entities, "switch", factories)


class PowerSwitch(IpmiEntity, SwitchEntity):
    """The server's power. Turning it off is a graceful shutdown (an ACPI power button press), never a hard off:
    the Power off button is there for that."""

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The power switch."""
        super().__init__(coordinator, "power_switch")

    @override
    @property
    def is_on(self) -> bool:
        """On while the server is powered on."""
        return self.coordinator.data.chassis.power_on

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Power the server on."""
        await self.coordinator.async_run(self.coordinator.client.power, "on", follow_power=True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ask the operating system to shut down."""
        await self.coordinator.async_run(self.coordinator.client.power, "shutdown", follow_power=True)


class IdentifySwitch(IpmiEntity, SwitchEntity):
    """The identify (UID) LED, to find the server in a rack.

    Most BMCs report whether it's lit; for those that don't, the switch shows what it was last set to.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The identify LED switch."""
        super().__init__(coordinator, "identify")
        self._assumed: bool | None = None

    @override
    @property
    def assumed_state(self) -> bool:
        """True when the BMC doesn't report the LED's state."""
        return self.coordinator.data.chassis.identify is None

    @override
    @property
    def is_on(self) -> bool | None:
        """On while the LED is lit (temporarily or until turned off)."""
        state = self.coordinator.data.chassis.identify
        if state is None:
            return self._assumed
        return state != "off"

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Light the LED until it's turned off."""
        await self.coordinator.async_run(self.coordinator.client.identify, True)
        self._assumed = True
        self.async_write_ha_state()

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the LED off."""
        await self.coordinator.async_run(self.coordinator.client.identify, False)
        self._assumed = False
        self.async_write_ha_state()
