"""Umwandlung, Telegramme, Busscan und Umrechnung ohne Home Assistant."""

from datetime import date
import json
from pathlib import Path

import pytest

from custom_components.weishaupt_wtc import fehler, geraet, waerme, zeitprogramm
from custom_components.weishaupt_wtc.bus import BusDevice, async_scan
from custom_components.weishaupt_wtc.client import (
    Address,
    WeishauptAuthError,
    WeishauptClient,
    WeishauptError,
)
from conftest import EXTRA, MARKER, WEEK
import vdf_zu_json

ROOT = Path(__file__).resolve().parent.parent
SG = BusDevice(1, {0: (9, 0), 0x50: (10, 0), 0x100: (1, 0), 0x400: (2, 0), 0x500: (3, 0),
                   0x600: (6, 0), 0x700: (5, 0)}, "Systemgeraet", "428.220.000")
FA = BusDevice(2, {0: (7, 0), 0x100: (9, 1), 0x600: (10, 1)}, "WEM-FA-G", "04_AB_D", "334EE",
               "01.10", "19/19", 123456789)


def variables(device):
    return {v.var: v for v in geraet.load_description(device)}


@pytest.fixture
def client(session):
    return WeishauptClient(session, "heizung", "admin", "geheim")


async def test_scan(client):
    system, burner = await async_scan(client)
    assert (system, burner) == (SG, FA)
    assert system.description_id == (428, 220)
    assert burner.description_id == (334, 4)


@pytest.mark.parametrize("firmware, bundle, expected", [
    ("451.200.003", "", (451, 200)), ("04_AB_D", "", None), ("0.0.103", "431", None), ("", "", None),
])
def test_description_id(firmware, bundle, expected):
    assert BusDevice(1, {}, "", firmware, bundle).description_id == expected


async def test_incomplete_scan(client, heating):
    del heating.registers["01005f0305"]
    with pytest.raises(WeishauptError):
        await async_scan(client)


async def test_errors(client, heating):
    heating.fail = 401
    with pytest.raises(WeishauptAuthError):
        await async_scan(client)
    heating.fail = TimeoutError()
    with pytest.raises(WeishauptError):
        await async_scan(client)


async def test_read_skips_rejected_and_batches(client, heating):
    good = Address(2, 0, 0x254B, 2, 2)
    wanted = [good] + [Address(2, 0, 0x3000 + i, 2, 1) for i in range(6)]
    assert await client.read(wanted) == {good: b"\x00\x64"}
    assert heating.requests == 2


async def test_write(client, heating):
    address = Address(2, 0, 0x254B, 2, 2)
    await client.write(address, b"\x00\x69")
    assert heating.writes == ["030200254b0200020069"]
    with pytest.raises(WeishauptError):
        await client.write(Address(2, 0, 0x3000, 2, 1), b"\x01")


def test_convert():
    system, burner = variables(SG), variables(FA)
    outside = system["MOD_HC_Temperature_Array_01"]
    assert outside.address == Address(2, 0, 0x25DF, 1, 2)
    assert (outside.name, outside.unit) == ("HK Außentemperatur", "°C")
    assert system["MOD_SM_Systemerror_U16_03"].address.size == 8
    assert "MOD_GW_XMPP_Random_Code_00" not in system
    extra = {v["var"] for v in EXTRA[428]}
    assert [v.var for v in system.values() if v.writable and v.var not in extra] == [
        "MOD_HC_heat_slope_02", "MOD_HC_Prog_Switch_User_02", "MOD_HC_Heatcircuit_variant_02",
    ]
    assert not any(v.writable for v in burner.values())
    assert geraet.load_description(BusDevice(1, {}, "", "428.219.000")) is None


def test_merge(tmp_path):
    def entry(name, text):
        return {"var": name, "index": 1, "sub": 0, "cadr": 0, "type": "uint", "size": 1,
                "values": {"5": text}}

    merged = vdf_zu_json.merge({
        245: [entry("A", "H5")], 210: [entry("A", "W1"), entry("B", "x")],
        220: [entry("A", "W1")], 250: [entry("A", "H5"), entry("B", "x")],
    })
    assert merged["releases"] == [210, 220, 245, 250]
    assert [v["releases"] for v in merged["variables"]] == [
        [[210, 220]], [[210, 210], [250, 250]], [[245, 250]],
    ]
    (tmp_path / "428.json").write_text(json.dumps(merged), encoding="utf-8")

    def load(release):
        device = BusDevice(1, {0: (9, 0)}, "", f"428.{release}.000")
        found = geraet.load_description(device)
        return found and {v.var: v.values[5] for v in found}

    assert load(220) == {"A": "W1"}
    assert load(250) == {"A": "H5", "B": "x"}
    # Zwischen zwei bekannten Ständen gibt es trotzdem keine Beschreibung.
    assert load(230) is None


def test_duplicate_texts(tmp_path):
    entry = {"var": "A", "index": 1, "sub": 0, "cadr": 0, "type": "uint", "size": 1,
             "values": {"2": "Tage", "3": "Tage", "4": "nie", "5": "", "6": ""}, "setting": True}
    (tmp_path / "428.json").write_text(json.dumps(vdf_zu_json.merge({220: [entry]})), encoding="utf-8")
    variable = variables(SG)["A"]
    assert list(variable.values.values()) == ["Tage (2)", "Tage (3)", "nie", "", ""]
    assert variable.encode("Tage (3)") == b"\x03"


LEVELS = {"Absenk": 1, "Normal": 2, "Komfort": 3}


def test_time_program():
    week = [value for day in WEEK for value in day]
    text = "00:00 Absenk, 05:30 Komfort, 23:00 Absenk"
    assert zeitprogramm.format_day(week, 6, LEVELS) == text
    assert zeitprogramm.change(week, {6: zeitprogramm.parse(text, 6, LEVELS)[1]}) == week
    days, points = zeitprogramm.parse("sa-So: 7:15 komfort, 22:00 Normal", 0, LEVELS)
    assert (list(days), points) == ([5, 6], [(0, 2), (435, 3), (1320, 2)])
    new = zeitprogramm.change(week, dict.fromkeys(days, points))
    assert new[::16] == [1, 1, 1, 1, 1, 2, 2]
    assert new[:80] == week[:80]
    assert new[80:85] == [2, MARKER | 0x2000, MARKER | 0x31B3, MARKER | 0x2528, 0]
    with pytest.raises(ValueError):
        zeitprogramm.change([9, *week[1:]], dict.fromkeys(days, points))


@pytest.mark.parametrize("text", [
    "", "05:30", "05:30 Frost", "05:20 Komfort", "24:00 Komfort", "23:00 Absenk, 05:30 Komfort",
    "So-Mo: 05:30 Komfort", ", ".join(f"{h:02d}:15 Normal" for h in range(15)),
])
def test_time_program_rejects(text):
    with pytest.raises(ValueError):
        zeitprogramm.parse(text, 0, LEVELS)


def test_error_name():
    names = {0x16: "W22", 0x95: "F21"}
    assert fehler.error_name(7, 2, 22, names) == "W22"
    assert fehler.error_name(7, 1, 21, names) == "F21"
    assert fehler.error_name(3, 2, 22, names) == "Code 22"


def test_decode():
    system, burner = variables(SG), variables(FA)

    def value(source, name, data):
        return source[name].decode(bytes.fromhex(data))

    assert value(system, "MOD_HC_Temperature_Array_01", "ffce") == -5.0
    assert value(system, "MOD_HC_Temperature_Array_01", "8000") is None
    assert value(system, "MOD_SM_Systemerror_U16_03", "0000000a00000000") == "Busfehler"
    assert value(system, "MOD_HC_Prog_Switch_User_02", "02") == "Automatik"
    assert value(system, "MOD_HC_Prog_Switch_User_02", "07") == "7"
    assert value(burner, "Hs_Operation_Mode_Status_00_b1", "00012803") == "Ein"
    assert value(burner, "GDW_Status_02", "80") is None
    assert system["MOD_HC_heat_slope_02"].encode(10.5) == b"\x00\x69"
    assert system["MOD_HC_Prog_Switch_User_02"].encode("Standby") == b"\x01"
    with pytest.raises(ValueError):
        system["MOD_HC_heat_slope_02"].encode(41)


def test_installed():
    selection = json.loads(geraet.SELECTION_FILE.read_text(encoding="utf-8"))
    everything = list(variables(SG).values())
    names = {
        v.var for v in geraet.installed(
            everything,
            {"MOD_SM_Hyd_Crit_Sol_00": b"\0", "MOD_DHW_Circ_Pump_Run_Variant_02": b"\0"},
            selection,
        )
    }
    assert {v.var for v in everything} - names == {
        "MOD_SM_Sol_Buf_1_Temp_3_02", "MOD_DHW_Status_of_Circ_pump_02",
    }
    assert geraet.installed(everything, {}, selection) == everything


REAL = ROOT / "custom_components" / "weishaupt_wtc" / "geraete"


@pytest.mark.skipif(not (REAL / "428.json").exists(), reason="Beschreibungen nur lokal")
def test_real_descriptions(monkeypatch):
    """Echte Antworten einer WTC 15 gegen die umgewandelten Original-VDFs."""
    monkeypatch.setattr(geraet, "DIRECTORY", REAL)
    known = variables(SG) | variables(FA)
    for vg, name, expected in (
        ("020200254b0200020064", "MOD_HC_heat_slope_02", 10.0),
        ("02020025df0100020058", "MOD_HC_Temperature_Array_01", 8.8),
        ("020900253c1a000400002317", "DEV_Stat_Hs_Qntyheat_Hc_1A", 89.83),
        ("020700253600000201ca", "Flow_Temperature_00", 45.8),
        ("02090126140200020098", "Vpt2_Pressure_02", 1.52),
        ("0209012631020002022b", "Vpt2_Actual_Power_02", 5.55),
        ("02070025340000020ea7", "Hs_Capacity_Rel_00", 37.51),
        ("020700253100000400012803", "Hs_Operation_Mode_Status_00_b1", "Ein"),
        ("020700257700000103", "Vpa_Output_00_b2", "Aus"),
        ("020901266302000180", "GDW_Status_02", None),
        ("020901265402000180", "Dhw_Combi_Status_02", "inaktiv"),
    ):
        variable = known[name]
        assert vg[2:16] == f"{variable.address.hex}{variable.address.size:04x}", name
        assert variable.decode(bytes.fromhex(vg[16:])) == expected, name


@pytest.mark.parametrize(("name", "today", "expected"), [
    ("Energie WTC Heizung [ Tag 1]", date(2027, 1, 1), ("tage", "2026-12-31")),
    ("Wärmemenge HZ [Monat 1]", date(2026, 12, 30), ("monate", "2026-12")),
    ("Energie WTC Heizung [ Monat 12]", date(2026, 12, 30), ("monate", "2026-01")),
    ("Energie WTC Heizung [ Monat 2]", date(2027, 1, 1), ("monate", "2026-12")),
    ("Energie: Monat Vorjahr 1 (DEV_1)", date(2026, 12, 30), ("monate", "2025-12")),
    ("Energie WTC Heizung [ Jahr 5]", date(2026, 12, 30), ("jahre", "2022")),
])
def test_period(name, today, expected):
    assert waerme.period(name, today) == expected
