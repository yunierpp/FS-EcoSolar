"""Prueba de extremo a extremo contra un servidor Modbus RTU-sobre-TCP de pymodbus."""

import asyncio
import importlib
import socket
import sys
import types
from pathlib import Path

import pytest

pymodbus = pytest.importorskip("pymodbus")

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "felicity_ivgm8k"
if "fiv" not in sys.modules:
    pkg = types.ModuleType("fiv")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["fiv"] = pkg
reader = importlib.import_module("fiv.reader")
registers = importlib.import_module("fiv.registers")
BY_KEY = {r["key"]: r for r in registers.REGISTERS}


@pytest.fixture(autouse=True)
def _allow_local_sockets(request):
    """El plugin de Home Assistant bloquea sockets; este test usa un servidor local."""
    try:
        request.getfixturevalue("socket_enabled")
    except pytest.FixtureLookupError:
        pass
    yield


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _context(mem):
    from pymodbus.datastore import ModbusServerContext, ModbusSparseDataBlock
    try:
        from pymodbus.datastore import ModbusDeviceContext as Ctx
    except ImportError:  # pymodbus < 3.10
        from pymodbus.datastore import ModbusSlaveContext as Ctx
    store = Ctx(hr=ModbusSparseDataBlock(mem))
    try:
        return ModbusServerContext(devices={1: store}, single=False)
    except TypeError:
        return ModbusServerContext(slaves={1: store}, single=False)


def _put(mem, key, value):
    reg = BY_KEY[key]
    size = reg["size"]
    if value < 0:
        value += 1 << (16 * size)
    for i in range(size):
        mem[reg["address"] + i] = (value >> (16 * (size - 1 - i))) & 0xFFFF


async def _run(mem, slave=1, scale=10):
    from pymodbus.framer import FramerType
    from pymodbus.server import ModbusTcpServer
    port = _free_port()
    server = ModbusTcpServer(_context(mem), framer=FramerType.RTU, address=("127.0.0.1", port))
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.3)
    client = reader.make_client({"connection": "tcp", "host": "127.0.0.1", "port": port,
                                 "tcp_framer": "rtu", "timeout": 2})
    try:
        await reader.ensure_connected(client)
        r = reader.IvgmReader(client, slave=slave)
        res = await r.poll()
        for _ in range(2):
            res = await r.poll()
        return r, res
    finally:
        client.close()
        await server.shutdown()
        task.cancel()


def test_real_server_with_gaps():
    """Solo existen los registros del mapa (los huecos dan 'direccion ilegal')."""
    mem = {}
    for r in registers.REGISTERS:
        for a in range(r["address"], r["address"] + r["size"]):
            mem[a] = 0
    _put(mem, "pv1_voltage", 3500)
    _put(mem, "pv1_current", 50)
    _put(mem, "pv1_power", 175)
    _put(mem, "bat1_voltage", 520)
    _put(mem, "bat1_current", -100)
    _put(mem, "bat1_power", -52)
    _put(mem, "bat1_soc", 855)
    _put(mem, "pv_total_gen_energy", 70000)
    res = asyncio.run(_run(mem))[1]
    v = res.values
    assert res.failed_blocks == 0
    assert res.power_scale == 10
    assert v["pv1_power"] == 1750 and v["bat1_power"] == -520
    assert v["bat1_voltage"] == 52.0 and v["bat1_current"] == -10.0 and v["bat1_soc"] == 85.5
    assert v["pv_total_gen_energy"] == 7000.0


def test_real_server_wrong_slave_raises():
    mem = {a: 0 for a in range(0x1100, 0x1230)}
    with pytest.raises(reader.ModbusReadError):
        asyncio.run(_run(mem, slave=7))
