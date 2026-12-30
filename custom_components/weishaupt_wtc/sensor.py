"""Sensoren für alle Werte aus "lesen"."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WeishauptConfigEntry
from .entity import WeishauptEntity, answered_points

DEVICE_CLASSES = {
    "°C": SensorDeviceClass.TEMPERATURE,
    "bar": SensorDeviceClass.PRESSURE,
    "kW": SensorDeviceClass.POWER,
    "W": SensorDeviceClass.POWER,
    "V": SensorDeviceClass.VOLTAGE,
    "lux": SensorDeviceClass.ILLUMINANCE,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WeishauptConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        WeishauptSensor(entry, coordinator, point)
        for coordinator, point in answered_points(entry)
        if not point.write
    )


class WeishauptSensor(WeishauptEntity, SensorEntity):
    """Ein Messwert oder Zustand."""

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        unit = point.variable.unit
        self._attr_native_unit_of_measurement = "lx" if unit == "lux" else unit
        self._attr_device_class = DEVICE_CLASSES.get(unit)
        if unit and point.variable.group.startswith("PROCESS"):
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | str | None:
        return self.value
