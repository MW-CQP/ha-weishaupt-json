"""Sensoren für alle Werte aus "lesen", dazu Fehlerliste, Fehlerstatistik und Wärmestatistik."""

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import WeishauptConfigEntry
from .entity import WeishauptEntity, answered_points
from .fehler import HISTORIES, STATISTIC, read_history
from .waerme import HEAT, period

DEVICE_CLASSES = {
    "°C": SensorDeviceClass.TEMPERATURE,
    "bar": SensorDeviceClass.PRESSURE,
    "kW": SensorDeviceClass.POWER,
    "W": SensorDeviceClass.POWER,
    "kWh": SensorDeviceClass.ENERGY,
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
        for coordinator, point in answered_points(entry, "sensor")
    )
    hourly = entry.runtime_data.hourly
    kinds = {
        "fehler": WeishauptErrorList,
        "statistik": WeishauptErrorStatistic,
        "waerme": WeishauptHeatStatistic,
    }
    async_add_entities(
        kinds[point.kind](entry, hourly, point) for point in hourly.points if point.kind in kinds
    )


class WeishauptSensor(WeishauptEntity, SensorEntity):
    """Ein Messwert oder Zustand."""

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        unit = self.variable.unit
        self._attr_native_unit_of_measurement = "lx" if unit == "lux" else unit
        self._attr_device_class = DEVICE_CLASSES.get(unit)
        if unit and self.variable.group.startswith("PROCESS"):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        # Energie: Nur der laufende Monat (26) und das laufende Jahr (32) zählen hoch.
        elif (
            self.variable.address.sub in (0x26, 0x32)
            if unit == "kWh"
            else self.variable.group == "COUNTER"
        ):
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING

    @property
    def native_value(self) -> float | str | None:
        return self.value


class _HourlySensor(WeishauptEntity, SensorEntity):
    """Fasst viele Register zusammen, die erst nach dem Start gelesen werden."""

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_entity_registry_enabled_default = True

    @property
    def available(self) -> bool:
        """Einzelne fehlende Register stören hier nicht."""
        return self.coordinator.last_update_success and bool(self.raw)

    @property
    def raw(self) -> dict[str, int]:
        data = self.coordinator.data
        return {v.var: int.from_bytes(data[v.address]) for v in self.variables if v.address in data}


class WeishauptErrorList(_HourlySensor):
    """Zustand: der neueste Eintrag. Attribut: die ganze Liste."""

    # Die Liste ist lang und muss nicht in die Datenbank.
    _unrecorded_attributes = frozenset({"fehler"})

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_name = "Fehlerliste"
        # Die Bezeichnungen kennt nur der Feuerungsautomat.
        known = [v for device in entry.runtime_data.devices for v in device.variables]
        self._names = {
            int(v.var[-2:], 16): v.name for v in known if v.var.startswith(STATISTIC) and v.group
        }
        self._texts = {v.var: v.values for v in known if v.values}
        self._prefix = next(p for p in HISTORIES if self.variable.var.startswith(p))

    @property
    def _entries(self) -> list[dict]:
        return read_history(self.raw, self._prefix, self._names, self._texts)

    @property
    def native_value(self) -> str:
        if not (entries := self._entries):
            return "Keine Einträge"
        return f"{entries[0]['zeit'] or 'Ohne Zeit'} {entries[0]['fehler']}"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"fehler": self._entries}


class WeishauptErrorStatistic(_HourlySensor):
    """Zustand: Summe aller Zähler. Attribute: Fehler, die schon aufgetreten sind."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_name = "Fehlerstatistik"

    @property
    def native_value(self) -> int:
        return sum(self.raw.values())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        names = {v.var: v.name for v in self.variables}
        counts = sorted(self.raw.items(), key=lambda item: -item[1])
        return {names[var]: count for var, count in counts if count}


class WeishauptHeatStatistic(_HourlySensor):
    """Zustand: erzeugte Wärme von gestern. Attribute: Tage, Monate und Jahre in kWh."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _unrecorded_attributes = frozenset({"tage", "monate", "jahre"})

    def __init__(self, entry, coordinator, point) -> None:
        super().__init__(entry, coordinator, point)
        self._attr_name = "Wärmestatistik"
        # Das erste Register hat schon einen eigenen Sensor.
        self._attr_unique_id = f"{entry.entry_id}_{self.variable.address.hex}_waermestatistik"

    @property
    def native_value(self) -> float | None:
        days = self.extra_state_attributes["tage"]
        newest = days.get(max(days, default=None), {})
        return round(sum(newest.values()), 2) if newest else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Je Zeitraum z. B. {"2026-12": {"heizung": 3257.48, "warmwasser": 321.11}}."""
        result = {"tage": {}, "monate": {}, "jahre": {}}
        today = dt_util.now().date()
        for variable, value in zip(self.variables, self.values, strict=True):
            if value is not None:
                kind, time = period(variable.name, today)
                use = "heizung" if HEAT.fullmatch(variable.var)[1] == "Hc" else "warmwasser"
                result[kind].setdefault(time, {})[use] = value
        return result
