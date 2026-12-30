"""Anlage einlesen und die ausgewählten Werte periodisch abfragen."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import timedelta
import json
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .bus import BusDevice, async_scan
from .client import Address, WeishauptClient, WeishauptError
from .const import DOMAIN
from .fehler import HISTORIES, STATISTIC
from .geraet import (
    SELECTION_FILE,
    Variable,
    installed,
    load_description,
    matches,
    option_variables,
)
from .waerme import HEAT, PERIOD
from .zeitprogramm import PROGRAMS, SUBS

_LOGGER = logging.getLogger(__name__)

WRITE_INTERVAL = 60
HOUR = 3600
# Art -> Zahl der aufeinanderfolgenden Register (Stunde, Minute bzw. Jahr, Monat, Tag)
PARTS = {"uhrzeit": 2, "datum": 3}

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
    hourly: WeishauptCoordinator | None = None


@dataclass
class Point:
    """Ein ausgewählter Wert eines Geräts, meist aus einer Variablen.

    kind: sensor, number, select, uhrzeit, datum, programm, fehler, statistik oder waerme.
    """

    device: PlantDevice
    variables: list[Variable]
    kind: str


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
    result: dict[int, list[Point]] = {}
    for device in plant.devices:
        by_name = {v.var: v for v in device.variables}
        for variable in device.variables:
            seconds = next((s for s, p in intervals if matches(variable.var, p)), None)
            settings = selection["schreiben"].get(variable.var)
            if settings is not None:
                point = _writable_point(device, variable, settings, by_name)
                seconds = seconds or WRITE_INTERVAL
            else:
                point = Point(device, [variable], "sensor")
            if seconds is not None:
                name = selection["namen"].get(variable.var, variable.name)
                # Manchen Werten fehlt die Einheit in der VDF.
                unit = selection["einheiten"].get(variable.var, variable.unit)
                point.variables[0] = replace(point.variables[0], name=name, unit=unit)
                result.setdefault(seconds, []).append(point)
    return result


def _writable_point(
    device: PlantDevice, variable: Variable, settings: dict, by_name: dict[str, Variable]
) -> Point:
    """Wendet die Einstellungen aus "schreiben" an. Ist es nicht schreibbar, wird nur gelesen."""
    if "min" in settings:
        variable = replace(
            variable,
            # Die eigenen Grenzen dürfen die der VDF nur einengen.
            minimum=max(settings["min"], variable.minimum),
            maximum=min(settings["max"], variable.maximum),
            step=settings["schritt"],
        )
    if "texte" in settings:
        variable = replace(variable, values={int(r): t for r, t in settings["texte"].items()})
    kind = settings.get("art") or ("select" if variable.values else "number")
    prefix, sub = variable.var[:-2], int(variable.var[-2:], 16)
    parts = [variable]
    parts += [by_name.get(f"{prefix}{sub + i:02X}") for i in range(1, PARTS.get(kind, 1))]
    if not all(v and v.writable for v in parts):
        _LOGGER.warning("%s ist nicht schreibbar und wird nur gelesen", variable.var)
        return Point(device, [variable], "sensor")
    return Point(device, parts, kind)


def hourly_points(plant: Plant) -> list[Point]:
    """Zeitprogramme, Fehlerlisten und Statistiken: viele Register, die sich selten ändern."""
    points = []
    for device in plant.devices:
        by_name = {v.var: v for v in device.variables}
        for prefix in PROGRAMS:
            week = [by_name.get(f"{prefix}_{sub:02X}") for sub in SUBS]
            if all(week):
                points.append(Point(device, week, "programm"))
        for head, blocks in HISTORIES.items():
            history = [
                v for v in device.variables
                if v.var.startswith((head, *blocks)) and v.address.sub >= 3
            ]
            if history:
                points.append(Point(device, history, "fehler"))
        if counters := [v for v in device.variables if v.var.startswith(STATISTIC) and v.group]:
            points.append(Point(device, counters, "statistik"))
        heat = [v for v in device.variables if HEAT.fullmatch(v.var) and PERIOD.search(v.name)]
        if heat:
            points.append(Point(device, heat, "waerme"))
    return points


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
        self.data = {}
        self.write_lock = asyncio.Lock()
        # Mehrere Variablen können sich ein Register teilen.
        self._addresses = list(dict.fromkeys(v.address for p in points for v in p.variables))

    async def _async_update_data(self) -> dict[Address, bytes | str]:
        try:
            return await self.client.read(self._addresses)
        except WeishauptError as err:
            raise UpdateFailed(str(err)) from err
