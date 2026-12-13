"""Numbers: the duty of each ASRock Rack fan header, when fan control is allowed in the Configure form."""

from functools import partial
from typing import override

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ASROCK_MIN_DUTY, GROUP_FAN_CONTROL
from .coordinator import IpmiConfigEntry, IpmiCoordinator
from .entity import EntityFactories, IpmiEntity, async_add_when_present

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: IpmiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a fan duty number per fan header, if the BMC has fan control (and the Fan control group is shown)."""

    def factories(coordinator: IpmiCoordinator) -> EntityFactories:
        fans = coordinator.data.fans
        if fans is None:
            return {}
        return {
            f"fan_duty_{header}": (GROUP_FAN_CONTROL, partial(FanDutyNumber, coordinator, header))
            for header in fans.headers
        }

    async_add_when_present(entry, async_add_entities, "number", factories)


class FanDutyNumber(IpmiEntity, NumberEntity):
    """A fan header's duty, 20-100 %. Setting it switches the fans to manual control (the others keep their
    current speed). The BMC won't go below 20 %, so a fan can't be stopped this way."""

    _attr_native_min_value = ASROCK_MIN_DUTY
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: IpmiCoordinator, header: int) -> None:
        """The duty control for fan header `header` (1 = FAN1)."""
        super().__init__(coordinator, "fan_duty_control")
        self.header = header
        self._attr_unique_id = f"{self._attr_unique_id}_{header}"
        self._attr_translation_placeholders = {"fan": f"FAN{header}"}

    @override
    @property
    def available(self) -> bool:
        """Available while the fans can be read."""
        return super().available and self.coordinator.data.fans is not None

    @override
    @property
    def native_value(self) -> float | None:
        """The duty the fan runs at now."""
        fans = self.coordinator.data.fans
        return fans.duty.get(self.header) if fans else None

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Run the fan at `value` percent."""
        await self.coordinator.async_run(self.coordinator.client.set_fan_duty, self.header, value)
