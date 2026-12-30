"""Zeitprogramme: ein Textfeld je Wochentag."""

import asyncio

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import WeishauptError
from .coordinator import WeishauptConfigEntry
from .entity import WeishauptEntity
from .zeitprogramm import DAYS, PROGRAMS, change, format_day, parse

# Manche Werte übernimmt die Heizung erst nach ein paar Sekunden.
READBACK_DELAY = 3


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WeishauptConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hourly = entry.runtime_data.hourly
    async_add_entities(
        WeishauptProgramDay(entry, hourly, point, day)
        for point in hourly.points
        if point.kind == "programm"
        for day in range(len(DAYS))
    )


class WeishauptProgramDay(WeishauptEntity, TextEntity):
    """Die Schaltpunkte eines Tages, z. B. "05:30 Komfort, 23:00 Absenk"."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 255

    def __init__(self, entry, coordinator, point, day) -> None:
        super().__init__(entry, coordinator, point)
        name, self._levels = PROGRAMS[self.variable.var[:-3]]
        self._day = day
        self._addresses = [v.address for v in point.variables]
        self._attr_unique_id += f"_{day}"
        self._attr_name = f"{name} {DAYS[day]}"
        self._attr_entity_registry_enabled_default = True

    @property
    def native_value(self) -> str:
        data = self.coordinator.data
        return format_day(
            [int.from_bytes(data[a]) for a in self._addresses], self._day, self._levels
        )

    async def async_set_value(self, value: str) -> None:
        """Schreibt nur geänderte Werte und liest sie zurück."""
        client = self.coordinator.client
        try:
            days, points = parse(value, self._day, self._levels)
            async with self.coordinator.write_lock:
                # Frisch lesen: Am Gerät kann das Programm inzwischen geändert worden sein.
                current = await client.read(self._addresses)
                if len(current) != len(self._addresses):
                    raise WeishauptError("Programm nicht vollständig lesbar, nichts geändert")
                self.coordinator.data.update(current)
                week = change([int.from_bytes(current[a]) for a in self._addresses], days, points)
                changed = {
                    address: new.to_bytes(4)
                    for address, new in zip(self._addresses, week)
                    if current[address] != new.to_bytes(4)
                }
                for address, new in changed.items():
                    await client.write(address, new)
                    self.coordinator.data[address] = new
                if changed:
                    await asyncio.sleep(READBACK_DELAY)
                    answer = await client.read(list(changed))
                    self.coordinator.data.update(answer)
                    if answer != changed:
                        raise WeishauptError("anders zurückgelesen, bitte an der Heizung prüfen")
        except (WeishauptError, ValueError) as err:
            raise HomeAssistantError(f"{self.name}: {err}") from err
        finally:
            self.coordinator.async_update_listeners()
