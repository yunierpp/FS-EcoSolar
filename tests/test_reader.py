"""Pruebas del lector Modbus (sin Home Assistant).  Ejecutar: python -m pytest tests -q"""

import asyncio
import importlib
import sys
import types
from pathlib import Path

import pytest

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "felicity_ivgm8k"


def _load():
    """Carga reader/registers como paquete sin ejecutar __init__.py (que importa HA)."""
    if "fiv" not in sys.modules:
        pkg = types.ModuleType("fiv")
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules["fiv"] = pkg
    return importlib.import_module("fiv.reader"), importlib.import_module("fiv.registers")


reader, registers = _load()
BY_KEY = {r["key"]: r for r in registers.REGISTERS}


class Resp:
    def __init__(self, regs=None, error=False):
        self.registers = regs or []
        self._error = error
        self.exception_code = 2 if error else 0     # 2 = direccion ilegal

    def isError(self):
        return self._error


class FakeClient:
    """Memoria Modbus simulada; direcciones en `bad` devuelven error."""

    def __init__(self, mem, bad=(), dead_link=False):
        self.mem, self.bad, self.dead_link, self.calls = dict(mem), set(bad), dead_link, []

    async def read_holding_registers(self, address, count=1, device_id=1):
        self.calls.append((address, count))
        if self.dead_link:
            raise asyncio.TimeoutError()
        rng = range(address, address + count)
        if any(a in self.bad or a not in self.mem for a in rng):
            return Resp(error=True)
        return Resp([self.mem[a] for a in rng])


def put(mem, key, value):
    """Escribe en la memoria el valor crudo para una clave (con signo / 32 bit)."""
    reg = BY_KEY[key]
    size = reg["size"]
    if value < 0:
        value += 1 << (16 * size)
    for i in range(size):
        mem[reg["address"] + i] = (value >> (16 * (size - 1 - i))) & 0xFFFF


def base_mem(scale=1):
    mem = {a: 0 for a in range(0x1100, 0x1230)}   # todo el rango analogico responde
    put(mem, "pv1_voltage", 3500)      # 350,0 V
    put(mem, "pv1_current", 50)        # 5,0 A  -> 1750 W
    put(mem, "pv1_power", 1750 // scale)
    put(mem, "pv2_voltage", 3000)
    put(mem, "pv2_current", 20)        # 6,0 A? no: 2,0 A -> 600 W
    put(mem, "pv2_power", 600 // scale)
    put(mem, "bat1_voltage", 520)      # index 1 -> 52,0 V
    put(mem, "bat1_current", -100)     # -10,0 A (index 8, con signo)
    put(mem, "bat1_power", -520 // scale)
    put(mem, "bat1_soc", 855)          # 85,5 %
    put(mem, "grid_frequency", 5001)   # 50,01 Hz
    put(mem, "pv1_total_gen_energy", 123456)   # 32 bit -> 12345,6 kWh
    put(mem, "pv1_day_gen_energy", 123)        # 12,3 kWh
    put(mem, "pv2_day_gen_energy", 68)         # 6,8 kWh
    put(mem, "boost_temperature", 56)          # 56 grados (sin escala)
    put(mem, "inverter_temperature", 0xFFFB)   # -5 grados (con signo)
    return mem


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------

def test_plan_blocks_covers_everything_within_limits():
    regs = registers.REGISTERS
    blocks = reader.plan_blocks(regs)
    covered = {a for s, c in blocks for a in range(s, s + c)}
    needed = {a for r in regs for a in range(r["address"], r["address"] + r["size"])}
    assert needed <= covered
    assert all(1 <= c <= reader.MAX_BLOCK for _, c in blocks)
    assert reader.plan_blocks(regs, skip=frozenset(needed)) == []


def test_decode_signed_and_scales():
    d = reader.decode_raw
    assert d(0xFFFF, 3, 1) == -1
    assert d(0xFFF6, 8, 1) == -1.0
    assert d(0xFFFF, 9, 1) == -0.01
    assert d(855, 1, 1) == 85.5
    assert d(5001, 2, 1) == 50.01
    assert d(7, 0, 1) == 7
    assert reader.combine_words([0x0001, 0x0002]) == 0x00010002


@pytest.mark.parametrize("scale", [1, 10])
def test_auto_scale_detected_and_values_in_watts(scale):
    mem = base_mem(scale)
    put(mem, "pv2_current", 0)       # solo PV1 vota: hacen falta 3 lecturas
    put(mem, "bat1_current", 0)

    async def go():
        r = reader.IvgmReader(FakeClient(mem), slave=1)
        first = await r.poll()
        assert first.power_scale is None and first.values["pv1_power"] is None
        for _ in range(2):
            res = await r.poll()
        assert res.power_scale == scale
        v = res.values
        assert v["pv1_power"] == 1750 and v["pv2_power"] == 600 and v["total_pv_power"] == 2350
        assert v["bat1_power"] == -520 // scale * scale and v["bat1_voltage"] == 52.0
        assert v["bat1_soc"] == 85.5 and v["grid_frequency"] == 50.01
        assert v["pv1_total_gen_energy"] == 12345.6 and v["pv1_day_gen_energy"] == 12.3
        assert v["total_pv_day_energy"] == 19.1
        assert v["boost_temperature"] == 56 and v["inverter_temperature"] == -5
    run(go())


def test_three_sources_lock_in_one_poll():
    async def go():
        r = reader.IvgmReader(FakeClient(base_mem(10)), slave=1)
        res = await r.poll()
        assert res.power_scale == 10 and res.values["bat1_current"] == -10.0
    run(go())


def test_manual_scale_applies_immediately():
    async def go():
        r = reader.IvgmReader(FakeClient(base_mem(10)), slave=1, power_mode="10")
        res = await r.poll()
        assert res.values["pv1_power"] == 1750
    run(go())


def test_ambiguous_scale_stays_unknown():
    mem = base_mem(1)
    put(mem, "pv1_power", 300)  # ni 1:1 ni 1:10 respecto a 350 V x 5 A
    put(mem, "pv2_power", 300)
    put(mem, "bat1_power", 1)

    async def go():
        r = reader.IvgmReader(FakeClient(mem), slave=1)
        for _ in range(5):
            res = await r.poll()
        assert res.power_scale is None and res.values["pv1_power"] is None
    run(go())


def test_bad_register_is_isolated_then_dropped():
    mem = base_mem(1)
    bad_addr = BY_KEY["load_aphase_power"]["address"]

    async def go():
        cli = FakeClient(mem, bad={bad_addr})
        r = reader.IvgmReader(cli, slave=1, power_mode="1")
        res = await r.poll()
        assert res.values["load_aphase_power"] is None
        assert res.values["pv1_power"] == 1750          # el resto sigue leyendose
        assert res.failed_blocks == 1
        await r.poll()
        await r.poll()
        assert bad_addr in r._dead
        cli.calls.clear()
        await r.poll()
        assert not any(a <= bad_addr < a + c for a, c in cli.calls)   # ya no se pide
    run(go())


def test_dead_link_raises():
    async def go():
        r = reader.IvgmReader(FakeClient(base_mem(), dead_link=True), slave=1)
        with pytest.raises(reader.ModbusReadError):
            await r.poll()
    run(go())


def test_energy_guard():
    g = reader.EnergyGuard()
    assert g.filter("pv_total_gen_energy", 100.0) == 100.0
    assert g.filter("pv_total_gen_energy", 0.0) == 100.0            # total: nunca baja
    assert g.filter("pv1_day_gen_energy", 12.0) == 12.0
    assert g.filter("pv1_day_gen_energy", 0.0) == 12.0              # 0 espurio, 1a vez
    assert g.filter("pv1_day_gen_energy", 0.0) == 0.0               # confirmado: reinicio real
    assert g.filter("pv1_day_gen_energy", 1.0) == 1.0


def test_power_scale_unit():
    s = reader.PowerScale("auto")
    s.observe(1000, 100.0, 2.0)   # VI=200 W, ratio 5 -> ni una ni otra
    assert not s.locked
    s2 = reader.PowerScale("auto")
    for _ in range(3):
        s2.observe(20, 200.0, 1.0)  # VI=200, ratio 0,1 -> escala 10
    assert s2.value == 10


def test_unreadable_gaps_do_not_kill_needed_registers():
    """Si los huecos entre registros dan error, se dejan de leer sin perder datos."""
    mem = base_mem(1)
    needed = {a for r in registers.REGISTERS for a in range(r["address"], r["address"] + r["size"])}
    mem = {a: w for a, w in mem.items() if a in needed}     # los huecos no existen

    async def go():
        r = reader.IvgmReader(FakeClient(mem), slave=1, power_mode="1")
        res = await r.poll()
        assert res.values["pv1_power"] == 1750 and res.failed_blocks == 0
        assert not r._dead
        assert r._max_gap == 0
        res2 = await r.poll()
        assert res2.failed_blocks == 0
    run(go())
