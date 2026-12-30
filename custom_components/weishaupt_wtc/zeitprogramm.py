"""Wochenprogramme umrechnen.

Ab Subindex 3 stehen sieben Tage, Montag zuerst, mit je 16 Werten zu 4 Byte:
eine Tagesgruppe (Tage mit gleichem Ablauf haben dieselbe Nummer) und bis zu
15 Schaltpunkte. 0 heißt unbelegt.
    Bit 0-11   Minuten seit Mitternacht
    Bit 12-15  Niveau
    Bit 16-31  im ganzen Programm gleich, Bedeutung unbekannt
"""

import re

DAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
SHORT = [day[:2].lower() for day in DAYS]
PER_DAY = 16
SUBS = range(3, 3 + 7 * PER_DAY)

_HEATING = {"Absenk": 1, "Normal": 2, "Komfort": 3}
# Variablenname ohne Subindex -> (Bezeichnung, Niveaus)
PROGRAMS = {
    "MOD_HC_RoomTimeProgramm_1": ("Zeitprogramm Heizung 1", _HEATING),
    "MOD_HC_RoomTimeProgramm_2": ("Zeitprogramm Heizung 2", _HEATING),
    "MOD_HC_RoomTimeProgramm_3": ("Zeitprogramm Heizung 3", _HEATING),
    "MOD_DHW_WW_Prog_1": ("Zeitprogramm Warmwasser", {"Absenk": 1, "Normal": 2}),
    "MOD_DHW_Zirk_Prog_1": ("Zeitprogramm Zirkulation", {"Aus": 1, "Ein": 2}),
}


def format_day(week: list[int], day: int, levels: dict[str, int]) -> str:
    """Ein Tag als Text: "00:00 Absenk, 05:30 Komfort, 23:00 Absenk"."""
    names = {level: name for name, level in levels.items()}
    points = []
    for value in week[day * PER_DAY + 1 : (day + 1) * PER_DAY]:
        if value:
            hour, minute = divmod(value & 0xFFF, 60)
            level = value >> 12 & 0xF
            points.append(f"{hour:02d}:{minute:02d} {names.get(level, f'Niveau{level}')}")
    return ", ".join(points)


def parse(text: str, day: int, levels: dict[str, int]) -> tuple[range, list[tuple[int, int]]]:
    """"Mo-Fr: 05:30 Komfort, 23:00 Absenk" -> Tage und (Minuten, Niveau).

    Ohne Tagesangabe gilt der Text für den Tag day.
    """
    days = range(day, day + 1)
    names = "|".join(SHORT)
    if match := re.fullmatch(rf"\s*({names})(?:\s*-\s*({names}))?\s*:(.*)", text, re.I):
        first = SHORT.index(match[1].lower())
        last = SHORT.index((match[2] or match[1]).lower())
        if last < first:
            raise ValueError("Tage bitte in der Reihenfolge Mo bis So angeben")
        days, text = range(first, last + 1), match[3]

    known = {name.lower(): level for name, level in levels.items()}
    points = []
    for part in text.split(","):
        match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s+(\w+)\s*", part)
        if not match or match[3].lower() not in known:
            raise ValueError(
                f"„{part.strip()}“ ist ungültig. Beispiel: 05:30 {list(levels)[-1]}. "
                f"Niveaus: {', '.join(levels)}"
            )
        hour, minute = int(match[1]), int(match[2])
        if hour > 23 or minute not in (0, 15, 30, 45):
            raise ValueError(f"{match[1]}:{match[2]}: nur Viertelstunden von 00:00 bis 23:45")
        points.append((60 * hour + minute, known[match[3].lower()]))
    minutes = [point[0] for point in points]
    if minutes != sorted(set(minutes)):
        raise ValueError("Die Schaltpunkte müssen nach Uhrzeit geordnet sein")
    # In der Heizung beginnt jeder Tag um 00:00, sonst gilt das letzte Niveau weiter.
    if minutes[0] != 0:
        points.insert(0, (0, points[-1][1]))
    if len(points) >= PER_DAY:
        raise ValueError(f"Höchstens {PER_DAY - 1} Schaltpunkte je Tag")
    return days, points


def _groups(schedules: list[list[int]]) -> list[int]:
    numbers: dict[tuple[int, ...], int] = {}
    return [numbers.setdefault(tuple(s), len(numbers) + 1) for s in schedules]


def change(week: list[int], days: dict[int, list[tuple[int, int]]]) -> list[int]:
    """Neue Woche mit den Schaltpunkten der angegebenen Tage. ValueError, wenn das Programm nicht wie erwartet aufgebaut ist."""
    schedules = [week[i + 1 : i + PER_DAY] for i in range(0, len(week), PER_DAY)]
    markers = {value >> 16 for schedule in schedules for value in schedule if value}
    if len(markers) != 1 or week[::PER_DAY] != _groups(schedules):
        raise ValueError("Unerwarteter Aufbau des Zeitprogramms, nichts geändert")
    marker = markers.pop()
    for day, points in days.items():
        schedule = [marker << 16 | level << 12 | minutes for minutes, level in points]
        schedules[day] = schedule + [0] * (PER_DAY - 1 - len(schedule))
    return [v for group, s in zip(_groups(schedules), schedules) for v in (group, *s)]
