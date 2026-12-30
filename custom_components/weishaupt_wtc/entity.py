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
        hw_version=bus.hardware or None,
        serial_number=str(bus.serial) if bus.serial else None,
    )


def answered_points(
    entry: WeishauptConfigEntry, kind: str
) -> Iterator[tuple[WeishauptCoordinator, Point]]:
    """Ausgewählte Werte einer Art, die das Gerät beim ersten Lesen beantwortet hat."""
    for coordinator in entry.runtime_data.coordinators:
        for point in coordinator.points:
            if point.kind == kind and all(
                v.address in coordinator.data for v in point.variables
            ):
                yield coordinator, point


class WeishauptEntity(CoordinatorEntity[WeishauptCoordinator]):
    """Ein Wert der Heizung."""

    _attr_has_entity_name = True

    def __init__(
        self, entry: WeishauptConfigEntry, coordinator: WeishauptCoordinator, point: Point
    ) -> None:
        super().__init__(coordinator)
        self.variables = point.variables
        self.variable = variable = point.variables[0]
        self._attr_unique_id = f"{entry.entry_id}_{variable.address.hex}_{variable.var.lower()}"
        self._attr_name = variable.name
        self._attr_device_info = device_info(entry, point.device)
        # Fühler, die nicht angeschlossen sind, bleiben zunächst deaktiviert.
        self._attr_entity_registry_enabled_default = self.value is not None

    @property
    def available(self) -> bool:
        return super().available and all(
            v.address in self.coordinator.data for v in self.variables
        )

    @property
    def value(self) -> float | str | None:
        """Aktueller Wert, None wenn nicht vorhanden."""
        return self.variable.decode(self.coordinator.data.get(self.variable.address))

    @property
    def values(self) -> list[float | str | None]:
        """Werte aller Register, z. B. Stunde und Minute."""
        return [v.decode(self.coordinator.data.get(v.address)) for v in self.variables]

    async def async_write(self, *values: float | str) -> None:
        """Schreibt die Werte, aber nur bei einer Änderung (begrenzte Schreibzyklen)."""
        try:
            new = {v.address: v.encode(x) for v, x in zip(self.variables, values, strict=True)}
            changed = {a: d for a, d in new.items() if d != self.coordinator.data.get(a)}
            if not changed:
                return
            for address, data in changed.items():
                await self.coordinator.client.write(address, data)
                self.coordinator.data[address] = data
        except (WeishauptError, ValueError) as err:
            raise HomeAssistantError(f"{self.name}: {err}") from err
        finally:
            self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()
