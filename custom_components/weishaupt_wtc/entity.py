"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from collections.abc import Iterator

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import WeishauptError
from .const import DOMAIN
from .coordinator import PlantDevice, Point, WeishauptConfigEntry, WeishauptCoordinator


def device_info(entry: WeishauptConfigEntry, device: PlantDevice) -> DeviceInfo:
    """Beschreibt ein Busgerät für Home Assistant."""
    bus = device.bus
    # Das Hauptmodul (MI/MX) bleibt gleich, wenn sich die Nummerierung am Bus ändert.
    main = "{:02x}{:02x}".format(*bus.modules[0]) if 0 in bus.modules else f"nr{bus.number}"
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_{main}")},
        manufacturer="Weishaupt",
        name=bus.name or f"Busgerät {bus.number}",
        model=bus.name or None,
        sw_version=bus.firmware or None,
    )


def answered_points(entry: WeishauptConfigEntry) -> Iterator[tuple[WeishauptCoordinator, Point]]:
    """Alle ausgewählten Werte, die das Gerät beim ersten Lesen beantwortet hat."""
    for coordinator in entry.runtime_data.coordinators:
        for point in coordinator.points:
            if point.variable.address in coordinator.data:
                yield coordinator, point


class WeishauptEntity(CoordinatorEntity[WeishauptCoordinator]):
    """Ein Wert der Heizung."""

    _attr_has_entity_name = True

    def __init__(
        self, entry: WeishauptConfigEntry, coordinator: WeishauptCoordinator, point: Point
    ) -> None:
        super().__init__(coordinator)
        self.variable = variable = point.variable
        self._attr_unique_id = f"{entry.entry_id}_{variable.address.hex}_{variable.var.lower()}"
        self._attr_name = variable.name
        self._attr_device_info = device_info(entry, point.device)
        # Fühler, die nicht angeschlossen sind, bleiben zunächst deaktiviert.
        self._attr_entity_registry_enabled_default = self.value is not None

    @property
    def available(self) -> bool:
        return super().available and self.variable.address in self.coordinator.data

    @property
    def value(self) -> float | str | None:
        """Aktueller Wert, None wenn nicht vorhanden."""
        return self.variable.decode(self.coordinator.data.get(self.variable.address))

    async def async_write(self, value: float | str) -> None:
        """Schreibt den Wert, aber nur bei einer Änderung (begrenzte Schreibzyklen)."""
        address = self.variable.address
        try:
            data = self.variable.encode(value)
            if data == self.coordinator.data.get(address):
                return
            await self.coordinator.client.write(address, data)
        except (WeishauptError, ValueError) as err:
            raise HomeAssistantError(f"{self.variable.name}: {err}") from err
        self.coordinator.data[address] = data
        self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()
