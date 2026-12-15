"""The base entity: every IPMI entity opts in to Home Assistant 2026.11's in-place entity ID change.

Home Assistant 2026.11 changes an entity's ID in place only when every class of the integration's own that defines
async_added_to_hass (or the other add and remove hooks) is covered by an async_entity_id_changed defined on it or on
a subclass; otherwise it removes the entity and adds it again. This applies that rule to every entity class, so it
holds whichever Home Assistant the tests run on.
"""

import inspect
from typing import Any

import fake_bmc
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity import Entity
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ipmi import binary_sensor, button, entity, event, number, select, sensor, switch
from custom_components.ipmi.const import DOMAIN

ADD_REMOVE_METHODS = ("async_prepare_to_add_to_hass", "async_added_to_hass", "async_will_remove_from_hass")


def entity_classes() -> list[type[Entity]]:
    """Every entity class the platforms define."""
    found = []
    for module in (binary_sensor, button, event, number, select, sensor, switch):
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if issubclass(cls, Entity) and cls.__module__ == module.__name__:
                found.append(cls)
    return found


class WholeDeviceInfo(dict[str, Any]):
    """A device info that fails when a field is set as an item. Home Assistant deprecates that (device infos are
    dataclasses now, and it stops working in 2027.12), but only warns on versions newer than the tests run on."""

    def __setitem__(self, key: str, value: Any) -> None:
        raise AssertionError(f"DeviceInfo[{key!r}] set as an item; build the DeviceInfo with every field")


@pytest.fixture
def whole_device_info(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every DeviceInfo IPMI builds is a WholeDeviceInfo."""
    monkeypatch.setattr(entity, "DeviceInfo", WholeDeviceInfo)


def test_renamed_in_place() -> None:
    """No class is left that would make Home Assistant remove and re-add the entity on a rename."""
    classes = entity_classes()
    assert len(classes) >= 12
    for entity_class in classes:
        own = [cls for cls in entity_class.__mro__ if cls.__module__.startswith("custom_components.")]
        owners = [cls for cls in own if "async_entity_id_changed" in cls.__dict__]
        assert owners, entity_class
        for cls in own:
            if any(method in cls.__dict__ for method in ADD_REMOVE_METHODS):
                assert any(issubclass(owner, cls) for owner in owners), f"{entity_class.__name__}: {cls.__name__}"


@pytest.mark.usefixtures("whole_device_info")
async def test_device_info_built_whole(hass: HomeAssistant, bmc: fake_bmc.FakeBmc, entry: MockConfigEntry) -> None:
    """The server's device gets its board, serial number, firmware and MAC without setting DeviceInfo items."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, entry.unique_id), entry.entry_id)
    assert device is not None
    assert (device.manufacturer, device.model, device.sw_version) == ("ASRockRack", "X570D4U-2L2T", "1.35.00")
    assert device.serial_number
    assert (dr.CONNECTION_NETWORK_MAC, "a8:a1:59:00:00:01") in device.connections
