"""Datumswerte aus "schreiben": Jahr, Monat und Tag stehen in drei Registern."""

from datetime import date

from homeassistant.components.date import DateEntity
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
        WeishauptDate(entry, coordinator, point)
        for coordinator, point in answered_points(entry, "datum")
    )


class WeishauptDate(WeishauptEntity, DateEntity):
    """Ein Datum, das Jahr zählt ab 2000."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> date | None:
        try:
            year, month, day = self.values
            return date(2000 + year, month, day)
        except (TypeError, ValueError):
            return None

    async def async_set_value(self, value: date) -> None:
        await self.async_write(value.year - 2000, value.month, value.day)
