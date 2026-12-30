"""Wärmestatistik: erzeugte Wärme der letzten Tage, Monate und Jahre."""

from __future__ import annotations

from datetime import date, timedelta
import re

HEAT = re.compile(r"DEV_Stat_Hs_Qntyheat_(Hc|Dhw)_[0-9A-F]{2}")
# Welcher Zeitraum in einem Register steht, unterscheidet sich je Firmware und steht nur im Namen.
PERIOD = re.compile(r"(Tag|Monat|Monat Vorjahr|Jahr) (\d+)\b")


def period(name: str, today: date) -> tuple[str, str]:
    """"Energie WTC Heizung [ Monat 2]" -> ("monate", "2026-11").

    Tag 1 ist gestern, Monat 1 und Jahr 1 laufen noch.
    """
    kind, count = PERIOD.search(name).groups()
    number = int(count)
    if kind == "Tag":
        return "tage", (today - timedelta(days=number)).isoformat()
    if kind == "Jahr":
        return "jahre", str(today.year + 1 - number)
    if kind == "Monat Vorjahr":
        number += 12
    year, month = divmod(today.year * 12 + today.month - number, 12)
    return "monate", f"{year}-{month + 1:02}"
