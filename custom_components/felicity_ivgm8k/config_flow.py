"""Flujo de configuracion: serie (USB-RS485) o pasarela TCP."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode

from .const import (
    CONF_BAUDRATE,
    CONF_CONNECTION,
    CONF_HOST,
    CONF_POWER_SCALE,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_PORT,
    CONF_SLAVE,
    CONF_TCP_FRAMER,
    DEFAULT_BAUDRATE,
    DEFAULT_PORT,
    DEFAULT_POWER_SCALE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE,
    DOMAIN,
    MODEL,
)
from .reader import IvgmReader, ModbusReadError, ensure_connected, make_client
from .registers import REGISTERS

_LOGGER = logging.getLogger(__name__)

_PROBE_KEYS = {"pv1_voltage", "bat1_voltage", "grid_frequency"}
_PROBE = [r for r in REGISTERS if r["key"] in _PROBE_KEYS]

MIN_INTERVAL, MAX_INTERVAL = 1, 20


def _interval_selector() -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(
        min=MIN_INTERVAL, max=MAX_INTERVAL, step=1, unit_of_measurement="s",
        mode=NumberSelectorMode.SLIDER))


def _clamp(value: Any) -> int:
    try:
        return max(MIN_INTERVAL, min(MAX_INTERVAL, int(float(value))))
    except (TypeError, ValueError):
        return DEFAULT_SCAN_INTERVAL


STEP_SERIAL = vol.Schema({
    vol.Required(CONF_SERIAL_PORT, default="/dev/ttyUSB0"): str,
    vol.Required(CONF_BAUDRATE, default=DEFAULT_BAUDRATE): vol.In([2400, 4800, 9600, 19200, 38400]),
    vol.Required(CONF_SLAVE, default=DEFAULT_SLAVE): vol.All(int, vol.Range(min=1, max=247)),
    vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): _interval_selector(),
})
STEP_TCP = vol.Schema({
    vol.Required(CONF_HOST): str,
    vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(int, vol.Range(min=1, max=65535)),
    vol.Required(CONF_TCP_FRAMER, default="rtu"): vol.In(["rtu", "socket"]),
    vol.Required(CONF_SLAVE, default=DEFAULT_SLAVE): vol.All(int, vol.Range(min=1, max=247)),
    vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): _interval_selector(),
})


async def _probe(data: dict[str, Any]) -> str | None:
    """Intenta leer unos registros.  Devuelve None si va bien o un codigo de error."""
    client = make_client(data)
    try:
        await ensure_connected(client)
        await IvgmReader(client, data[CONF_SLAVE], registers=_PROBE).poll()
    except ModbusReadError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Error inesperado al probar la conexion")
        return "unknown"
    finally:
        client.close()
    return None


class IvgmConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["serial", "tcp"])

    async def async_step_serial(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            interval = _clamp(user_input.pop(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
            data = {CONF_CONNECTION: "serial", **user_input}
            await self.async_set_unique_id(f"serial:{data[CONF_SERIAL_PORT]}:{data[CONF_SLAVE]}")
            self._abort_if_unique_id_configured()
            if (err := await _probe(data)) is None:
                return self.async_create_entry(title=f"{MODEL} ({data[CONF_SERIAL_PORT]})", data=data,
                                              options={CONF_SCAN_INTERVAL: interval})
            errors["base"] = err
        return self.async_show_form(step_id="serial", data_schema=self.add_suggested_values_to_schema(
            STEP_SERIAL, user_input), errors=errors)

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            interval = _clamp(user_input.pop(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
            data = {CONF_CONNECTION: "tcp", **user_input}
            await self.async_set_unique_id(
                f"tcp:{data[CONF_HOST]}:{data[CONF_PORT]}:{data[CONF_SLAVE]}")
            self._abort_if_unique_id_configured()
            if (err := await _probe(data)) is None:
                return self.async_create_entry(title=f"{MODEL} ({data[CONF_HOST]})", data=data,
                                              options={CONF_SCAN_INTERVAL: interval})
            errors["base"] = err
        return self.async_show_form(step_id="tcp", data_schema=self.add_suggested_values_to_schema(
            STEP_TCP, user_input), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return IvgmOptionsFlow()


class IvgmOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL] = _clamp(user_input[CONF_SCAN_INTERVAL])
            return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL,
                         default=_clamp(opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))):
                _interval_selector(),
            vol.Required(CONF_POWER_SCALE, default=opts.get(CONF_POWER_SCALE, DEFAULT_POWER_SCALE)):
                vol.In(["auto", "1", "10"]),
        })
        return self.async_show_form(step_id="init", data_schema=schema)
