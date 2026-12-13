"""Selects: power restore policy, next boot device, and (ASRock Rack, with fan control allowed) the fan mode."""

from typing import Any, override

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BOOT_DEVICES, GROUP_ADVANCED_CONTROLS, GROUP_FAN_CONTROL, RESTORE_POLICIES
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, async_add_when_present

PARALLEL_UPDATES = 1

FAN_MODES = ["auto", "manual"]


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the selects this BMC supports."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        data = coordinator.data
        found: EntityFactories = {}
        if data.chassis.restore_policy is not None:
            found["power_restore_policy"] = (GROUP_ADVANCED_CONTROLS, lambda: RestorePolicySelect(coordinator))
        if data.boot_device is not None:
            found["boot_device"] = (GROUP_ADVANCED_CONTROLS, lambda: BootDeviceSelect(coordinator))
        if data.fans is not None:
            found["fan_mode"] = (GROUP_FAN_CONTROL, lambda: FanModeSelect(coordinator))
        return found

    async_add_when_present(entry, async_add_entities, "select", factories)


class RestorePolicySelect(IpmiEntity, SelectEntity):
    """What the server does when mains power comes back after a power cut."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(RESTORE_POLICIES.values())

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The power restore policy select."""
        super().__init__(coordinator, "power_restore_policy")

    @override
    @property
    def current_option(self) -> str | None:
        """The policy the BMC reports."""
        return self.coordinator.data.chassis.restore_policy

    @override
    async def async_select_option(self, option: str) -> None:
        """Set the policy."""
        await self.coordinator.async_run(self.coordinator.client.set_restore_policy, option)


class BootDeviceSelect(IpmiEntity, SelectEntity):
    """The device the server boots from next time (the BIOS clears the choice after that boot).

    "default" means no override: the BIOS's own boot order.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(BOOT_DEVICES)

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The next boot device select."""
        super().__init__(coordinator, "boot_device")

    @override
    @property
    def current_option(self) -> str | None:
        """The override the BMC holds now."""
        return self.coordinator.data.boot_device

    @override
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Whether the BIOS keeps the override beyond the next boot."""
        return {"persistent": self.coordinator.data.boot_persistent}

    @override
    async def async_select_option(self, option: str) -> None:
        """Boot from `option` next time."""
        await self.coordinator.async_run(self.coordinator.client.set_boot_device, option)


class FanModeSelect(IpmiEntity, SelectEntity):
    """ASRock Rack fan mode: the BMC's own fan curve (auto) or fixed duty per fan (manual).

    Manual holds each fan at the speed it's running at when switched; set each fan's duty with its Fan duty
    number. Going back to auto hands every fan back to the BMC.
    """

    _attr_options = FAN_MODES

    def __init__(self, coordinator: IpmiCoordinator) -> None:
        """The fan mode select."""
        super().__init__(coordinator, "fan_mode")

    @override
    @property
    def available(self) -> bool:
        """Available while the fans can be read."""
        return super().available and self.coordinator.data.fans is not None

    @override
    @property
    def current_option(self) -> str | None:
        """The mode, or unknown when the BMC can't report it and it hasn't been set since starting."""
        fans = self.coordinator.data.fans
        if fans is None or fans.manual is None:
            return None
        return "manual" if fans.manual else "auto"

    @override
    async def async_select_option(self, option: str) -> None:
        """Switch the fans to auto or manual."""
        client = self.coordinator.client
        await self.coordinator.async_run(client.set_fans_manual if option == "manual" else client.set_fans_auto)
