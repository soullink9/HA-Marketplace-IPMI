"""The base entity: every IPMI entity opts in to Home Assistant 2026.11's in-place entity ID change.

Home Assistant 2026.11 changes an entity's ID in place only when every class of the integration's own that defines
async_added_to_hass (or the other add and remove hooks) is covered by an async_entity_id_changed defined on it or on
a subclass; otherwise it removes the entity and adds it again. This applies that rule to every entity class, so it
holds whichever Home Assistant the tests run on.
"""

import inspect

from homeassistant.helpers.entity import Entity

from custom_components.ipmi import binary_sensor, button, event, number, select, sensor, switch

ADD_REMOVE_METHODS = ("async_prepare_to_add_to_hass", "async_added_to_hass", "async_will_remove_from_hass")


def entity_classes() -> list[type[Entity]]:
    """Every entity class the platforms define."""
    found = []
    for module in (binary_sensor, button, event, number, select, sensor, switch):
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if issubclass(cls, Entity) and cls.__module__ == module.__name__:
                found.append(cls)
    return found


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
