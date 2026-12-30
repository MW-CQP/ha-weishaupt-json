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

## Dashboard

Nach der Einrichtung erscheint in der Seitenleiste **Heizung**, es ist nichts weiter zu installieren.

- **Übersicht:** Messwerte und Temperaturverlauf. Ein Klick auf einen Wert öffnet seine Details.
- **Statistik:** Erzeugte Wärme für Heizung und Warmwasser (12 Tage, 12 Monate, 5 Jahre), Brennerstarts, Betriebsstunden, Wartungsintervall und Zeit bis zur Wartung. Erzeugte Wärme ist nicht der Gasverbrauch.
- **Heizkurve:** Diagramm und Einstellungen. Änderungen sind sofort als Vorschau zu sehen. Weishaupt veröffentlicht keine Formel, die Kurve ist an das Diagramm der Anleitung 83309301 angenähert (Abweichung bis etwa 2 K).
- **Zeitprogramme:** Niveau wählen und Zeiträume in den Zeitplan ziehen oder mit „Zeitraum eintragen“ eingeben.
- **Einstellungen:** Betriebsart, Warmwasser, Party und Urlaub.
- **Fehler:** Fehlerlisten mit Umgebungsdaten und Fehlerstatistik.

Unter jeder Seite stehen die ID-Daten aller Geräte am Bus: Gerätetyp, Fertigungsdatum, Software- und Hardwareversion, Seriennummer und Version VPT, soweit das Gerät sie meldet.

Geschrieben wird erst mit **Speichern** und nur, was sich geändert hat. Das Dashboard steht in `custom_components/weishaupt_wtc/frontend/heizung.js`. Fehlt ein Wert in `auswahl.json`, fehlt er auch im Dashboard.

## Werte auswählen

Alles steht in `custom_components/weishaupt_wtc/auswahl.json`. Namen sind VDF-Variablen. Bei `lesen`, `optionen` und `ausblenden` steht `*` für beliebige Zeichen. Nach einer Änderung die Integration neu laden.

| Abschnitt | Bedeutung |
|---|---|
| `lesen` | Abfrageintervall in Sekunden (mindestens 10) und die Werte dazu |
| `schreiben` | Einstellbare Werte. `min`, `max` und `schritt` engen die Grenzen der VDF ein, `texte` benennt Codes, `art` ist `uhrzeit` oder `datum`. `{}` übernimmt alles aus der VDF |
| `namen` | Eigene Bezeichnungen |
| `einheiten` | Einheiten, die in der VDF fehlen |
| `optionen` | Variablen, die die Ausstattung beschreiben |
| `ausblenden` | Welche Werte bei welcher Option wegfallen |

Welche Werte es an der eigenen Anlage gibt, zeigt die Diagnosedatei: Integration öffnen, Menü, **Diagnose herunterladen**. Sie enthält Geräte, Optionen und einen Katalog aller Werte mit Name, aktuellem Wert und `vermutlich_schreibbar`. Das Erstellen dauert etwa ein bis zwei Minuten.

## Schreiben

- Die VDF sagt nicht, ob ein Wert schreibbar ist. `vermutlich_schreibbar` heißt: WEM-Diag zeigt ihn in einem Einstellungsreiter.
- Der Feuerungsautomat (Codes 334 und 335) wird nie beschrieben, auch wenn eine seiner Variablen in `schreiben` steht.
- Unveränderte Werte werden nicht gesendet, denn der Speicher verträgt nur begrenzt viele Schreibvorgänge. Keine Automation laufend nachregeln lassen.
- Party und Urlaub: zuerst Niveau und Zeiten einstellen, danach einschalten. Uhrzeiten gehen nur in Viertelstunden.

## Zeitprogramme

Jedes Zeitprogramm hat ein Textfeld je Wochentag, zum Beispiel `00:00 Absenk, 05:30 Komfort, 23:00 Absenk`.

- Niveaus: Absenk, Normal und Komfort (Heizung), Absenk und Normal (Warmwasser), Aus und Ein (Zirkulation).
- Nur Viertelstunden, nach Uhrzeit geordnet, höchstens 15 Schaltpunkte. Fehlt 00:00, gilt dort das letzte Niveau des Tages.
- Mehrere Tage auf einmal: `Mo-Fr: 05:30 Komfort, 23:00 Absenk` in ein beliebiges Feld desselben Programms eingeben.
- Vor dem Schreiben wird das Programm frisch gelesen, danach werden die geänderten Werte zurückgelesen.

## Fehler

- **Fehlerliste:** Der Zustand ist der neueste Eintrag, das Attribut `fehler` enthält alle, beim Feuerungsautomaten samt Umgebungsdaten.
- **Fehlerstatistik:** Der Zustand ist die Summe, die Attribute zeigen, welcher Fehler wie oft aufgetreten ist.

## Wärmestatistik

Der Zustand ist die erzeugte Wärme von gestern, die Attribute `tage`, `monate` und `jahre` enthalten die Werte je Zeitraum. Die Heizung nennt kein Datum, es wird aus dem heutigen Tag berechnet. In der ersten Stunde nach Mitternacht kann es deshalb um einen Tag verschoben sein.

Zeitprogramme, Fehlerlisten und Statistiken werden stündlich gelesen, zum ersten Mal gleich nach dem Start. Bis dahin sind sie etwa ein bis drei Minuten nicht verfügbar.

## Tests

```
pip install pytest-homeassistant-custom-component
pytest
```

Die Tests simulieren eine Heizung. Unter Windows läuft das Testpaket von Home Assistant nicht ohne Anpassung, am einfachsten ist WSL.
