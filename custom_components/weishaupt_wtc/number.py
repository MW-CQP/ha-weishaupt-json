"""Zahlenwerte aus "schreiben"."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WeishauptConfigEntry
from .entity import WeishauptEntity, answered_points


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WeishauptConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        WeishauptNumber(entry, coordinator, point)
        for coordinator, point in answered_points(entry, "number")
    )


class WeishauptNumber(WeishauptEntity, NumberEntity):
    """Eine einstellbare Zahl mit den Grenzen aus auswahl.json oder der VDF."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_native_min_value = self.variable.minimum
        self._attr_native_max_value = self.variable.maximum
        self._attr_native_step = self.variable.step or self.variable.factor
        self._attr_native_unit_of_measurement = self.variable.unit

    @property
    def native_value(self) -> float | None:
        return self.value

    async def async_set_native_value(self, value: float) -> None:
        await self.async_write(value)
