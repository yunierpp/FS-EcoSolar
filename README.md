# FS-EcoSolar: Felicity IVGM 8K por Modbus RTU para Home Assistant

Integracion **de solo lectura** para el inversor hibrido **Felicity IVGM8KLP2G1** (8 kW, 2 fases)
conectado por RS485. Lee la telemetria con la funcion Modbus 03; **no escribe nada** en el inversor
y no incluye control ni gestion de energia.

> **Estado: experimental.** El mapa de registros viene del documento oficial de Felicity
> (*Inverter Communication Protocol, Series RS485, v01 2025-03-13*, centrado en el 8K), pero **ningun
> 8K ha sido verificado con hardware real**. Lee la seccion "Lo que hay que verificar" antes de fiarte de los numeros.

## Conexion

- Modbus RTU, **9600 8N1**, esclavo **1** (valores del documento).
- Adaptador USB-RS485 a los terminales RS485 del inversor (A con A, B con B), o una pasarela RS485-TCP
  (elige trama `rtu` para pasarelas transparentes, `socket` para Modbus TCP nativo).
- Requiere Home Assistant con `pymodbus >= 3.10`.

## Instalacion

**Con HACS (recomendado):** HACS > *Repositorios personalizados* > URL de este repositorio, categoria *Integracion*. Guia de publicacion en la lista por defecto: `docs/PUBLICAR_EN_HACS.md`.

**Manual:**

1. Copia `custom_components/felicity_ivgm8k` a la carpeta `config/custom_components/` de Home Assistant
   (o anade este repositorio a HACS como repositorio personalizado) y reinicia.
2. *Ajustes > Dispositivos y servicios > Anadir integracion > Felicity IVGM 8K*.
3. Elige adaptador serie o pasarela TCP. La integracion prueba la lectura antes de crear la entrada.

## Intervalo de lectura

Se elige al configurar la conexion (de 1 a 20 segundos, 10 por defecto) y se puede cambiar despues en
*Configurar* de la integracion. Con 1 s la lectura completa puede tardar mas que el intervalo a 9600
baudios: en ese caso Home Assistant simplemente lanza la siguiente lectura al terminar la anterior.

## Entidades

- **Activadas por defecto (45 de registros + Total PV Power):** PV1/PV2 (tension, corriente, potencia), bateria (tension, corriente, potencia, SOC),
  red A/B (tension, corriente, frecuencia), carga A/B, potencias totales de red y carga, potencia CT A/B,
  temperaturas, modo de trabajo, codigos de aviso/fallo, y los contadores de energia principales.
- **Desactivadas por defecto (categoria diagnostico):** el resto de registros (BMS, generador, microinversor,
  contadores por mes/ano, etc.). Actívalas en la ficha del dispositivo si las necesitas.
- **Total PV Power:** PV1 + PV2 (calculado).
- **Power scale (W per count):** diagnostico; muestra la escala de potencia detectada o vacio si aun no se sabe.

## Lo que hay que verificar (con tu inversor)

1. **Escala de potencia.** El documento dice vatios, pero en un 15K y un 20K se midieron 0,01 kW por cuenta.
   En un 8K no esta medido. Por eso, en modo `auto`, la integracion compara potencia con tension x corriente
   (PV1, PV2 y bateria) y fija la escala cuando 3 muestras coinciden con una sola de las dos.
   **Hasta que la fije, los sensores de potencia salen como "desconocido"** (de noche sin flujo puede tardar).
   Puedes forzarla en *Opciones* (`1` o `10`). Comprueba que coincide con la app/pantalla.
2. **Signo** de la potencia y la corriente de bateria (carga/descarga) y de la potencia de red: no esta documentado.
3. **SOC.** El documento lo da en 0,1 %; el APK de la app usa otra escala en su API en la nube. Compara con la pantalla.
4. **Contadores de 32 bit.** Se asume que la primera palabra es la alta, el orden que usa `partach/ha_felicity`; no esta medido en un 8K.
   Si un total de energia sale absurdo, avisa.
5. **Energia de red.** Los nombres "Grid ... Cost Energy" y "Grid ... Gen Energy" vienen del documento; no esta confirmado
   cual es importacion y cual exportacion. Verificalo antes de usarlos en el panel de Energia.
6. **Fases.** Hay A y B (no C). Compara los totales de red/carga con la suma de A+B.

Los contadores de energia estan protegidos: los "total" nunca bajan y los de dia/mes/ano solo bajan si el valor
menor se repite en dos lecturas seguidas (evita picos por un 0 espurio).

## Si algo no coincide

Descarga los diagnosticos de la integracion (*Dispositivo > Descargar diagnosticos*) y comparalos con una foto de la pantalla
del inversor tomada en el mismo momento. Para un volcado completo de registros sin Home Assistant, el proyecto
[partach/ha_felicity](https://github.com/partach/ha_felicity) incluye `tools/ivgm_dump.py` (solo lectura).

## Pruebas

```
pip install pymodbus pytest
python -m pytest tests -q
```
Las pruebas cubren la decodificacion, la deteccion de escala, el manejo de errores y una lectura de extremo a extremo
contra un servidor Modbus RTU simulado de pymodbus. **No ejecutan Home Assistant.**

## Creditos y licencia

MIT. La tabla de registros procede del documento de Felicity tal como lo transcribe
[partach/ha_felicity](https://github.com/partach/ha_felicity) (MIT, (c) 2025 partach); los nombres y escalas se
contrastaron con los datos de configuracion de la app Android de Felicity. No afiliado a Felicity Solar.

## Documentacion del analisis (carpeta `docs/`)

- `analisis_fsolar_4.1.10.md`: analisis de la app Android de Felicity 4.1.10 (API en la nube, protocolo por modelo, cruce con Modbus).
- `cruce_apk_modbus_ivgm8k.csv`: correspondencia entre campos de la app y registros Modbus del 8K.
- `ivgm8klp2g1_campos.csv`, `campos_protocolo.csv`, `modelos_protocolo.csv`: definiciones de campos y catalogo de modelos extraidos de la app.
