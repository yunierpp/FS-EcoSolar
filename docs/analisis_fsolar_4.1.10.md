# Análisis de Fsolar-android 4.1.10 (FelicitySolar)

## App
- Paquete: `com.felicity.solar` · versión 4.1.10 (código 143) · minSdk 23 / targetSdk 36
- Actividad principal: `com.felicity.solar.ui.all.activity.LauncherActivity`
- Java/Kotlin nativa (4 DEX, 198 activities), ofuscada con R8 (clases tipo `z4.b$a`, `s2.a`)
- Librerías relevantes: OkHttp + Retrofit + RxJava, JPush, Bugly, Amap (mapas), ijkplayer, pdfium
- Permisos destacados: INTERNET, BLUETOOTH_*, ACCESS_WIFI_STATE, CHANGE_WIFI_STATE, CAMERA (QR), ubicación

## Dos vías de comunicación

### 1. Nube (la que da datos del inversor)
Hosts encontrados en el código:
- `https://shine-api.felicitysolar.com` (producción, usada por `t6.c1`/`t6.b0`)
- `https://shine-api-eu.felicitysolar.com` (nodo EU; hay endpoints `/app/base/nodeList`, `enable_eu_node`)
- `https://shine.felicitysolar.com` (portal web), `https://pre-api.felicitysolar.com` (pre-producción)
- `https://api.felicitysh.com`, `https://api-dev.felicitysh.com`, `https://open-api.felicitysolar.com` (API abierta, a investigar), `https://op-api-test.felicitysolar.com`

Cabeceras que añade el interceptor OkHttp (`HttpManager`):
- `Authorization: <token>` (el token va sin prefijo "Bearer"; la clave `Authorization` es `MyPreference.TOKEN`)
- `source: ANDROID`
- `version: 4.1.10`
- `lang: <idioma>`
- opcionalmente un código de nodo (`NODE_CODE`)

Login: `POST /app/base/userlogin`. **Lleva captcha de puzle deslizante** (`captchaType=blockPuzzle`, `pointJson` cifrado con `AESUtil.encode`) vía `/verification/code`, `/verification/verification`, `/verification/verificationNo`. Esto es el principal obstáculo para un login automático desde Home Assistant. Pendiente: confirmar el cuerpo exacto del login (hash de contraseña) y si existe una API alternativa (`open-api`) con clave de API.

### 2. Local (módulo Wi-Fi/datalogger)
La clase `s2.a` solo sirve para **configurar el Wi-Fi** del datalogger: habla con su web interna en `http://10.10.100.254` (`/do_cmd.html`, `/status.html`) con `Authorization: Basic YWRtaW46YWRtaW4=` (admin:admin). Parámetros: `sta_setting_ssid`, `sta_setting_wpakey`, `wifi_mode=STA`. No expone datos de energía.
Hay también un protocolo TCP `http://%s:%d/%s` y OTA por BLE (`http://BLEota/BMSOTA/`) aún sin analizar.
Librería nativa de interés: `libapssdk.so`, `libjutils.so`.

## Endpoints REST (relevantes para Home Assistant)
Datos:
- `/app/plant/list_plant`, `/app/plant/plantDetails`, `/app/plant/plantDetails_Battery`, `/app/plant/plant_device_list`
- `/app/device/list_device`, `/app/device/list_device_base_info`, `/app/device/list_device_all_type`
- `/app/device/get_device_snapshot` (estado en tiempo real)
- `/app/device/get_energy_flow2` (flujo de energía: PV/batería/red/carga)
- `/app/device/get_device_energy`, `/app/device/get_device_energy_compare`
- `/app/device/battery_pack_data`, `/app/device/get_warning_count`, `/app/pageData/home_data`, `/app/pageData/energyTrend`
Control/ajustes: `/app/device/update_device`, `/app/ecoTask/*`, `/app/ai_schedule/*`, `/app/elecPrice/*`, `/app/deviceUpdate/softwareUpdate`

## Cómo se conecta la app a cada modelo de inversor

### Conclusión principal
La app **no habla con el inversor por Modbus ni por TCP local** (no hay ninguna cadena "modbus" en el código). Todos los modelos siguen la misma arquitectura:

`Inversor --(RS485/CAN)--> datalogger Wi-Fi/4G (collectorSn) --> nube Felicity <-- app (REST + WebSocket)`

La diferencia entre modelos **no está en el transporte, sino en la definición del protocolo de datos** (qué campos hay y cómo decodificarlos), que viene empaquetada en los assets del APK y se identifica con una clave `typeCode` o `typeCode_subTypeCode`.

### 1. Tiempo real (verificado en el código)
- WebSocket: `wss://shine-api.felicitysolar.com/socket/energy-plant-flow/<plantId>` (clase `CommRoomEnergyFlowView`). Variantes: `op-api-dev`, `op-api-test`, `pre-api`.
- La app envía periódicamente: `{"type":"command","plant":<bool>,"deviceCommand":{"deviceSn":"...","collectorSn":"..."}}`.
- Los mensajes recibidos son JSON parciales que la app va fusionando (`jsonValueReplace`) en un estado acumulado (`CommEnergyEntity`).
- Pendiente de verificar: en el código descompilado el cliente WS se crea solo con la URI (no vi cabeceras ni token), pero la autenticación podría ir en otra parte. No lo he probado contra el servidor.
- Alternativa REST: `/app/device/get_device_snapshot`, `/app/device/get_energy_flow2`.

### 2. Definición de protocolo por modelo (verificado en los assets)
Archivos dentro de `assets/file_config_cache_zip/` (zips con JSON):
- `file_product_cache` → catálogo de **281 modelos** (`deviceModel`, `productCode`, `typeCode`, `subTypeCode`, `appTemplateKey`, nº de PV, fases, potencia).
- `file_data_protocol_cache` → 39 claves de protocolo: 20 son listas completas de campos y 19 son **variantes** (`{unionUrl, exclude, params}`) que heredan de otra clave y solo redefinen algunos campos. Cada campo tiene `paramName`, `position` (índice en el array, ej. `"0,2"`), `magnification` (exponente de 10 del escalado), `precisions`, `dataHandlerType`. Resueltas las herencias salen 4346 filas (`campos_protocolo.csv`). *Corrección: una versión anterior de este informe decía 1966 campos porque no contaba las variantes.*
- `file_device_cache` → parámetros ajustables por familia (`product_setting_<FAMILIA>.json`: IVEM, IVGM, IVPM, T-REX, BP, SCCM…).
- `file_data_layout_cache` → plantillas de pantalla (`PV-2_IN-1_OUT-1`, `BAT-0`, `MPPT-0`, …).
- `file_device_fault_down` → códigos de alarma/fallo. `file_permission_cache`, `file_self_test_cache`, `file_standard_cache` → permisos, autotest y normativas de red.

Regla de resolución **inferida** (no confirmada en el código): clave = `typeCode_subTypeCode` si existe, si no `typeCode`. Resuelve 262/281 modelos (19 por clave exacta, 243 por tipo). Los 19 sin coincidencia son sobre todo dispositivos con `typeCode` nulo o negativo (TJ, TCT, TCO, BDM, BDNZ, HVC, LVPKK) más IVAM 90/91, HOPE 101, OMGE y T-REX-LP 151.

### 3. Familias y su clave de protocolo
| Tipo | Familia (ejemplos) | typeCode / clave |
|---|---|---|
| Inversor híbrido/off-grid 1F | IVPM, IVPA, IVPS, IVQM | 16 |
| | IVPM-II | 17 |
| | IVEM, IVEM-LV, IVBM, IVCP | 80 (con variantes `80_<sub>`) |
| | IVAM | 86 (también 90, 91) |
| | IVCM / IVCM-II / IVDM | 83 / 88 / 89 |
| Trifásico / T-REX | T-REX, T-REX-20KLP | 82 / 84 |
| | T-REX-II, T-REX-E60 | 85 |
| | T-REX-LP (IVGM 5-10 kW) | 337 (con variantes `337_<sub>`) |
| | IVGM | 81 |
| Cargador MPPT | SCCM | 32 |
| Baterías | LPBx, FLA, LUX-x (bajo voltaje) | 112 |
| | FLH, LPBA-OH, BCU, PLHV (alto voltaje) | 119 |
| Microalmacenamiento | M1 | 113 |
| Otros | HOPE (101), CS cargador EV (1), IOTH/IOTF datalogger (0) | |

El CSV adjunto `modelos_protocolo.csv` tiene los 281 modelos con su clave; `campos_protocolo.csv` tiene los campos de cada clave con las herencias ya resueltas.

### 4. Conexión local (solo para configurar el datalogger)
- **Wi-Fi AP del datalogger:** `http://10.10.100.254` con `admin:admin` (Basic). `/do_cmd.html` fija `sta_setting_ssid`, `sta_setting_wpakey`, `wifi_mode=STA`. Solo aprovisionamiento.
- **BLE** (`r2.u`): GATT con tres variantes de servicio: `0000ff01/ff03` (servicio `000000ff`), UART transparente `49535258…/49535458…` y `49536108…/49536008…`. Se usa para aprovisionar el datalogger y actualizar el firmware de la BMS (`http://BLEota/BMSOTA/`).
- **Tramas BLE** (librería propia `com.nky.protocal`, clases `c.a` y `c.b`): comando **0x18** escribe parámetros del datalogger (`paramId` + valor) y **0x19** los lee. La trama lleva longitud, cabecera, relleno a bloques de 16 bytes (sugiere cifrado por bloques) y CRC. No he reconstruido el formato completo ni la clave.

### 5. Implicación para Home Assistant
1. **Opción A, usar la nube** (la más viable): hay que resolver el login con captcha (`/app/base/userlogin`) y luego consultar `get_device_snapshot`/`get_energy_flow2` o el WebSocket. Los nombres y escalados de campos ya están en `campos_protocolo.csv`.
2. **Opción B, local:** esta app no demuestra ningún acceso local a datos en tiempo real. Habría que ver si el datalogger abre un puerto TCP propio (analizar tráfico de red de tu equipo) o conectar directamente por RS485.

## Modelo IVGM8KLP2G1 (T-REX-LP 8 kW)

**Identificación (verificado en `product_package`):**
- Familia `T-REX-LP`, tipo `OC`, `typeCode 337`, `subTypeCode 1039` (subType `8048`), `productCode 1002020024` (también `1203080048`)
- Plantilla de pantalla `PV-2_IN-2_OUT-2`: 2 entradas PV, entrada y salida de red de 2 fases, 8 kW, `voltageLevel 2`
- Clave de protocolo: **`337_1039`**, coincidencia exacta; hereda de `337` (160 campos) y redefine 8
- Variantes del mismo 8 kW que NO son la tuya: `-EU` (1 fase, clave `337`), `-SA` (`337_527`→`337`), `-US` (`337_271`→`337`) y `IVGM8KLP3G2` (trifásico, clave `84`)

**Campos (resueltos en `ivgm8klp2g1_campos.csv`, 161 filas).** La posición `"i,j"` es [fila, columna] dentro del array que lleva el nombre del grupo; `x` es el escalado (`valor = crudo × 10^mag`). Grupos:
| Grupo | Contenido (paramName @ posición, escala) |
|---|---|
| PV | `pvVolt`@0,0 y `pv2Volt`@0,1 (×0.1 V); `pvInCurr`/`pv2InCurr`@1,x (×0.1 A); `pvPower`/`pv2Power`@2,x (×0.001 kW); `pvTotalPower` = suma de 2,0..2,2 |
| ACin (red) | `acRInVolt`/`acSInVolt` (×0.1 V), corrientes (×0.1 A), frecuencias (×0.01 Hz), `acRInPower`/`acSInPower`, `acTtlInpower` = 4,0+4,1 |
| ACout (carga) | igual que ACin; `acTotalOutActPower` = 4,0+4,1, `acTotalOutAppaPower`@3,1 |
| Batt | `emsVoltage`@0,0 (×0.001 V), `emsCurrent`@1,0 (×0.1 A), `emsPower`@2,0 (×0.001 kW) |
| Batsoc | `emsSoc`@0,0 (×0.01 %), `emsSoh`@0,1 (×0.1 %), `emsCapacity`@0,2 |
| Home / GrCTPP | `meterPower` = 1,0+1,1; `ctPower` = 0,0+0,1 (sobrescritos por la variante 1039) |
| GEN | generador/microinversor/carga inteligente (`genPower`, `smartLoadPower`, `microInvPower`…) |
| Temp | `tempMax` = máx. de 0,0 y 0,1; `tempMin`@0,2 |
| Energy | acumulados Total/Today/Month/Year (×0.1 kWh): PV, carga, red (`eGridFeed*`), batería carga/descarga, generador |
| StatLst | `modelStatus`@1,1 (estado de funcionamiento, solo en la variante 1039) |
| WorkM | `workModeStr` |

**Lo que NO está verificado:**
- No sé si el WebSocket/REST devuelve estos arrays crudos (a decodificar con esta tabla) o ya valores con nombre. Los ficheros `energy.json` y la clase `CommEnergyEntity` usan nombres como `pvTotalPower`, `acTtlInPower`, `meterPower`, `emsPower`, lo que sugiere valores ya con nombre, pero no lo he comprobado con una respuesta real.
- Los campos con `dataHandlerType 1` y posiciones tipo `"0,0:0,1"` los interpreto como suma de los elementos del rango; es una deducción.
- El signo de `emsPower`/`emsCurrent` (carga/descarga) y los significados de `modelStatus` hay que sacarlos de datos reales.

**Siguiente paso recomendado:** capturar una respuesta real de `get_device_snapshot` o del WebSocket de tu planta (con la app y un proxy, o con las herramientas de desarrollo de la web `shine.felicitysolar.com`). Con eso se cierran las tres dudas.

## Lectura por RS485/Modbus del IVGM8KLP2G1

**Fuente de los registros:** la integración `partach/ha_felicity` incluye una transcripción del documento oficial de Felicity *Inverter Communication Protocol, Series RS485, v01 2025-03-13*, centrado en el **IVGM8K**. Es Modbus RTU, 9600 8N1, esclavo 1, función 03. La integración lo soporta como `IVGM-8KLP1G1` (provisional: ningún 8K ha enviado aún un volcado de registros).

**Por qué encaja con tu IVGM8KLP2G1:** ese documento solo define fases A y B, PV1/PV2 y batería 1 (marca como "8K donot support" las fases C, PV3/PV4 y batería 2), igual que la plantilla `PV-2_IN-2_OUT-2` del APK. En el catálogo del APK, `IVGM8KLP1G1` aparece como alias de la variante -EU, así que 1G1 y 2G1 son variantes del mismo 8K.

**Cruce APK ↔ Modbus** (`cruce_apk_modbus_ivgm8k.csv`, 48 correspondencias, todas con la clave existente en el mapa del 8K): por ejemplo PV1/PV2 tensión 0x1118/0x1119, corriente 0x111C/0x111D, potencia 0x1128/0x1129; batería tensión 0x112C, corriente 0x1130, potencia 0x1131, SOC 0x1138; energías PV/batería/red por día, mes, año y total. La confianza de cada fila (alta/media/baja) va en el CSV; la correspondencia se hizo por nombre y significado, no hay un identificador común entre el APK y el documento.

**Dudas abiertas:**
- **Escala de potencia.** El documento dice W, pero en un 15K y un 20K se midió 0.01 kW para la telemetría 0x11xx. En el 8K no está medido. El APK usa ×10^-3.
- **SOC.** El APK usa ×0.01 y el documento ×0.1. Se resuelve comparando con la pantalla.
- **Signo** de la potencia y la corriente de batería, y significado de `modelStatus`/`WorkMode`.
- **Control (escritura).** El documento no define los valores de los modos. No escribir nada hasta saber qué hace cada registro.

**Siguiente paso:** ejecutar el volcado de solo lectura del repositorio con el adaptador RS485 (`tools/ivgm_dump.py --serial <puerto> --baud 9600 --slave 1 --model IVGM-8KLP1G1`), o descargar los diagnósticos de la integración, y contrastarlo con una foto de la pantalla del inversor tomada en el mismo momento.

## Lista completa de rutas extraídas
- `/app/adminuser/addDistributor`
- `/app/adminuser/editUser`
- `/app/adminuser/list`
- `/app/adminuser/list_user_name`
- `/app/adminuser/logOffUser`
- `/app/adminuser/modifyPassword`
- `/app/adminuser/user/role`
- `/app/adminuser/userList`
- `/app/ai_schedule/get`
- `/app/ai_schedule/get_price`
- `/app/ai_schedule/save_guardian`
- `/app/base/checkPassword`
- `/app/base/demoUserlogin`
- `/app/base/enable_eu_node`
- `/app/base/enable_eu_ui`
- `/app/base/forgetPassword`
- `/app/base/helpCenter`
- `/app/base/languageList`
- `/app/base/nodeList`
- `/app/base/register`
- `/app/base/switchUsers`
- `/app/base/updatePhone`
- `/app/base/userLogout`
- `/app/base/userlogin`
- `/app/cs/service/url`
- `/app/csipGridCompany/list_dnsp`
- `/app/device/battery_pack_data`
- `/app/device/checkDeviceBind`
- `/app/device/create_check`
- `/app/device/delete`
- `/app/device/device_view`
- `/app/device/getSelfCheck/result`
- `/app/device/get_device_energy`
- `/app/device/get_device_snapshot`
- `/app/device/get_energy_flow2`
- `/app/device/get_warning_count`
- `/app/device/list_device`
- `/app/device/save_device`
- `/app/device/save_device_batch`
- `/app/device/update_device`
- `/app/device/warring/group`
- `/app/ecoTask/get_ecoTask_detail`
- `/app/ecoTask/list_ecoTask`
- `/app/ecoTask/run_ecoTask`
- `/app/ecoTask/save_ecoTask`
- `/app/ecoTask/update_ecoTask`
- `/app/elecPrice/getElecPrice`
- `/app/elecPrice/update_elecPrice`
- `/app/endUser/addEndUser`
- `/app/endUser/delete`
- `/app/endUser/editEmail`
- `/app/endUser/editUser`
- `/app/endUser/resetPassword`
- `/app/endUser/userList`
- `/app/fedBack/close`
- `/app/fedBack/history_list`
- `/app/fedBack/submit_System`
- `/app/feedBack/details`
- `/app/feedBack/getPlantAddress`
- `/app/feedBack/list`
- `/app/feedBack/submit_device`
- `/app/feedBack/update`
- `/app/finance/bank/info/contact`
- `/app/finance/bank/info/list`
- `/app/finance/commission/list`
- `/app/finance/commission/settle`
- `/app/finance/commission/submit`
- `/app/finance/load/apply/approve`
- `/app/finance/load/apply/list`
- `/app/finance/load/apply/submit`
- `/app/finance/referrer/my`
- `/app/finance/referrer/register`
- `/app/finance/referrer/update`
- `/app/finance/settlement/total`
- `/app/greenPowerPlan/prediction`
- `/app/menu/list_menu`
- `/app/message/list_message`
- `/app/messageLog/list_pop_up`
- `/app/organ/list_organ_name`
- `/app/packageCombinatUser/delete`
- `/app/pageData/energyTrend`
- `/app/pageData/home_data`
- `/app/pageData/home_terminal`
- `/app/pageData/window_message`
- `/app/plant/collect_plant`
- `/app/plant/create_plant`
- `/app/plant/currencyIso`
- `/app/plant/default_plant`
- `/app/plant/delete_plant`
- `/app/plant/getPlantClimateVo`
- `/app/plant/list_collect_plant`
- `/app/plant/list_condition_plant`
- `/app/plant/list_plant`
- `/app/plant/list_plant_name`
- `/app/plant/list_plant_transfer`
- `/app/plant/plantDetails`
- `/app/plant/plantDetails_Battery`
- `/app/plant/plant_device_list`
- `/app/plant/save_scenario`
- `/app/plant/transfer`
- `/app/plant/un_collect_plant`
- `/app/plant/update_plant`
- `/app/plant/update_plant_address`
- `/app/points/apply/check/device`
- `/app/points/apply/submit`
- `/app/points/apply/userlist`
- `/app/points/level/list`
- `/app/points/list/device`
- `/app/points/my`
- `/app/points/question/type`
- `/app/points/rules/description`
- `/app/tag/list_tag`
- `/app/tag/list_tag_all`
- `/app/tag/list_tag_name`
- `/app/tag/save_tag`
- `/app/video/list_video`
- `app/adminuser/delete`
- `app/adminuser/editUser`
- `app/adminuser/resetPassword`
- `app/ai_schedule/save`
- `app/cs/service/whatsapp/url`
- `app/deviceUpdate/softwareBack`
- `app/deviceUpdate/softwareUpdate`
- `appawake/status`
- `appgwc/status`
- `application/dvbsubs`
- `application/grpc`
- `application/id3`
- `application/jason`
- `application/json`
- `application/mp4`
- `application/msword`
- `application/ogg`
- `application/pdf`
- `application/pgs`
- `application/sdp`
- `application/vnd.dvb.ait`
- `application/vobsub`
- `application/webm`
- `application/xml`
- `application/zip`
- `v1/reqtime`
- `v1/user`
