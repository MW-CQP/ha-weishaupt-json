"""Anlage einlesen und die ausgewählten Werte periodisch abfragen."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import json
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .bus import BusDevice, async_scan
from .client import Address, WeishauptClient, WeishauptError
from .const import DOMAIN
from .geraet import (
    SELECTION_FILE,
    Variable,
    installed,
    load_description,
    matches,
    option_variables,
)

_LOGGER = logging.getLogger(__name__)

type WeishauptConfigEntry = ConfigEntry[Plant]


@dataclass
class PlantDevice:
    """Ein Busgerät mit den Variablen, die zu Firmware und Ausstattung passen."""

    bus: BusDevice
    described: bool
    variables: list[Variable]
    options: dict[str, float | str | None]


@dataclass
class Plant:
    """Die ganze Anlage."""

    client: WeishauptClient
    devices: list[PlantDevice]
    coordinators: list[WeishauptCoordinator] = field(default_factory=list)


@dataclass
class Point:
    """Ein ausgewählter Wert eines Geräts."""

    device: PlantDevice
    variable: Variable
    write: bool


async def async_read_plant(client: WeishauptClient, hass: HomeAssistant, selection: dict) -> Plant:
    """Busscan, passende Beschreibung je Firmware, verbaute Optionen."""
    devices = []
    for bus in await async_scan(client):
        variables = await hass.async_add_executor_job(load_description, bus)
        if variables is None:
            _LOGGER.warning(
                "Keine Beschreibung für %s, Firmware %s, Bündel %s (gesucht: %s)",
                bus.name, bus.firmware, bus.bundle, bus.description_id,
            )
            devices.append(PlantDevice(bus, False, [], {}))
            continue
        options = option_variables(variables, selection)
        answers = await client.read([v.address for v in options])
        raw = {v.var: answers[v.address] for v in options if v.address in answers}
        devices.append(
            PlantDevice(
                bus,
                True,
                installed(variables, raw, selection),
                {v.name: v.decode(answers.get(v.address)) for v in options},
            )
        )
        _LOGGER.debug("%s, Optionen: %s", bus, devices[-1].options)
    return Plant(client, devices)


def load_selection() -> dict:
    """Liest auswahl.json."""
    return json.loads(SELECTION_FILE.read_text(encoding="utf-8"))


def select_points(plant: Plant, selection: dict) -> dict[int, list[Point]]:
    """Ordnet jedem Abfrageintervall seine Werte zu. Der erste Treffer gewinnt."""
    intervals = sorted((max(10, int(s)), patterns) for s, patterns in selection["lesen"].items())
    slowest = intervals[-1][0] if intervals else 60
    result: dict[int, list[Point]] = {}
    for device in plant.devices:
        for variable in device.variables:
            write = matches(variable.var, selection["schreiben"])
            if write and not variable.writable:
                _LOGGER.warning("%s ist nicht schreibbar und wird nur gelesen", variable.var)
                write = False
            seconds = next((s for s, p in intervals if matches(variable.var, p)), None)
            if seconds is None and matches(variable.var, selection["schreiben"]):
                seconds = slowest
            if seconds is not None:
                result.setdefault(seconds, []).append(Point(device, variable, write))
    return result


class WeishauptCoordinator(DataUpdateCoordinator[dict[Address, bytes | str]]):
    """Liest alle Werte eines Intervalls."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: WeishauptConfigEntry,
        client: WeishauptClient,
        seconds: int,
        points: list[Point],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {seconds} s",
            update_interval=timedelta(seconds=seconds),
        )
        self.client = client
        self.points = points
        # Mehrere Variablen können sich ein Register teilen.
        self._addresses = list(dict.fromkeys(p.variable.address for p in points))

    async def _async_update_data(self) -> dict[Address, bytes | str]:
        try:
            return await self.client.read(self._addresses)
        except WeishauptError as err:
            raise UpdateFailed(str(err)) from err
