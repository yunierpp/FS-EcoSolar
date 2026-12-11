# Publicar la integracion en HACS

HACS es el "marketplace" de integraciones de la comunidad de Home Assistant. Hay dos niveles:

1. **Repositorio personalizado** (inmediato): cualquiera puede instalar la integracion anadiendo tu repositorio a HACS.
2. **Lista por defecto de HACS** (aparece al buscar en HACS sin anadir nada): requiere cumplir los requisitos y pasar revision.
   La cola de revision puede tardar **meses**.

Fuente de los requisitos: <https://hacs.xyz/docs/publish/include> y <https://hacs.xyz/docs/publish/integration>.

## Paso 0: sustituir los marcadores `OWNER`

Reemplaza `OWNER` por tu usuario de GitHub en: `LICENSE`, `custom_components/felicity_ivgm8k/manifest.json`
(`codeowners` como `@usuario`, `documentation`, `issue_tracker`).

## Nivel 1: instalar como repositorio personalizado (ya)

1. Sube este contenido a la raiz de `FS-EcoSolar` (repositorio **publico**).
2. En Home Assistant: HACS > menu de tres puntos > *Repositorios personalizados* > pega la URL del repo, categoria **Integracion**.
3. Descarga, reinicia Home Assistant y anade la integracion en *Ajustes > Dispositivos y servicios*.

## Nivel 2: lista por defecto de HACS

Checklist (todo debe cumplirse antes de enviar):

- [ ] Repositorio publico en GitHub, no archivado, con **descripcion**, **issues activados** y **topics** (por ejemplo `home-assistant`, `hacs`, `integration`, `modbus`, `felicity`).
- [ ] **Licencia** que GitHub identifique y la OSI apruebe. Aqui es MIT; comprueba en la pagina del repo que GitHub muestra "MIT License" (no "Other").
- [ ] Una sola integracion en `custom_components/` (aqui `felicity_ivgm8k`).
- [ ] `manifest.json` con `domain`, `documentation`, `issue_tracker`, `codeowners`, `name`, `version`.
- [ ] `hacs.json` con al menos `name`.
- [ ] Carpeta de marca con `icon.png`: `custom_components/felicity_ivgm8k/brand/` (valido desde Home Assistant 2026.3; ya incluye `icon.png`, `logo.png`, `dark_logo.png`).
- [ ] Las acciones de GitHub **HACS** y **Hassfest** (`.github/workflows/validate.yml`) pasan en verde, sin errores ni ignorados.
- [ ] El dominio `felicity_ivgm8k` no coincide con una integracion del nucleo de Home Assistant.
- [ ] Al menos **una release completa** de GitHub (no solo un tag), creada **despues** de que pasen las acciones. Usa la version del manifest, por ejemplo `v0.1.0`.

Envio:

1. Haz fork de <https://github.com/hacs/default>.
2. Crea una rama nueva desde `master` (no commits directos en `master`).
3. Anade `TU_USUARIO/FS-EcoSolar` al archivo `integration`, **en orden alfabetico**.
4. Abre el PR **desde tu cuenta personal** (no de una organizacion) y rellena la plantilla completa.
5. Solo el propietario o un colaborador principal puede enviarlo. Marca el PR como "ready for review" cuando este listo.

## Antes de enviarlo: consejo realista

Esta integracion esta **sin verificar con un 8K real** (escala de potencia, signos, energia de red). Publicarla en la lista
por defecto con esas dudas abiertas genera issues. Lo razonable es: usar primero el nivel 1, validarla con tu inversor
(y con otros usuarios si los hay), resolver las dudas del README y despues pedir la inclusion.

## Integracion en el nucleo de Home Assistant

Es otro camino, mucho mas exigente (biblioteca de comunicacion independiente publicada en PyPI, tests con cobertura casi total,
revision de calidad del equipo de HA). No es el objetivo ahora.

## Como publicar una version nueva (lo que HACS muestra como "version")

HACS muestra el nombre de la ultima *release* de GitHub. Sin releases muestra el hash del commit
(por ejemplo `c7a4fba`).

1. Sube el cambio y cambia `version` en `custom_components/felicity_ivgm8k/manifest.json` (p. ej. `0.11.0`).
2. Crea la etiqueta con el mismo numero y subela:
   `git tag v0.11.0 && git push origin v0.11.0`
   (el flujo `.github/workflows/release.yml` crea la release y comprueba que coincida con el manifest).
   Tambien puedes crearla a mano en GitHub: *Releases -> Draft a new release*.
3. En Home Assistant, HACS pasa a mostrar `v0.11.0` como disponible; tras actualizar y reiniciar
   aparece como instalada.
