#!/usr/bin/env python3
"""Wandelt WEM-Diag-Gerätedateien (VDF) in JSON-Gerätebeschreibungen um.

    python tools/vdf_zu_json.py           # Systemgerät 428 und Feuerungsautomat 334
    python tools/vdf_zu_json.py CODE ...  # nur diese Gerätecodes

Ergebnis: custom_components/weishaupt_wtc/geraete/<Code>.json mit allen Softwareständen.
Die Klartexte zu den txt_-Kürzeln kommen aus .vdf/texte.json.
"""

from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / ".vdf"
TARGET = ROOT / "custom_components" / "weishaupt_wtc" / "geraete"

# Datentyp -> (Bytes, mit Vorzeichen)
TYPES = {
    "UCHAR": (1, False), "UMASK": (1, False), "SCHAR": (1, True),
    "UINT": (2, False), "SINT": (2, True),
    "UINT32": (4, False), "SINT32": (4, True), "UINT64": (8, False),
}
# Zugangsdaten, Seriennummern, Netzwerkdaten und Update-Register nie abfragen.
BLOCKED = re.compile(
    r"Random_Code|Password|Logfile|Upd_|Bcc_|Bin_?File|Serial|Mac_Address|Nbns"
    r"|xmpp|http_Serv|Certificate",
    re.I,
)
SKIPPED_SECTIONS = re.compile(r"(_SLAVE|_C|_ITEMS)$|^(INFO|PVARS|EDITS|HIST.*|BCC)$")
SETTING_SECTIONS = re.compile(r"^(PARAMETER|PARAS\d|\w*PROG\d)$")
READ_ONLY_CAPTION = re.compile(r"Inbetriebnahme|Geräteinformation|Anzeige|Arbeitspunkte", re.I)
NO_UNIT = {"", "0/1", "0/1/2", "bit", "prio", "status", "pkt", "hs-pkt", "t", "tt", "m", "mm", "jj", "deb", "25,5s"}
UNITS = {"U/min": "rpm", "l/min": "L/min", "l/h": "L/h", "l": "L", "r%": "%", "Minuten": "min"}
# Feuerungsautomaten sind sicherheitsrelevant und werden nie beschrieben.
BURNER_CODES = {334, 335}


def number(text):
    value = float(int(text, 0)) if text.lower().startswith("0x") else float(text)
    return int(value) if value.is_integer() else value


def translate(expression, texts):
    text = re.sub(
        r"txt_\w+",
        lambda m: texts.get(m[0].lower(), m[0][4:]),
        expression.replace("&+", " "),
    )
    return re.sub(r"\s+", " ", text).strip(" *;+:")


def parse_sections(path):
    sections, current = {}, None
    for raw in path.read_bytes().decode("cp1252", errors="replace").splitlines():
        line = raw.strip()
        if match := re.fullmatch(r"\[(\w+)\]", line):
            current = sections.setdefault(match[1].upper(), [])
        elif current is not None and line and line[0] not in ";'":
            current.append(line)
    return sections


def parse_variable(line):
    """Zerlegt eine Zeile aus [PVARS]. None: Textfeld ohne Nutzen oder unvollständig."""
    # In zwei Dateien fehlt das Semikolon zwischen RELANF und CADR.
    fields = {
        k.upper(): v.strip()
        for k, v in re.findall(r"(\w+)\s*=\s*([^;=]*?)\s*(?=;|\s\w+\s*=|$)", line)
    }
    name, data_type = fields.get("B", ""), fields.get("DT", "").upper()
    if "CADR" not in fields or BLOCKED.search(name):
        return None
    index, sub = (int(part, 16) for part in fields["I"].split("."))
    result = {"var": name, "index": index, "sub": sub, "cadr": int(fields["CADR"], 16)}
    if data_type == "STR":
        return result | {"type": "str", "size": int(number(fields["G"]))}
    if data_type not in TYPES:
        return None
    size, signed = TYPES[data_type]
    if "RELANF" in fields:
        # Der Typ ist bei Teilfeldern teils falsch, der Name nicht.
        if match := re.search(r"_U(8|16)(_|$)", name):
            size, signed = int(match[1]) // 8, False
        result["pos"] = int(fields["RELANF"])
    result |= {"type": "int" if signed else "uint", "size": size}
    if "MASK" in fields:
        result["mask"] = int(fields["MASK"], 0)
    for key, field, default in (("factor", "G", 1), ("min", "MIN", None), ("max", "MAX", None)):
        if field in fields and (value := number(fields[field])) != default:
            result[key] = value
    return result


def identify(path):
    """(Gerätecode, Softwarestand). Der Dateiname ist immer richtig, [Info] nicht."""
    match = re.fullmatch(r"(?:WH(\d\d)|(\d{4})WH)(\d{3})", path.stem.upper())
    return int(match[3]), int(match[1] or match[2])


def convert(path, texts):
    code, _ = identify(path)
    sections = parse_sections(path)
    variables, skipped = {}, []
    for line in sections["PVARS"]:
        if variable := parse_variable(line):
            variables[variable["var"]] = variable
        else:
            skipped.append(line)

    # Ein Teilfeld steht in einem Block. Gelesen wird immer der ganze Block.
    blocks = {}
    for v in variables.values():
        if "pos" in v:
            key = (v["index"], v["sub"], v["cadr"])
            blocks[key] = max(blocks.get(key, 4), v["pos"] + v["size"])
    for v in variables.values():
        if "pos" in v:
            end = blocks[v["index"], v["sub"], v["cadr"]]
            v["block"] = 8 if end > 4 or v["index"] == 0x273F else 4

    headings = {}
    for section, lines in sections.items():
        if SKIPPED_SECTIONS.search(section):
            continue
        caption = translate(
            next((x[8:] for x in sections.get(f"{section}_C", []) if x.startswith("Caption=")), ""),
            texts,
        )
        writable = (
            code not in BURNER_CODES
            and SETTING_SECTIONS.match(section)
            and not READ_ONLY_CAPTION.search(caption)
        )
        section_access = next(
            (x[7:] for x in sections.get(f"{section}_C", []) if x.startswith("ACCESS=")), "0"
        )
        heading = ""
        for line in lines:
            item = re.match(r"\d+\s*=\s*([^;]*)(?:;\s*(\w*)\s*(?:;(.*))?)?$", line)
            if not item:
                continue
            label, name, extra = item[1], item[2], item[3] or ""
            if label.startswith("NO_ITEM"):
                heading = translate(label[8:], texts) or heading
                continue
            if name not in variables:
                continue
            v = variables[name]
            unit = ""
            # "[°C]" und "HK [°C]" sind Einheiten, "[ Tag 1]" und "[&+txt_TAG&+1]" nicht.
            if unit_match := re.search(r"\[\s*(?![TB]\d)([^\]\s&]{0,7})\s*\]", label):
                unit = unit_match[1]
                label = f"{label[:unit_match.start()]} {label[unit_match.end():]}"
            if "name" not in v:
                v["name"] = translate(label, texts) or name
                v["group"] = section
                headings[name] = heading
            if unit.lower() not in NO_UNIT:
                v.setdefault("unit", UNITS.get(unit, unit))
            values = {}
            for entry in extra.split(";"):
                if value := re.match(r"\s*(0x[0-9A-Fa-f]+|\d+)\s*:(.*)", entry):
                    values[str(int(value[1], 0))] = translate(value[2], texts).strip("- ")
            if "CBBX_ITEMS=FCODE_ITEMS" in extra:
                for entry in sections.get("FCODE_ITEMS", []):
                    if value := re.match(r"(\d+)\s*=\s*(.*)", entry):
                        values[value[1]] = translate(value[2], texts)
            if values:
                v.setdefault("values", values)
            access = re.search(r"ACCESS=(\d)", extra)
            # Ab Stufe 2 zeigt WEM-Diag den Wert vermutlich nur dem Kundendienst.
            if int(access[1] if access else section_access) >= 2:
                v["service"] = True
            elif writable:
                v["setting"] = True

    # Mehrdeutige Bezeichnungen bekommen die Überschrift ihres Blocks, notfalls den Variablennamen.
    shown = [v for v in variables.values() if "name" in v]
    count = Counter(v["name"] for v in shown)
    for v in shown:
        if count[v["name"]] > 1 and headings[v["var"]]:
            v["name"] = f"{headings[v['var']]}: {v['name']}"
    count = Counter(v["name"] for v in shown)
    for v in shown:
        if count[v["name"]] > 1:
            v["name"] = f"{v['name']} ({v['var']})"
    return list(variables.values()), skipped


def merge(by_release):
    """Fasst {Softwarestand: Variablen} zusammen. Gleiche Einträge stehen nur einmal da.

    "releases" nennt je Eintrag die Bereiche [von, bis] innerhalb der bekannten Stände.
    """
    releases = sorted(by_release)
    entries = defaultdict(set)
    for release in releases:
        for v in by_release[release]:
            entries[json.dumps(v, ensure_ascii=False)].add(release)
    variables = []
    for text, valid in entries.items():
        runs = [list(run) for inside, run in groupby(releases, valid.__contains__) if inside]
        variables.append(json.loads(text) | {"releases": [[run[0], run[-1]] for run in runs]})
    return {"releases": releases, "variables": variables}


def main(codes):
    texts = {
        k.lower(): v
        for k, v in json.loads((SOURCE / "texte.json").read_text(encoding="utf-8")).items()
    }
    TARGET.mkdir(parents=True, exist_ok=True)
    # Kurze Namen zuerst: Gibt es WH01335 und 0001WH335, gewinnt die neuere Schreibweise.
    paths = sorted(
        (p for p in SOURCE.iterdir() if p.suffix.upper() == ".VDF"),
        key=lambda p: (not p.stem.upper().startswith("WH"), p.name),
    )
    for code in codes:
        by_release = {}
        for path in paths:
            if identify(path)[0] == code:
                by_release[identify(path)[1]], skipped = convert(path, texts)
                print(f"{path.name}: {len(skipped)} Zeilen ausgelassen")
        if not by_release:
            sys.exit(f"Keine VDF-Dateien für Gerätecode {code}")
        merged = merge(by_release)
        rows = ",\n".join(
            json.dumps(v, ensure_ascii=False, separators=(",", ":")) for v in merged["variables"]
        )
        target = TARGET / f"{code}.json"
        target.write_text(
            f'{{"releases":{merged["releases"]},"variables":[\n{rows}\n]}}\n',
            encoding="utf-8", newline="\n",
        )
        print(f"{target.name}: {len(by_release)} Stände, {len(merged['variables'])} Einträge")


if __name__ == "__main__":
    main([int(code) for code in sys.argv[1:]] or [428, 334])
