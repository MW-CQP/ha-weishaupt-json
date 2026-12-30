# ha-weishaupt-json

Home-Assistant-Integration für Weishaupt-WTC-Gasthermen über die lokale JSON-Schnittstelle (`CanApiJson`).

## Ablauf beim Start

1. **Busscan:** Modultabelle des Systemgeräts lesen (`01/00/5F03`). Ergebnis: alle Geräte mit ihren Modulen.
2. **Firmware:** Name und Softwarestand jedes Geräts lesen, z. B. `428.220.000` oder `04_AB_D` mit Bündel `334EE`.
3. **Beschreibung:** Dazu die Datei des Gerätecodes laden, z. B. `geraete/428.json`. Sie enthält alle bekannten Softwarestände, und bei jedem Eintrag steht unter `releases`, für welche Stände er gilt. Nur ein exakt bekannter Stand zählt, denn andere Stände können andere Register haben. Ohne Treffer erscheint das Gerät ohne Werte, und im Protokoll steht eine Warnung.
4. **Optionen:** Verbaute Ausstattung abfragen (Heizkreis, Zirkulation, Solar, Combi, Sensor VPT ...). Werte nicht verbauter Ausstattung fallen weg.
5. **Abfrage:** Die Werte aus `auswahl.json` werden periodisch gelesen. Register, die das Gerät ablehnt, bekommen keine Entität. Nicht angeschlossene Fühler sind zunächst deaktiviert.

## Einrichten

Die Gerätebeschreibungen sind nicht im Repository. Sie werden aus den VDF-Dateien von WEM-Diag erzeugt:

1. VDF-Dateien nach `.vdf` legen, dazu `texte.json` mit den Klartexten (`{"txt_FLAMME": "Flamme", ...}`).
2. `python tools/vdf_zu_json.py` ausführen. Das erzeugt `428.json` (Systemgerät) und `334.json` (Feuerungsautomat). Andere Geräte gehen mit ihrem Code, z. B. `python tools/vdf_zu_json.py 335`.
3. `custom_components/weishaupt_wtc` in den Ordner `custom_components` von Home Assistant kopieren und Home Assistant neu starten.
4. Unter **Einstellungen > Geräte & Dienste** die Integration „Weishaupt WTC“ hinzufügen.

In der Heizung muss die JSON-Schnittstelle ein- und das WEM-Portal ausgeschaltet sein. Die Heizung bedient nur einen Client: vorher WEM-Diag beenden und andere Integrationen deaktivieren, die sie abfragen.

## Werte auswählen

Alles steht in `custom_components/weishaupt_wtc/auswahl.json`. Namen sind VDF-Variablen, `*` steht für beliebige Zeichen. Nach einer Änderung die Integration neu laden.

| Abschnitt | Bedeutung |
|---|---|
| `lesen` | Abfrageintervall in Sekunden (mindestens 10) und die Werte dazu |
| `schreiben` | Werte, die als Zahl oder Auswahl einstellbar sind. Anfangs leer |
| `optionen` | Variablen, die die Ausstattung beschreiben |
| `ausblenden` | Welche Werte bei welcher Option wegfallen |

Welche Werte es an der eigenen Anlage gibt, zeigt die Diagnosedatei: Integration öffnen, Menü, **Diagnose herunterladen**. Sie enthält Geräte, Optionen und einen Katalog aller Werte mit Name, aktuellem Wert und `vermutlich_schreibbar`. Das Erstellen dauert etwa ein bis zwei Minuten.

## Schreiben

- Die VDF sagt nicht, ob ein Wert schreibbar ist. `vermutlich_schreibbar` heißt: WEM-Diag zeigt ihn in einem Einstellungsreiter.
- Der Feuerungsautomat (Codes 334 und 335) wird nie beschrieben, auch wenn eine seiner Variablen in `schreiben` steht.
- Unveränderte Werte werden nicht gesendet, denn der Speicher verträgt nur begrenzt viele Schreibvorgänge. Keine Automation laufend nachregeln lassen.
- Zeitprogramme lassen sich noch nicht bedienen.

## Tests

```
pip install pytest-homeassistant-custom-component
pytest
```

Die Tests simulieren eine Heizung. Unter Windows läuft das Testpaket von Home Assistant nicht ohne Anpassung, am einfachsten ist WSL.
