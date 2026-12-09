"""Felicity IVGM 8K por Modbus RTU (RS485), solo lectura."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import IvgmCoordinator

PLATFORMS = [Platform.SENSOR]

type IvgmConfigEntry = ConfigEntry[IvgmCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: IvgmConfigEntry) -> bool:
    coordinator = IvgmCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IvgmConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _reload_on_options(hass: HomeAssistant, entry: IvgmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
