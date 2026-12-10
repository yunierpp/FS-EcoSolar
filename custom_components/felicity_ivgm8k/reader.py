"""Lectura Modbus RTU del Felicity IVGM 8K.  Sin dependencias de Home Assistant.

SOLO LECTURA: la unica llamada Modbus es la funcion 03 (leer holding registers).
Nada en este modulo puede escribir en el inversor.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .registers import REGISTERS

_LOGGER = logging.getLogger(__name__)

#: Maximo de registros por peticion.  Con 9600 baud una peticion de 40 son ~0,1 s.
MAX_BLOCK = 40
#: Hueco maximo (en registros) que se lee de mas para unir dos bloques cercanos.
MAX_GAP = 6
#: Un registro suelto que falla tantas veces seguidas se deja de pedir.
DEAD_AFTER = 3


class ModbusReadError(Exception):
    """No se pudo leer nada del inversor (enlace caido, esclavo equivocado...)."""


# ---------------------------------------------------------------------------
# Decodificacion
# ---------------------------------------------------------------------------

def to_signed(raw: int, size: int) -> int:
    bits = 16 * size
    return raw - (1 << bits) if raw >= (1 << (bits - 1)) else raw


def combine_words(words: list[int]) -> int:
    """Une palabras de 16 bit; la primera es la alta (big endian)."""
    raw = 0
    for word in words:
        raw = (raw << 16) | (word & 0xFFFF)
    return raw


def decode_raw(raw: int, index: int, size: int) -> int | float:
    """Aplica el `index` del mapa.  No aplica la escala de potencia."""
    if index == 1:
        return raw / 10.0
    if index == 2:
        return raw / 100.0
    if index == 3:
        return to_signed(raw, size)
    if index == 8:
        return to_signed(raw, size) / 10.0
    if index == 9:
        return to_signed(raw, size) / 100.0
    return raw


# ---------------------------------------------------------------------------
# Planificacion de bloques
# ---------------------------------------------------------------------------

def plan_blocks(registers: list[dict[str, Any]], max_block: int = MAX_BLOCK,
                max_gap: int = MAX_GAP, skip: frozenset[int] = frozenset()
                ) -> list[tuple[int, int]]:
    """Agrupa las direcciones necesarias en bloques (inicio, cantidad)."""
    needed: set[int] = set()
    for reg in registers:
        for a in range(reg["address"], reg["address"] + reg["size"]):
            if a not in skip:
                needed.add(a)
    blocks: list[tuple[int, int]] = []
    start = prev = None
    for addr in sorted(needed):
        if start is None:
            start = prev = addr
            continue
        gap = range(prev + 1, addr)
        if (addr - prev - 1 <= max_gap and addr - start + 1 <= max_block
                and not any(a in skip for a in gap)):
            prev = addr
        else:
            blocks.append((start, prev - start + 1))
            start = prev = addr
    if start is not None:
        blocks.append((start, prev - start + 1))
    return blocks


# ---------------------------------------------------------------------------
# Escala de potencia (W o 0,01 kW por cuenta): no esta medida en un 8K
# ---------------------------------------------------------------------------

class PowerScale:
    """Vatios por cuenta de los registros de potencia.

    El documento de Felicity dice W, pero en un 15K y un 20K se midieron
    0,01 kW por cuenta.  En un 8K nadie lo ha medido, asi que en modo "auto"
    se compara la potencia con tension x corriente y se fija cuando 3 muestras
    coinciden con una escala y ninguna con la otra.
    """

    MIN_VI_W = 150.0
    NEEDED = 3

    def __init__(self, mode: str = "auto") -> None:
        self.mode = mode
        self.votes = {1: 0, 10: 0}
        self.value: int | None = int(mode) if mode in ("1", "10") else None

    @property
    def locked(self) -> bool:
        return self.value is not None

    def observe(self, power_raw: float, volts: float | None, amps: float | None) -> None:
        if self.locked or volts is None or amps is None:
            return
        vi = abs(volts * amps)
        if vi < self.MIN_VI_W or power_raw == 0:
            return
        ratio = abs(power_raw) / vi
        if 0.65 <= ratio <= 1.5:
            self.votes[1] += 1
        elif 0.065 <= ratio <= 0.15:
            self.votes[10] += 1
        else:
            return
        for scale, other in ((1, 10), (10, 1)):
            if self.votes[scale] >= self.NEEDED and self.votes[other] == 0:
                self.value = scale
                _LOGGER.info("Escala de potencia detectada: %s W por cuenta", scale)
                return
        if sum(self.votes.values()) >= 10 and self.votes[1] and self.votes[10]:
            _LOGGER.warning("Escala de potencia ambigua (%s); fijala a mano en las opciones",
                            self.votes)


# ---------------------------------------------------------------------------
# Guarda de contadores de energia
# ---------------------------------------------------------------------------

class EnergyGuard:
    """Evita que un 0 espurio rompa las estadisticas de energia de HA.

    - Contadores "total": nunca bajan.
    - Contadores dia/mes/ano: pueden bajar (reinicio), pero solo cuando el
      valor menor se repite en dos lecturas seguidas.
    """

    def __init__(self) -> None:
        self.last: dict[str, float] = {}
        self.pending: dict[str, float] = {}

    def filter(self, key: str, new: float) -> float:
        last = self.last.get(key)
        if last is None or new >= last:
            self.pending.pop(key, None)
            self.last[key] = new
            return new
        if "_total_" in key:
            return last
        if self.pending.get(key) == new:
            self.pending.pop(key, None)
            self.last[key] = new
            return new
        self.pending[key] = new
        return last


# ---------------------------------------------------------------------------
# Lector
# ---------------------------------------------------------------------------

@dataclass
class PollResult:
    values: dict[str, Any] = field(default_factory=dict)
    failed_blocks: int = 0
    total_blocks: int = 0
    power_scale: int | None = None


class IvgmReader:
    """Lee el mapa del 8K a traves de un cliente pymodbus asincrono."""

    def __init__(self, client: Any, slave: int, power_mode: str = "auto",
                 registers: list[dict[str, Any]] | None = None) -> None:
        self.client = client
        self.slave = slave
        self.registers = registers if registers is not None else REGISTERS
        self.scale = PowerScale(power_mode)
        self.guard = EnergyGuard()
        self._fail_count: dict[int, int] = {}
        self._dead: set[int] = set()
        self._needed = {a for r in self.registers
                        for a in range(r["address"], r["address"] + r["size"])}
        self._max_gap = MAX_GAP
        self._comm_errors = 0
        self._lock = asyncio.Lock()

    # -- acceso Modbus -----------------------------------------------------

    async def _read(self, address: int, count: int) -> tuple[list[int] | None, bool]:
        """Devuelve (palabras, fallo_de_comunicacion).

        fallo_de_comunicacion = True para timeout / enlace caido (no tiene
        sentido partir el bloque); False para una respuesta de excepcion
        Modbus (direccion ilegal...), donde partir el bloque si ayuda.
        """
        try:
            try:
                rr = await self.client.read_holding_registers(address, count=count,
                                                              device_id=self.slave)
            except TypeError:  # pymodbus < 3.10
                rr = await self.client.read_holding_registers(address, count=count,
                                                              slave=self.slave)
        except (asyncio.TimeoutError, OSError) as err:
            _LOGGER.debug("Fallo de comunicacion en %#06x x%d: %s", address, count, err)
            return None, True
        except Exception as err:  # ModbusException y derivadas
            _LOGGER.debug("Error Modbus en %#06x x%d: %s", address, count, err)
            return None, True
        if rr is None:
            return None, True
        if rr.isError():
            # Solo "direccion ilegal" (2) o "valor ilegal" (3) justifican partir el
            # bloque; cualquier otra excepcion (esclavo ocupado/averiado 4-6,
            # pasarela 0x0A/0x0B) o un ModbusIOException se trata como fallo del enlace.
            return None, getattr(rr, "exception_code", None) not in (2, 3)
        regs = list(getattr(rr, "registers", []) or [])
        return (regs, False) if len(regs) == count else (None, False)

    async def _read_block(self, start: int, count: int, out: dict[int, int]) -> int:
        """Lee un bloque; si falla lo parte por la mitad.  Devuelve fallos finales."""
        words, comm_error = await self._read(start, count)
        self._comm_errors = self._comm_errors + 1 if comm_error else 0
        if comm_error:
            return count          # sin respuesta: no tiene sentido partir el bloque
        if words is not None:
            out.update({start + i: w for i, w in enumerate(words)})
            for a in range(start, start + count):
                self._fail_count.pop(a, None)
            return 0
        if count == 1:
            if start not in self._needed:
                # Relleno entre dos registros que no responde: no volver a leer huecos.
                self._max_gap = 0
                return 0
            n = self._fail_count.get(start, 0) + 1
            self._fail_count[start] = n
            if n >= DEAD_AFTER:
                self._dead.add(start)
                _LOGGER.warning("El registro %#06x no responde; se deja de pedir", start)
            return 1
        half = count // 2
        return (await self._read_block(start, half, out)
                + await self._read_block(start + half, count - half, out))

    # -- sondeo completo ---------------------------------------------------

    async def poll(self) -> PollResult:
        async with self._lock:
            blocks = plan_blocks(self.registers, max_gap=self._max_gap,
                                 skip=frozenset(self._dead))
            words: dict[int, int] = {}
            failed = 0
            ok_blocks = 0
            self._comm_errors = 0
            for start, count in blocks:
                bad = await self._read_block(start, count, words)
                failed += bad
                if bad < count:
                    ok_blocks += 1
                elif ok_blocks == 0 and self._comm_errors >= 3:
                    break          # enlace caido: no esperar un timeout por bloque
            if blocks and ok_blocks == 0:
                raise ModbusReadError("El inversor no responde a ninguna lectura")
            return self._decode_all(words, failed, len(blocks))

    def _decode_all(self, words: dict[int, int], failed: int, total: int) -> PollResult:
        res = PollResult(failed_blocks=failed, total_blocks=total)
        raw_power: dict[str, int | float] = {}
        plain: dict[str, Any] = {}
        for reg in self.registers:
            addrs = range(reg["address"], reg["address"] + reg["size"])
            if any(a not in words for a in addrs):
                res.values[reg["key"]] = None
                continue
            raw = combine_words([words[a] for a in addrs])
            value = decode_raw(raw, reg["index"], reg["size"])
            if reg["kind"] == "power":
                raw_power[reg["key"]] = value
            else:
                if reg["device_class"] == "energy" and isinstance(value, float):
                    value = self.guard.filter(reg["key"], value)
                plain[reg["key"]] = value
        # Autodeteccion de escala con PV1, PV2 y bateria
        for p, v, i in (("pv1_power", "pv1_voltage", "pv1_current"),
                        ("pv2_power", "pv2_voltage", "pv2_current"),
                        ("bat1_power", "bat1_voltage", "bat1_current")):
            if p in raw_power:
                self.scale.observe(raw_power[p], plain.get(v), plain.get(i))
        res.values.update(plain)
        scale = self.scale.value
        res.power_scale = scale
        for key, raw in raw_power.items():
            res.values[key] = None if scale is None else round(raw * scale)
        # Agregado: PV total
        p1, p2 = res.values.get("pv1_power"), res.values.get("pv2_power")
        res.values["total_pv_power"] = None if p1 is None or p2 is None else p1 + p2
        # Agregado: energia FV de hoy (PV1 + PV2)
        e1, e2 = res.values.get("pv1_day_gen_energy"), res.values.get("pv2_day_gen_energy")
        res.values["total_pv_day_energy"] = (
            None if e1 is None or e2 is None else round(e1 + e2, 2))
        return res


# ---------------------------------------------------------------------------
# Creacion del cliente pymodbus
# ---------------------------------------------------------------------------

def make_client(conf: dict[str, Any]) -> Any:
    """Cliente pymodbus a partir de la configuracion (serie o TCP/RTU)."""
    if conf.get("connection") == "tcp":
        from pymodbus.client import AsyncModbusTcpClient
        from pymodbus.framer import FramerType
        framer = FramerType.RTU if conf.get("tcp_framer", "rtu") == "rtu" else FramerType.SOCKET
        return AsyncModbusTcpClient(conf["host"], port=conf.get("port", 502),
                                    framer=framer, timeout=conf.get("timeout", 3))
    from pymodbus.client import AsyncModbusSerialClient
    return AsyncModbusSerialClient(conf["serial_port"], baudrate=conf.get("baudrate", 9600),
                                   bytesize=8, parity="N", stopbits=1,
                                   timeout=conf.get("timeout", 3))


async def ensure_connected(client: Any) -> None:
    if not getattr(client, "connected", False):
        await client.connect()
    if not getattr(client, "connected", False):
        raise ModbusReadError("No se pudo abrir la conexion con el adaptador")


ClientFactory = Callable[[], Awaitable[Any]]
