"""Weishaupt-WTC-Gasthermen über die lokale JSON-Schnittstelle."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import WeishauptAuthError, WeishauptClient, WeishauptError
from .coordinator import (
    WeishauptConfigEntry,
    WeishauptCoordinator,
    async_read_plant,
    load_selection,
    select_points,
)
from .entity import device_info

PLATFORMS = [Platform.NUMBER, Platform.SELECT, Platform.SENSOR]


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
    except (ValueError, KeyError) as err:
        raise ConfigEntryError(f"auswahl.json ist fehlerhaft: {err!r}") from err

    for seconds, chosen in points.items():
        coordinator = WeishauptCoordinator(hass, entry, client, seconds, chosen)
        await coordinator.async_config_entry_first_refresh()
        plant.coordinators.append(coordinator)

    # Auch Geräte ohne Beschreibung sollen sichtbar sein.
    registry = dr.async_get(hass)
    for device in plant.devices:
        registry.async_get_or_create(config_entry_id=entry.entry_id, **device_info(entry, device))

    entry.runtime_data = plant
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WeishauptConfigEntry) -> bool:
    """Integration entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
