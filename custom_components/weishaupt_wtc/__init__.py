"""Weishaupt-WTC-Gasthermen über die lokale JSON-Schnittstelle."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .client import WeishauptAuthError, WeishauptClient, WeishauptError
from .const import DOMAIN
from .coordinator import (
    HOUR,
    PlantDevice,
    WeishauptConfigEntry,
    WeishauptCoordinator,
    async_read_plant,
    hourly_points,
    load_selection,
    select_points,
)
from .entity import device_info

PLATFORMS = [
    Platform.DATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.TEXT,
    Platform.TIME,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PANEL_URL = f"/{DOMAIN}/heizung.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Datei des Dashboards bereitstellen."""
    path = Path(__file__).with_name("frontend") / "heizung.js"
    await hass.http.async_register_static_paths([StaticPathConfig(PANEL_URL, str(path), False)])
    return True


def _panel_path(entry: WeishauptConfigEntry) -> str:
    return f"weishaupt-{entry.entry_id.lower()}"


def _id_data(device: PlantDevice) -> dict[str, str | int | float | None]:
    """ID-Daten eines Geräts für das Dashboard, Bezeichnungen wie in WEM-Diag."""
    bus = device.bus
    return {
        "Gerätetyp": bus.name or f"Busgerät {bus.number}",
        "Fertigungsdatum": bus.date,
        "Softwareversion": bus.firmware,
        "Hardwareversion": bus.hardware,
        "Seriennummer": str(bus.serial or ""),
        "Version VPT": next(
            (v for name, v in device.options.items() if name.startswith("Version VPT")), None
        ),
    }


async def async_setup_entry(hass: HomeAssistant, entry: WeishauptConfigEntry) -> bool:
    """Anlage bei jedem Start neu einlesen, damit Firmware-Updates auffallen."""
    client = WeishauptClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        selection = await hass.async_add_executor_job(load_selection)
        plant = await async_read_plant(client, hass, selection)
        points = select_points(plant, selection)
    except WeishauptAuthError as err:
        raise ConfigEntryError(str(err)) from err
    except WeishauptError as err:
        raise ConfigEntryNotReady(str(err)) from err
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        raise ConfigEntryError(f"auswahl.json ist fehlerhaft: {err!r}") from err

    for seconds, chosen in points.items():
        coordinator = WeishauptCoordinator(hass, entry, client, seconds, chosen)
        await coordinator.async_config_entry_first_refresh()
        plant.coordinators.append(coordinator)

    plant.hourly = WeishauptCoordinator(hass, entry, client, HOUR, hourly_points(plant))

    # Auch Geräte ohne Beschreibung sollen sichtbar sein.
    registry = dr.async_get(hass)
    for device in plant.devices:
        registry.async_get_or_create(config_entry_id=entry.entry_id, **device_info(entry, device))

    entry.runtime_data = plant
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Das dauert über eine Minute und soll den Start nicht aufhalten.
    entry.async_create_background_task(hass, plant.hourly.async_refresh(), "Stundenwerte lesen")
    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass,
        _panel_path(entry),
        "weishaupt-panel",
        sidebar_title="Heizung",
        sidebar_icon="mdi:radiator",
        # Die Version sorgt dafür, dass der Browser nach einem Update neu lädt.
        module_url=f"{PANEL_URL}?v={version}",
        config={"entry_id": entry.entry_id, "devices": [_id_data(d) for d in plant.devices]},
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WeishauptConfigEntry) -> bool:
    """Integration entladen."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        frontend.async_remove_panel(hass, _panel_path(entry))
    return unloaded
