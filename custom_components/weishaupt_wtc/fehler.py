"""Fehlerliste mit Umgebungsdaten auswerten.

Je Platz sechs 16-Bit-Werte ab Subindex 3: Modul, Fehlerart, Jahr/Monat,
Tag/Wochentag, Stunde/Minute, Fehlercode. Der Feuerungsautomat speichert dazu
je Platz 16 Messwerte. Der Speicher ist ein Ring, also nicht nach Zeit sortiert.
"""

from datetime import datetime

# Kopf der Liste -> Blöcke mit den Umgebungsdaten. Der zweite Block enthält Platz 15.
HISTORIES = {
    "MOD_SM_ELSTER_HISTORY_1A_": (),
    "Elster_History_1a_": ("Elster_History_2a_", "Elster_History_2b_"),
}
STATISTIC = "Statistic_Error_"
KINDS = {1: "Fehler", 2: "Warnung"}

# Bezeichnung, Faktor und gegebenenfalls die Variable, die die Klartexte kennt.
ENVIRONMENT = (
    ("Ist-Betriebsart", 1, "Hs_Act_Operation_Mode_00"),
    ("Betriebsphase WTC", 1, "We_Monitor_Status_00"),
    ("Betriebsphase Brenner (Code)", 1, None),
    ("Istleistung in %", 0.01, None),
    ("Ionisationssignal", 1, None),
    ("Gasventil Ansteuersignal in %", 0.01, None),
    ("Kesseltemperatur in °C", 0.1, None),
    ("Vorlauftemperatur VPT in °C", 0.1, None),
    ("Rücklauftemperatur VPT in °C", 0.1, None),
    ("Abgastemperatur in °C", 0.1, None),
    ("Warmwassertemperatur in °C", 0.1, None),
    ("Volumenstrom VPT in l/h", 1, None),
    ("Brennerlaufzeit bis Fehler in s", 1, None),
    ("Brennerstarts seit letztem Fehler", 1, None),
    ("Warmwasser-Auslauftemperatur in °C", 0.1, None),
    ("Durchflussmenge in l/min", 0.1, None),
)


def error_name(module: int, kind: int, code: int, names: dict[int, str]) -> str:
    """names: Nummer aus der Fehlerstatistik -> "W22 Flammenausfall im Betrieb".

    Dort zählen Warnungen ab 0 und Fehler ab 128. Das gilt nur für Modulart 7.
    """
    number = code & 0x7F | (0x80 if kind == 1 else 0)
    return names[number] if module == 7 and number in names else f"Code {code}"


def read_history(
    data: dict[str, int], prefix: str, names: dict[int, str], texts: dict[str, dict[int, str]]
) -> list[dict]:
    """Alle Einträge, der neueste zuerst. data: Variablenname -> Rohwert."""
    result = []
    for slot in range(16):
        head = [data.get(f"{prefix}{3 + 6 * slot + i:02X}") for i in range(6)]
        if None in head or not head[5]:
            continue
        module, kind, year_month, day, clock, code = head
        time = None
        # Wochentag 0: Die Uhr der Heizung war nicht gestellt.
        if day & 0xFF:
            try:
                time = datetime(
                    2000 + (year_month >> 8), year_month & 0xFF, day >> 8, clock >> 8, clock & 0xFF
                ).strftime("%Y-%m-%d %H:%M")
            except ValueError:
                pass
        entry = {
            "zeit": time,
            "fehler": error_name(module >> 8, kind, code, names),
            "art": KINDS.get(kind, str(kind)),
            "modul": f"{module >> 8:02X}/{module & 0xFF:02X}",
        }
        if blocks := HISTORIES[prefix]:
            block, place = divmod(slot, 15)
            entry["umgebung"] = {}
            for i, (label, factor, source) in enumerate(ENVIRONMENT):
                raw = data.get(f"{blocks[block]}{3 + 16 * place + i:02X}")
                value = None if raw in (None, 0x8000) else round(raw * factor, 2)
                entry["umgebung"][label] = texts.get(source, {}).get(value) or value
        result.append(entry)
    return sorted(result, key=lambda e: e["zeit"] or "", reverse=True)
