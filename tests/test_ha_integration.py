"""Pruebas dentro de Home Assistant real (flujo de configuracion, sensores, recarga)."""

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from unittest.mock import patch  # noqa: E402

from homeassistant import config_entries  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.felicity_ivgm8k.const import DOMAIN  # noqa: E402
from test_reader import FakeClient, base_mem, put  # noqa: E402


class HaFakeClient(FakeClient):
    connected = True

    async def connect(self):
        return True

    def close(self):
        pass


def _entry(**opts):
    return MockConfigEntry(
        domain=DOMAIN, unique_id="serial:/dev/ttyUSB0:1", title="IVGM8KLP2G1",
        data={"connection": "serial", "serial_port": "/dev/ttyUSB0", "baudrate": 9600, "slave": 1},
        options=opts)


async def _setup(hass: HomeAssistant, client, **opts):
    entry = _entry(**opts)
    entry.add_to_hass(hass)
    with patch("custom_components.felicity_ivgm8k.coordinator.make_client", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def _state(hass, entry, key):
    reg = er.async_get(hass)
    ent = reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")
    assert ent, f"entidad {key} no registrada"
    return hass.states.get(ent)


async def test_config_flow_serial_ok(hass: HomeAssistant):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert res["type"] is FlowResultType.MENU
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {"next_step_id": "serial"})
    assert res["type"] is FlowResultType.FORM and res["step_id"] == "serial"
    with patch("custom_components.felicity_ivgm8k.config_flow.make_client",
               return_value=HaFakeClient(base_mem())), \
         patch("custom_components.felicity_ivgm8k.coordinator.make_client",
               return_value=HaFakeClient(base_mem())):
        res = await hass.config_entries.flow.async_configure(
            res["flow_id"], {"serial_port": "/dev/ttyUSB0", "baudrate": 9600, "slave": 1})
        await hass.async_block_till_done()
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert res["data"]["connection"] == "serial" and res["data"]["slave"] == 1


async def test_config_flow_interval_is_selectable(hass: HomeAssistant):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {"next_step_id": "serial"})
    with patch("custom_components.felicity_ivgm8k.config_flow.make_client",
               return_value=HaFakeClient(base_mem(10))), \
         patch("custom_components.felicity_ivgm8k.async_setup_entry", return_value=True):
        res = await hass.config_entries.flow.async_configure(
            res["flow_id"], {"serial_port": "/dev/ttyUSB0", "baudrate": 9600, "slave": 1,
                             "scan_interval": 2})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert res["options"]["scan_interval"] == 2
    assert "scan_interval" not in res["data"]


async def test_options_interval_range_and_update(hass: HomeAssistant):
    client = HaFakeClient(base_mem(10))
    with patch("custom_components.felicity_ivgm8k.coordinator.make_client", return_value=client):
        entry = await _setup(hass, client)
        assert entry.runtime_data.update_interval.total_seconds() == 10
        res = await hass.config_entries.options.async_init(entry.entry_id)
        for bad in (0, 21):
            with pytest.raises(Exception):
                await hass.config_entries.options.async_configure(
                    res["flow_id"], {"scan_interval": bad, "power_scale": "auto"})
        await hass.config_entries.options.async_configure(
            res["flow_id"], {"scan_interval": 1, "power_scale": "auto"})
        await hass.async_block_till_done()
        assert entry.options["scan_interval"] == 1
        assert entry.runtime_data.update_interval.total_seconds() == 1


async def test_config_flow_cannot_connect(hass: HomeAssistant):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {"next_step_id": "serial"})
    with patch("custom_components.felicity_ivgm8k.config_flow.make_client",
               return_value=HaFakeClient(base_mem(), dead_link=True)):
        res = await hass.config_entries.flow.async_configure(
            res["flow_id"], {"serial_port": "/dev/ttyUSB0", "baudrate": 9600, "slave": 1})
    assert res["type"] is FlowResultType.FORM and res["errors"] == {"base": "cannot_connect"}


async def test_sensors_values_and_defaults(hass: HomeAssistant):
    mem = base_mem(10)
    put(mem, "grid_a_voltage", 2301)
    put(mem, "pv_total_gen_energy", 70000)
    entry = await _setup(hass, HaFakeClient(mem))
    assert _state(hass, entry, "pv1_voltage").state == "350.0"
    assert _state(hass, entry, "pv1_power").state == "1750"
    assert _state(hass, entry, "total_pv_power").state == "2350"
    assert _state(hass, entry, "total_pv_day_energy").state == "19.1"
    assert _state(hass, entry, "boost_temperature").state == "56"
    assert _state(hass, entry, "bat1_soc").state == "85.5"
    assert _state(hass, entry, "bat1_current").state == "-10.0"
    assert _state(hass, entry, "grid_a_voltage").state == "230.1"
    assert _state(hass, entry, "pv_total_gen_energy").state == "7000.0"
    assert _state(hass, entry, "power_scale").state == "10"
    # no esencial: registrada pero desactivada por defecto
    reg = er.async_get(hass)
    eid = reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_bms_total_soc")
    assert eid and reg.async_get(eid).disabled


async def test_power_unknown_until_scale_is_known(hass: HomeAssistant):
    mem = base_mem(1)
    for k in ("pv1_current", "pv2_current", "bat1_current"):
        put(mem, k, 0)                       # nadie puede votar
    entry = await _setup(hass, HaFakeClient(mem))
    assert _state(hass, entry, "pv1_power").state == "unknown"
    assert _state(hass, entry, "power_scale").state == "unknown"


async def test_manual_scale_option(hass: HomeAssistant):
    mem = base_mem(10)
    for k in ("pv1_current", "pv2_current", "bat1_current"):
        put(mem, k, 0)
    entry = await _setup(hass, HaFakeClient(mem), power_scale="10")
    assert _state(hass, entry, "pv1_power").state == "1750"


async def test_link_down_makes_entities_unavailable_and_recovers(hass: HomeAssistant):
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    from datetime import timedelta

    client = HaFakeClient(base_mem(10))
    entry = await _setup(hass, client)
    assert _state(hass, entry, "pv1_voltage").state == "350.0"
    client.dead_link = True
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=30))
    await hass.async_block_till_done()
    assert _state(hass, entry, "pv1_voltage").state == "unavailable"
    client.dead_link = False
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60))
    await hass.async_block_till_done()
    assert _state(hass, entry, "pv1_voltage").state == "350.0"


async def test_unload(hass: HomeAssistant):
    entry = await _setup(hass, HaFakeClient(base_mem(10)))
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.NOT_LOADED
