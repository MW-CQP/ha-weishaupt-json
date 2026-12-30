"""Simulierte Heizung mit den Antworten einer echten WTC 15."""

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from custom_components.weishaupt_wtc import coordinator, geraet  # noqa: E402
import vdf_zu_json  # noqa: E402

MARKER = 0x31880000
WEEK = [[1, MARKER | 0x1000, MARKER | 0x314A, MARKER | 0x1564] + [0] * 12] * 7
# Echter Eintrag vom 10.12.2026, verglichen mit der Anzeige in WEM-Diag
ERROR = "0700 0002 1a0c 0a04 1505 0016".split()
ENVIRONMENT = ("000a 0000 0006 07d0 0006 0c80 01d6 01cc 019a 01a4 0226 01ef 201e 008e 8000 0000").split()


def _variable(var, ox, cadr, size, **extra) -> dict:
    return {"var": var, "index": ox + cadr, "sub": int(var[-2:], 16), "cadr": cadr,
            "type": "uint", "size": size} | extra


def _block(prefix, ox, cadr, subs, size) -> list[dict]:
    return [_variable(f"{prefix}{sub:02X}", ox, cadr, size) for sub in subs]


def _setting(name, ox, maximum) -> dict:
    return _variable(name, ox, 0x400, 1, min=0, max=maximum, group="PARAS2", setting=True)


def _heat(use, ox, sub, name) -> dict:
    return _variable(f"DEV_Stat_Hs_Qntyheat_{use}_{sub}", ox, 0, 4,
                     factor=0.01, unit="kWh", name=f"Energie WTC [ {name}]", group="READONLY1")


EXTRA = {
    428: [
        _heat("Hc", 0x253C, "1A", "Tag 1"), _heat("Hc", 0x253C, "1B", "Tag 2"),
        _heat("Dhw", 0x253D, "1A", "Tag 1"), _heat("Hc", 0x253C, "26", "Monat 1"),
        _heat("Hc", 0x253C, "32", "Jahr 1"),
        *_block("MOD_HC_RoomTimeProgramm_3_", 0x2551, 0x400, range(3, 115), 4),
        _setting("MOD_HC_party_endtime_02", 0x2588, 23),
        _setting("MOD_HC_party_endtime_03", 0x2588, 59),
        _setting("MOD_HC_party_temp_index_02", 0x2589, 3),
        _setting("MOD_HC_Vacation_Date_End_02", 0x2585, 99),
        _setting("MOD_HC_Vacation_Date_End_03", 0x2585, 12),
        _setting("MOD_HC_Vacation_Date_End_04", 0x2585, 31),
    ],
    334: [
        _variable("VPT2_Version_Number_02", 0x263A, 0x100, 2, name="Version VPT", factor=0.001),
        *_block("Elster_History_1a_", 0x29E0, 0x100, range(3, 99), 2),
        *_block("Elster_History_2a_", 0x29E1, 0x100, range(3, 243), 2),
        *_block("Elster_History_2b_", 0x29E2, 0x100, range(3, 19), 2),
        _variable("Statistic_Error_16", 0x2700, 0, 2, name="W22 Flammenausfall im Betrieb", group="STAT"),
        _variable("Statistic_Error_95", 0x2700, 0, 2, name="F21 Keine Flamme", group="STAT"),
        _variable("Statistic_Error_9C", 0x2700, 0, 2, name="F28 Fühler", group="STAT"),
    ],
}

TEXTS = {"txt_aussen": "Außentemperatur"}


class FakeHeating:
    """Beantwortet Anfragen wie das Systemgerät."""

    def __init__(self) -> None:
        # Adresse -> Rohwert. Modultabelle und Firmware stammen aus einem Mitschnitt.
        self.registers = {
            "01005f0300": "0a",
            "01005f0301": "0900000000000101",
            "01005f0302": "0a00000000500201",
            "01005f0303": "0100000001000301",
            "01005f0304": "0200010004000401",
            "01005f0305": "0300000005000501",
            "01005f0306": "0600000006000601",
            "01005f0307": "0500000007000701",
            "01005f0308": "0700000000000102",
            "01005f0309": "0901000001000202",
            "01005f030a": "0a01000006000302",
            "0200255602": "01",
            "0200255702": "00",
            "0200254b02": "0064",
            "0200253302": "02",
            "020025df01": "0058",
            "01002500" + "02": "01f4",
            "0100266f00": "00",
            "0300250e02": "00",
            "0300251002": "00",
            "0100263f00": "0000000a00000000",
            "0700253100": "00012803",
            "0700253600": "01ca",
            "0700254000": "03e8",
            "0901262002": "8000",
            "0901266302": "80",
            "0200258802": "16", "0200258803": "1e", "0200258902": "03",
            "0200258502": "0e", "0200258503": "01", "0200258504": "01",
            "0900253c1a": "00002554", "0900253c1b": "00002734", "0900253d1a": "000005d6",
            "0900253c26": "0004f874", "0900253c32": "001e234f",
            "0700101804": "075bcd15", "0901263a02": "03fc",
            "0700270016": "00d5", "0700270095": "000c", "070027009c": "0000",
        }
        values = [value for day in WEEK for value in day]
        self.registers |= {f"02002551{i:02x}": f"{v:08x}" for i, v in enumerate(values, 3)}
        self.registers |= {f"090129e0{i:02x}": "0000" for i in range(3, 99)}
        self.registers |= {f"090129e1{i:02x}": "0000" for i in range(3, 243)}
        self.registers |= {f"090129e2{i:02x}": "0000" for i in range(3, 19)}
        self.registers |= {f"090129e0{0x3F + i:02x}": v for i, v in enumerate(ERROR)}
        self.registers |= {f"090129e1{0xA3 + i:02x}": v for i, v in enumerate(ENVIRONMENT)}
        self.texts = {
            "0900100a00": "428.220.000",
            "0900100800": "Systemgeraet",
            "0700100a00": "04_AB_D",
            "0700100800": "WEM-FA-G",
            "0700100900": "01.10",
            "0700201100": "19/19",
            "0a01250000": "334EE",
        }
        self.writes = []
        self.requests = 0
        self.fail = None

    def answer(self, vg: str) -> str:
        address, size = vg[2:12].lower(), int(vg[12:16], 16)
        if vg[:2] == "11" and address in self.texts:
            return f"12{address}0014{self.texts[address]}"
        if address in self.registers and len(self.registers[address]) == 2 * size:
            if vg[:2] == "01":
                return f"02{address}{size:04x}{self.registers[address]}"
            if vg[:2] == "03":
                self.writes.append(vg)
                self.registers[address] = vg[16:]
                return f"04{vg[2:]}"
        return f"05{address}00020001"

    def handle(self, payload: dict) -> bytes:
        self.requests += 1
        frames = [v["VG"] for k, v in payload["CAPI"].items() if k != "NN"]
        assert len(frames) == payload["CAPI"]["NN"] <= 5
        capi = {"NN": len(frames)}
        capi |= {f"N{i:02d}": {"VG": self.answer(vg)} for i, vg in enumerate(frames, 1)}
        return json.dumps({"ID": payload["ID"], "SRC": "SYS", "CAPI": capi}).encode("latin-1")


class _Response:
    def __init__(self, status: int, body: bytes) -> None:
        self.status, self._body = status, body

    async def read(self) -> bytes:
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class FakeSession:
    """Ersetzt die aiohttp-Sitzung."""

    def __init__(self, heating: FakeHeating) -> None:
        self.heating = heating

    def post(self, url, *, json, **kwargs):
        assert url == "http://heizung/ajax/CanApiJson.json"
        if isinstance(self.heating.fail, int):
            return _Response(self.heating.fail, b"")
        if self.heating.fail:
            raise self.heating.fail
        return _Response(200, self.heating.handle(json))


@pytest.fixture
def heating() -> FakeHeating:
    return FakeHeating()


@pytest.fixture
def session(heating):
    return FakeSession(heating)


@pytest.fixture(autouse=True)
def _descriptions(tmp_path, monkeypatch):
    """Erzeugt die Beschreibungen aus den Testdateien und schaltet Wartezeiten ab."""
    for vdf in Path(__file__).parent.glob("*.VDF"):
        code, release = vdf_zu_json.identify(vdf)
        variables, _ = vdf_zu_json.convert(vdf, TEXTS)
        merged = vdf_zu_json.merge({release: variables + EXTRA[code]})
        (tmp_path / f"{code}.json").write_text(json.dumps(merged), encoding="utf-8")
    monkeypatch.setattr(geraet, "DIRECTORY", tmp_path)
    monkeypatch.setattr("custom_components.weishaupt_wtc.client.REQUEST_GAP", 0)
    monkeypatch.setattr("custom_components.weishaupt_wtc.text.READBACK_DELAY", 0)
    monkeypatch.setattr("custom_components.weishaupt_wtc.time.INPUT_SETTLE", 0)


@pytest.fixture
def selection(tmp_path, monkeypatch) -> dict:
    """Auswahl für die Tests: mitgelieferte Regeln, eigene Lese- und Schreibwerte."""
    data = json.loads(geraet.SELECTION_FILE.read_text(encoding="utf-8"))
    data["lesen"] = {"30": ["*_Temperature_*", "Hs_Operation*", "MOD_SM_Sol_*", "GDW*"], "300": ["[!ES]*"]}
    data["schreiben"]["Hs_Max_00"] = {}
    path = tmp_path / "auswahl.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(coordinator, "SELECTION_FILE", path)
    return data
