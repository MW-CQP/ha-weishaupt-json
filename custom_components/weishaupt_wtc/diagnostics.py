"""Diagnosedatei: gefundene Geräte, Optionen und Katalog aller Werte dieser Anlage.

Der Katalog ist die Grundlage für auswahl.json. Er wird beim Herunterladen
frisch gelesen, das dauert ein bis zwei Minuten.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import WeishauptConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WeishauptConfigEntry
) -> dict[str, Any]:
    plant = entry.runtime_data
    result = []
    for device in plant.devices:
        # Werte ohne Bezeichnung zeigt auch WEM-Diag nicht. Zeitprogramme haben je 112 Einträge.
        shown = [v for v in device.variables if v.group and "PROG" not in v.group]
        answers = await plant.client.read(list(dict.fromkeys(v.address for v in shown)))
        result.append(
            {
                "name": device.bus.name,
                "firmware": device.bus.firmware,
                "buendel": device.bus.bundle,
                "beschreibung": device.bus.description_id,
                "beschreibung_vorhanden": device.described,
                "module": {
                    f"{cadr:04X}": f"{mi:02X}/{mx:02X}"
                    for cadr, (mi, mx) in device.bus.modules.items()
                },
                "optionen": device.options,
                "katalog": [
                    {
                        "variable": v.var,
                        "name": v.name,
                        "gruppe": v.group,
                        "wert": v.decode(answers.get(v.address)),
                        "einheit": v.unit,
                        "antwortet": v.address in answers,
                        # Aus der VDF abgeleitet, erst ein Schreibversuch gibt Gewissheit.
                        "vermutlich_schreibbar": v.writable,
                        "kundendienst": v.service,
                    }
                    for v in shown
                ],
            }
        )
    return {"geraete": result}
