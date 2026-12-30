"""Die Integration in Home Assistant mit simulierter Heizung."""

from unittest.mock import Mock

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.weishaupt_wtc.const import DOMAIN
from custom_components.weishaupt_wtc.diagnostics import async_get_config_entry_diagnostics
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er

DATA = {"host": "heizung", "username": "admin", "password": "geheim"}


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations, session, selection, monkeypatch):
    for module in ("custom_components.weishaupt_wtc", "custom_components.weishaupt_wtc.config_flow"):
        monkeypatch.setattr(f"{module}.async_get_clientsession", lambda hass: session)


@pytest.fixture
async def entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity_id(hass, name):
    return next(
        e.entity_id for e in er.async_get(hass).entities.values()
        if e.unique_id.endswith(f"_{name.lower()}")
    )


async def test_setup(hass, entry):
    assert entry.state is ConfigEntryState.LOADED
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert {(d.name, d.sw_version) for d in devices} == {
        ("Systemgeraet", "428.220.000"), ("WEM-FA-G", "04_AB_D"),
    }
    state = hass.states.get(entity_id(hass, "MOD_HC_Temperature_Array_01"))
    assert (state.state, state.attributes["unit_of_measurement"]) == ("8.8", "°C")
    assert hass.states.get(entity_id(hass, "Hs_Operation_Mode_Status_00_b1")).state == "Ein"
    registry = er.async_get(hass)
    # Nicht angeschlossener Fühler: deaktiviert. Nicht verbaute Ausstattung: keine Entität.
    assert registry.async_get(entity_id(hass, "Return_Temperature_02")).disabled
    assert not any("sol_buf" in e.unique_id or "circ_pump_02" in e.unique_id
                   for e in registry.entities.values())
    # Der Feuerungsautomat wird trotz Auswahl nicht beschreibbar.
    assert entity_id(hass, "Hs_Max_00").startswith("sensor.")


async def test_write(hass, entry, heating):
    slope = entity_id(hass, "MOD_HC_heat_slope_02")
    mode = entity_id(hass, "MOD_HC_Prog_Switch_User_02")
    assert hass.states.get(slope).state == "10.0"
    for value in (10.0, 10.5):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": slope, "value": value}, blocking=True
        )
    await hass.services.async_call(
        "select", "select_option", {"entity_id": mode, "option": "Standby"}, blocking=True
    )
    assert heating.writes == ["030200254b0200020069", "0302002533020001" + "01"]
    assert hass.states.get(slope).state == "10.5"
    assert hass.states.get(mode).state == "Standby"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": slope, "value": 50}, blocking=True
        )
    heating.fail = 500
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": slope, "value": 11}, blocking=True
        )
    assert hass.states.get(slope).state == "10.5"


async def test_unknown_firmware(hass, heating):
    heating.texts["0900100a00"] = "428.999.000"
    entry = MockConfigEntry(domain=DOMAIN, data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 2


async def test_offline_and_unload(hass, entry, heating):
    assert await hass.config_entries.async_unload(entry.entry_id)
    heating.fail = TimeoutError()
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_diagnostics(hass, entry):
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert "geheim" not in str(result)
    system = result["geraete"][0]
    assert system["optionen"]["Solar"] == "Nein"
    catalog = {v["variable"]: v for v in system["katalog"]}
    assert catalog["MOD_HC_heat_slope_02"]["wert"] == 10.0
    assert catalog["MOD_HC_heat_slope_02"]["vermutlich_schreibbar"]


async def test_config_flow(hass, heating):
    async def start(source="user", **context):
        return await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": source, **context}
        )

    heating.fail = 401
    flow = await start()
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert result["errors"] == {"base": "invalid_auth"}
    heating.fail = aiohttp.ClientConnectorDNSError(Mock(), OSError("Name unbekannt"))
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert result["errors"] == {"base": "unknown_host"}
    heating.fail = None
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    flow = await start()
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert result["reason"] == "already_configured"

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await start("reconfigure", entry_id=entry.entry_id)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], DATA | {"password": "neu"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["password"] == "neu"
    await hass.async_block_till_done()


async def _set(hass, domain, service, name, **data):
    entity = {"entity_id": entity_id(hass, name)}
    await hass.services.async_call(domain, service, entity | data, blocking=True)
    return hass.states.get(entity["entity_id"]).state


async def test_party_and_vacation(hass, entry, heating):
    assert hass.states.get(entity_id(hass, "MOD_HC_party_endtime_02")).state == "22:30:00"
    assert await _set(hass, "time", "set_value", "MOD_HC_party_endtime_02", time="23:30") == "23:30:00"
    # Die Minute stimmt schon und wird nicht geschrieben.
    assert heating.writes == ["030200258802000117"]
    with pytest.raises(HomeAssistantError):
        await _set(hass, "time", "set_value", "MOD_HC_party_endtime_02", time="23:20")
    heating.writes.clear()
    assert await _set(
        hass, "select", "select_option", "MOD_HC_party_temp_index_02", option="Normal"
    ) == "Normal"
    assert await _set(
        hass, "date", "set_value", "MOD_HC_Vacation_Date_End_02", date="2027-02-08"
    ) == "2027-02-08"
    assert heating.writes == [
        "030200258902000102", "03020025850200011b", "030200258503000102", "030200258504000108",
    ]


async def test_time_program(hass, entry, heating):
    await hass.async_block_till_done(wait_background_tasks=True)
    old = "00:00 Absenk, 05:30 Komfort, 23:00 Absenk"
    monday, sunday = (f"MOD_HC_RoomTimeProgramm_3_03_{day}" for day in (0, 6))
    assert hass.states.get(entity_id(hass, sunday)).state == old
    assert await _set(hass, "text", "set_value", sunday, value=old) == old
    assert heating.writes == []
    new = "00:00 Absenk, 06:15 Komfort, 23:00 Absenk"
    assert await _set(hass, "text", "set_value", sunday, value="06:15 Komfort, 23:00 Absenk") == new
    # Nur die Tagesgruppe und der geänderte Schaltpunkt
    assert heating.writes == ["03020025516300040000" + "0002", "0302002551650004" + "31883177"]
    assert hass.states.get(entity_id(hass, monday)).state == old
    with pytest.raises(HomeAssistantError):
        await _set(hass, "text", "set_value", sunday, value="06:20 Komfort")
    # Mehrere Tage auf einmal, wie aus dem Dashboard
    heating.writes.clear()
    days = {"Montag": "06:00 Normal", "Sonntag": old}
    await hass.services.async_call(
        DOMAIN, "set_time_program",
        {"entity_id": entity_id(hass, monday), "days": days}, blocking=True,
    )
    assert hass.states.get(entity_id(hass, monday)).state == "00:00 Normal, 06:00 Normal"
    assert hass.states.get(entity_id(hass, sunday)).state == old
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "set_time_program",
            {"entity_id": entity_id(hass, monday), "days": {"Montag": "25:00 Normal"}}, blocking=True,
        )
    del heating.registers["0200255110"]
    heating.writes.clear()
    with pytest.raises(HomeAssistantError):
        await _set(hass, "text", "set_value", sunday, value=old)
    assert heating.writes == []


async def test_errors(hass, entry):
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(entity_id(hass, "Elster_History_1a_03"))
    assert state.state == "2026-12-10 21:05 W22 Flammenausfall im Betrieb"
    (error,) = state.attributes["fehler"]
    assert (error["art"], error["modul"]) == ("Warnung", "07/00")
    assert list(error["umgebung"].values()) == [
        10, 0, 6, 20.0, 6, 32.0, 47.0, 46.0, 41.0, 42.0, 55.0, 495, 8222, 142, None, 0.0,
    ]
    state = hass.states.get(entity_id(hass, "Statistic_Error_16"))
    assert state.state == "225"
    counts = {k: v for k, v in state.attributes.items() if k[0] in "WF"}
    assert counts == {"W22 Flammenausfall im Betrieb": 213, "F21 Keine Flamme": 12}


async def test_heat_statistic(hass, entry):
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(entity_id(hass, "waermestatistik"))
    assert state.state == "110.5"
    # Das Datum hängt vom heutigen Tag ab, siehe test_period.
    assert [list(state.attributes[kind].values()) for kind in ("tage", "monate", "jahre")] == [
        [{"heizung": 95.56, "warmwasser": 14.94}, {"heizung": 100.36}],
        [{"heizung": 3257.48}],
        [{"heizung": 19751.19}],
    ]


async def test_panel(hass, entry, hass_client):
    path = f"weishaupt-{entry.entry_id.lower()}"
    panel = hass.data["frontend_panels"][path].to_response()
    assert panel["config"]["entry_id"] == entry.entry_id
    system, burner = panel["config"]["devices"]
    assert burner == {
        "Gerätetyp": "WEM-FA-G", "Fertigungsdatum": "19/19", "Softwareversion": "04_AB_D",
        "Hardwareversion": "01.10", "Seriennummer": "123456789", "Version VPT": 1.02,
    }
    # Das Systemgerät antwortet hier nur auf Name und Software.
    assert [k for k, v in system.items() if v] == ["Gerätetyp", "Softwareversion"]
    client = await hass_client()
    response = await client.get(panel["config"]["_panel_custom"]["module_url"])
    assert response.status == 200
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert path not in hass.data["frontend_panels"]
