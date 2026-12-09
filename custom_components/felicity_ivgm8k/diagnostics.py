"""Diagnosticos: valores decodificados y estado de la escala (sin datos de red)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import IvgmConfigEntry
from .const import CONF_HOST, CONF_SERIAL_PORT


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: IvgmConfigEntry) -> dict[str, Any]:
    coord = entry.runtime_data
    data = {k: v for k, v in entry.data.items() if k not in (CONF_HOST, CONF_SERIAL_PORT)}
    return {
        "config": data,
        "options": dict(entry.options),
        "power_scale": coord.power_scale,
        "scale_votes": coord.reader.scale.votes,
        "failed_blocks_last_poll": coord.failed_blocks,
        "dead_registers": sorted(f"{a:#06x}" for a in coord.reader._dead),
        "values": coord.data,
    }
