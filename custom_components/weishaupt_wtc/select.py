"""Auswahlwerte aus "schreiben"."""

from homeassistant.components.select import SelectEntity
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
        WeishauptSelect(entry, coordinator, point)
        for coordinator, point in answered_points(entry)
        if point.write and point.variable.values
    )


class WeishauptSelect(WeishauptEntity, SelectEntity):
    """Eine Einstellung mit festen Klartexten."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_options = list(dict.fromkeys(t for t in point.variable.values.values() if t))

    @property
    def current_option(self) -> str | None:
        return self.value if self.value in self.options else None

    async def async_select_option(self, option: str) -> None:
        await self.async_write(option)
