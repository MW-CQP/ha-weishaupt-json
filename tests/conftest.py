"""Simulierte Heizung mit den Antworten einer echten WTC 15."""

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from custom_components.weishaupt_wtc import coordinator, geraet  # noqa: E402
import vdf_zu_json  # noqa: E402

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
        }
        self.texts = {
            "0900100a00": "428.220.000",
            "0900100800": "Systemgeraet",
            "0700100a00": "04_AB_D",
            "0700100800": "WEM-FA-G",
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
        merged = vdf_zu_json.merge({release: variables})
        (tmp_path / f"{code}.json").write_text(json.dumps(merged), encoding="utf-8")
    monkeypatch.setattr(geraet, "DIRECTORY", tmp_path)
    monkeypatch.setattr("custom_components.weishaupt_wtc.client.REQUEST_GAP", 0)


@pytest.fixture
def selection(tmp_path, monkeypatch) -> dict:
    """Auswahl für die Tests: mitgelieferte Regeln, eigene Lese- und Schreibwerte."""
    data = json.loads(geraet.SELECTION_FILE.read_text(encoding="utf-8"))
    data["lesen"] = {"30": ["*_Temperature_*", "Hs_Operation*", "MOD_SM_Sol_*", "GDW*"], "300": ["*"]}
    data["schreiben"] = ["MOD_HC_heat_slope_02", "MOD_HC_Prog_Switch_User_02", "Hs_Max_00"]
    path = tmp_path / "auswahl.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(coordinator, "SELECTION_FILE", path)
    return data
