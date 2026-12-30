"""Gerätebeschreibung laden und Rohwerte umrechnen."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import json
from pathlib import Path

from .bus import BusDevice
from .client import Address

DIRECTORY = Path(__file__).with_name("geraete")
SELECTION_FILE = Path(__file__).with_name("auswahl.json")
BURNER_MI = 0x07


@dataclass
class Variable:
    """Eine Variable aus der VDF an ihrer Adresse in dieser Anlage."""

    var: str
    address: Address
    name: str
    group: str
    signed: bool = False
    size: int = 1
    factor: float = 1
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    unit: str | None = None
    mask: int | None = None
    pos: int = 0
    values: dict[int, str] = field(default_factory=dict)
    setting: bool = False
    service: bool = False

    def decode(self, data: bytes | str | None) -> float | str | None:
        """Rohdaten -> Messwert oder Klartext. None heißt nicht vorhanden."""
        if data is None or isinstance(data, str):
            return data or None
        part = data[self.pos : self.pos + self.size]
        unsigned = int.from_bytes(part)
        raw = int.from_bytes(part, signed=self.signed)
        if self.mask:
            raw = (unsigned & self.mask) // (self.mask & -self.mask)
        if raw in self.values:
            return self.values[raw] or str(raw)
        if self._missing(unsigned):
            return None
        if self.values:
            return str(raw)
        return raw if self.factor == 1 else round(raw * self.factor, 4)

    def _missing(self, unsigned: int) -> bool:
        """Fehlende Fühler melden 0x80, 0x8000 oder 0x80000000."""
        if self.mask or unsigned != 1 << (8 * self.size - 1):
            return False
        if self.signed:
            return True
        # Ohne Vorzeichen kann 0x80 auch ein echter Wert sein.
        return self.size == 1 and (
            self.var == "N1_Voltage_02"
            or (self.maximum is not None and self.maximum / self.factor < 128)
        )

    def encode(self, value: float | str) -> bytes:
        """Messwert oder Klartext -> Rohdaten zum Schreiben."""
        if self.values:
            raw = next(raw for raw, text in self.values.items() if text == value)
        else:
            if not self.minimum <= value <= self.maximum:
                raise ValueError(f"{value} liegt außerhalb der Grenzen")
            raw = round(value / self.factor)
        return raw.to_bytes(self.size, signed=self.signed)

    @property
    def writable(self) -> bool:
        """Technisch schreibbar: ganzes Register mit Grenzen oder Klartexten."""
        return (
            self.setting
            and not self.address.text
            and self.mask is None
            and self.size == self.address.size
            and (bool(self.values) or None not in (self.minimum, self.maximum))
        )


def load_description(device: BusDevice) -> list[Variable] | None:
    """Lädt die Beschreibung genau zu dieser Firmware. None: keine vorhanden."""
    if device.description_id is None:
        return None
    code, release = device.description_id
    try:
        description = json.loads((DIRECTORY / f"{code}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if release not in description["releases"]:
        return None
    # Der Feuerungsautomat ist sicherheitsrelevant und bleibt immer nur lesbar.
    burner = any(mi == BURNER_MI for mi, _ in device.modules.values())
    result = []
    for v in description["variables"]:
        if not any(first <= release <= last for first, last in v["releases"]):
            continue
        module = device.modules.get(v["cadr"])
        if module is None or v["index"] < v["cadr"]:
            continue
        is_text = v["type"] == "str"
        mask = v.get("mask")
        values = {int(raw): text for raw, text in v.get("values", {}).items()}
        # Gleiche Texte unterscheiden, sonst wäre beim Schreiben unklar, welcher Code gemeint ist.
        count = Counter(values.values())
        values = {r: f"{t} ({r})" if t and count[t] > 1 else t for r, t in values.items()}
        if not values and mask and mask.bit_count() == 1:
            values = {0: "Aus", 1: "Ein"}
        result.append(
            Variable(
                var=v["var"],
                address=Address(
                    *module, v["index"] - v["cadr"], v["sub"], v.get("block", v["size"]), is_text
                ),
                name=v.get("name", v["var"]),
                group=v.get("group", ""),
                signed=v["type"] == "int",
                size=v["size"],
                factor=v.get("factor", 1),
                minimum=v.get("min"),
                maximum=v.get("max"),
                unit=v.get("unit"),
                mask=mask,
                pos=v.get("pos", 0),
                values=values,
                setting=v.get("setting", False) and not burner,
                service=v.get("service", False),
            )
        )
    return result


def matches(name: str, patterns: list[str]) -> bool:
    """Vergleicht einen Variablennamen mit Mustern wie MOD_HC_*."""
    return any(fnmatchcase(name.lower(), pattern.lower()) for pattern in patterns)


def option_variables(variables: list[Variable], selection: dict) -> list[Variable]:
    """Variablen, die etwas über die verbaute Ausstattung sagen."""
    return [v for v in variables if matches(v.var, selection["optionen"])]


def installed(
    variables: list[Variable], options: dict[str, bytes | str], selection: dict
) -> list[Variable]:
    """Entfernt Variablen, deren Ausstattung nachweislich nicht verbaut ist.

    options: Variablenname -> Rohdaten. Ohne Antwort bleibt alles erhalten.
    """
    hidden: list[str] = []
    for rule in selection["ausblenden"]:
        data = options.get(rule["option"])
        if data is not None and int.from_bytes(data) in rule["wenn"]:
            hidden += rule["variablen"]
    keep = selection["optionen"]
    return [v for v in variables if matches(v.var, keep) or not matches(v.var, hidden)]
