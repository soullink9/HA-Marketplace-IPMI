"""Buttons: power on, power off, shut down, reset, power cycle, diagnostic interrupt, clear the event log and
restart the BMC."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import override

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import IpmiClient
from .const import GROUP_ADVANCED_CONTROLS, GROUP_EVENT_LOG, GROUP_POWER_CONTROLS
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, async_add_when_present

PARALLEL_UPDATES = 1  # one command at a time to a BMC


@dataclass(frozen=True, kw_only=True)
class IpmiButtonDescription(ButtonEntityDescription):
    """A button, the command it sends, and its group."""

    press_fn: Callable[[IpmiClient], Awaitable[None]]
    group: str = GROUP_POWER_CONTROLS
    power: bool = True  # the power state changes, so read it again after a few seconds


BUTTONS: tuple[IpmiButtonDescription, ...] = (
    IpmiButtonDescription(key="power_on", press_fn=lambda client: client.power("on")),
    # Asks the operating system to shut down (an ACPI power button press): the gentle way.
    IpmiButtonDescription(key="shutdown", press_fn=lambda client: client.power("shutdown")),
    # Cuts the power at once, like holding the power button: unsaved work is lost.
    IpmiButtonDescription(key="power_off", press_fn=lambda client: client.power("off")),
    IpmiButtonDescription(
        key="reset", device_class=ButtonDeviceClass.RESTART, press_fn=lambda client: client.power("reset")
    ),
    IpmiButtonDescription(
        key="power_cycle", device_class=ButtonDeviceClass.RESTART, press_fn=lambda client: client.power("cycle")
    ),
    # A non-maskable interrupt: makes most operating systems stop with a crash dump. For debugging a hung server.
    IpmiButtonDescription(
        key="diagnostic_interrupt",
        group=GROUP_ADVANCED_CONTROLS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        press_fn=lambda client: client.power("diag"),
    ),
    IpmiButtonDescription(
        key="clear_event_log",
        group=GROUP_EVENT_LOG,
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda client: client.clear_sel(),
        power=False,
    ),
    IpmiButtonDescription(
        key="reset_bmc",
        group=GROUP_ADVANCED_CONTROLS,
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
        press_fn=lambda client: client.reset_bmc(),
        power=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the buttons of the groups the Configure form shows: any BMC takes these commands."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        return {
            description.key: (description.group, partial(IpmiButton, coordinator, description))
            for description in BUTTONS
        }

    async_add_when_present(entry, async_add_entities, "button", factories)


class IpmiButton(IpmiEntity, ButtonEntity):
    """A button that sends one command to the BMC."""

    entity_description: IpmiButtonDescription

    def __init__(self, coordinator: IpmiCoordinator, description: IpmiButtonDescription) -> None:
        """The button `description` describes."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @override
    async def async_press(self) -> None:
        """Send the command."""
        description = self.entity_description
        await self.coordinator.async_run(description.press_fn, self.coordinator.client, follow_power=description.power)
