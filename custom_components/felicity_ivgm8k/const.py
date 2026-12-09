"""Constantes de la integracion Felicity IVGM 8K."""

DOMAIN = "felicity_ivgm8k"

CONF_CONNECTION = "connection"        # "serial" | "tcp"
CONF_SERIAL_PORT = "serial_port"
CONF_BAUDRATE = "baudrate"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_TCP_FRAMER = "tcp_framer"        # "rtu" (pasarela transparente) | "socket" (Modbus TCP)
CONF_SLAVE = "slave"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_POWER_SCALE = "power_scale"      # "auto" | "1" | "10"

DEFAULT_BAUDRATE = 9600               # segun el documento RS485 del IVGM 8K
DEFAULT_SLAVE = 1
DEFAULT_PORT = 502
DEFAULT_SCAN_INTERVAL = 10
DEFAULT_POWER_SCALE = "auto"

MODEL = "IVGM8KLP2G1"
MANUFACTURER = "Felicity Solar"
