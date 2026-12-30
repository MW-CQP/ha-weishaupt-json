"""Weishaupt-WTC-Gasthermen über die lokale JSON-Schnittstelle."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import WeishauptAuthError, WeishauptClient, WeishauptError
from .coordinator import (
    HOUR,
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
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WeishauptConfigEntry) -> bool:
    """Integration entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
