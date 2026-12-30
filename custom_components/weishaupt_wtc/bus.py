"""Busscan: Welche Geräte hängen am Bus und welche Firmware haben sie?

Das Systemgerät führt eine Modultabelle:
    01/00/5F03.00   1 Byte  Zahl der Module
    01/00/5F03.01+  8 Byte  MI, MX, 2 Byte unbekannt, CADR (2 Byte), Position, Gerätenummer
CADR ist die Basisadresse aus der VDF: Objektindex = VDF-Index - CADR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re

from .client import Address, WeishauptClient, WeishauptError

_LOGGER = logging.getLogger(__name__)

BUNDLE_MI = 0x0A


@dataclass
class BusDevice:
    """Ein Gerät am Bus."""

    number: int
    # CADR -> (MI, MX)
    modules: dict[int, tuple[int, int]] = field(default_factory=dict)
    name: str = ""
    firmware: str = ""
    bundle: str = ""
    hardware: str = ""
    date: str = ""
    serial: int = 0

    @property
    def description_id(self) -> tuple[int, int] | None:
        """(Gerätecode, Softwarestand) und damit die passende VDF.

        "428.220.000" nennt beides. "04_AB_D" nennt nur den Stand, der Code
        steht dann im Bündelnamen, z. B. "334EE".
        """
        if match := re.match(r"(\d{3})\.(\d{3})\b", self.firmware):
            return int(match[1]), int(match[2])
        release = re.match(r"(\d+)(?!\d|\.)", self.firmware)
        code = re.match(r"\d{3}", self.bundle)
        if release and code:
            return int(code[0]), int(release[1])
        return None


async def async_scan(client: WeishauptClient) -> list[BusDevice]:
    """Liest die Modultabelle und die Firmware aller Geräte."""
    count_address = Address(1, 0, 0x5F03, 0, 1)
    count = (await client.read([count_address])).get(count_address)
    if not count or not count[0]:
        raise WeishauptError("Busscan: keine Modultabelle")
    addresses = [Address(1, 0, 0x5F03, i, 8) for i in range(1, count[0] + 1)]
    entries = await client.read(addresses)
    if len(entries) != len(addresses):
        raise WeishauptError("Busscan: Modultabelle unvollständig")

    devices: dict[int, BusDevice] = {}
    for entry in entries.values():
        mi, mx, number = entry[0], entry[1], entry[7]
        device = devices.setdefault(number, BusDevice(number))
        device.modules[int.from_bytes(entry[4:6])] = (mi, mx)

    for device in devices.values():
        if 0 not in device.modules:
            _LOGGER.warning("Busgerät %s hat kein Hauptmodul: %s", device.number, device.modules)
            continue
        main = device.modules[0]
        name = Address(*main, 0x1008, 0, 0x1C, text=True)
        firmware = Address(*main, 0x100A, 0, 0x0D, text=True)
        hardware = Address(*main, 0x1009, 0, 6, text=True)
        date = Address(*main, 0x2011, 0, 6, text=True)
        serial = Address(*main, 0x1018, 4, 4)
        wanted = [name, firmware, hardware, date, serial]
        bundle = None
        if module := next((m for m in device.modules.values() if m[0] == BUNDLE_MI), None):
            bundle = Address(*module, 0x2500, 0, 5, text=True)
            wanted.append(bundle)
        # Was ein Gerät nicht kennt, fehlt in der Antwort.
        texts = await client.read(wanted)
        device.name = texts.get(name, "")
        device.firmware = texts.get(firmware, "")
        device.bundle = texts.get(bundle, "")
        device.hardware = texts.get(hardware, "")
        device.date = texts.get(date, "")
        device.serial = int.from_bytes(texts.get(serial, b""))
        if not device.firmware:
            raise WeishauptError(f"Busscan: Firmware von Gerät {device.number} nicht lesbar")
    return sorted(devices.values(), key=lambda d: d.number)
