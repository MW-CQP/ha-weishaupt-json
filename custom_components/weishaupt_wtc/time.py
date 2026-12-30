"""Uhrzeiten aus "schreiben": Stunde und Minute stehen in zwei Registern."""

import asyncio
from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WeishauptConfigEntry
from .entity import WeishauptEntity, answered_points

# Die Oberfläche sendet beim Tippen jede Ziffer einzeln.
INPUT_SETTLE = 1.5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WeishauptConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        WeishauptTime(entry, coordinator, point)
        for coordinator, point in answered_points(entry, "uhrzeit")
    )


class WeishauptTime(WeishauptEntity, TimeEntity):
    """Eine Uhrzeit in Viertelstunden."""

    _attr_entity_category = EntityCategory.CONFIG
    _input = 0

    @property
    def native_value(self) -> time | None:
        try:
            return time(*self.values)
        except (TypeError, ValueError):
            return None

    async def async_set_value(self, value: time) -> None:
        self._input += 1
        current = self._input
        await asyncio.sleep(INPUT_SETTLE)
        if current != self._input:
            return
        if value.minute % 15 or value.second:
            raise HomeAssistantError(f"{self.name}: nur Viertelstunden, z. B. 22:45")
        await self.async_write(value.hour, value.minute)
