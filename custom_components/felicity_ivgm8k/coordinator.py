"""Coordinador de sondeo Modbus (solo lectura)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_POWER_SCALE,
    CONF_SCAN_INTERVAL,
    CONF_SLAVE,
    DEFAULT_POWER_SCALE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .reader import IvgmReader, ModbusReadError, ensure_connected, make_client

_LOGGER = logging.getLogger(__name__)


class IvgmCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Lee todo el mapa del inversor en cada ciclo."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        interval = max(1, min(20, int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))))
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=interval))
        conf = dict(entry.data)
        self.client = make_client(conf)
        self.reader = IvgmReader(
            self.client, conf[CONF_SLAVE],
            power_mode=entry.options.get(CONF_POWER_SCALE, DEFAULT_POWER_SCALE))
        self.failed_blocks = 0

    @property
    def power_scale(self) -> int | None:
        return self.reader.scale.value

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            await ensure_connected(self.client)
            result = await self.reader.poll()
        except ModbusReadError as err:
            self.client.close()          # fuerza una reconexion limpia en el siguiente ciclo
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # pymodbus puede lanzar otras excepciones de E/S
            self.client.close()
            raise UpdateFailed(f"Error leyendo el inversor: {err}") from err
        self.failed_blocks = result.failed_blocks
        if result.failed_blocks:
            _LOGGER.debug("%d registros sin respuesta en este ciclo", result.failed_blocks)
        return result.values

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        self.client.close()
