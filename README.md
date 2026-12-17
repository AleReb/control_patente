# control_patente

Reconocimiento de patentes vehiculares chilenas (ALPR) con registro de entradas y salidas, pensado para correr en un computador embebido **Orange Pi 4 Pro** (Allwinner A733, NPU VIP9000) en modo headless.

Proyecto de Centro C+ – Universidad del Desarrollo. Estado: **prototipo / pruebas (v0.1.0)**.

## Qué hace hoy

- Detecta la patente en una imagen (YOLOv9-tiny) y la lee (OCR fast-plate-ocr).
- Corrige la lectura según los formatos chilenos:

  | Tipo | Formato | Ejemplo |
  |---|---|---|
  | Auto actual (2007+) | `LLLL·NN`, solo consonantes | `GK·SB·78` |
  | Auto antiguo | `LL·NNNN` | `ZD·65·34` |
  | Moto actual | `LLL·NN` | `BJH·61` |
  | Moto antigua | `LL·NNN` | `SD·648` |

## Resultados (2026-12-11, CPU Cortex-A76, `yolo-v9-t-384` + `cct-xs-v1-global`)

- **20/20 patentes civiles correctas** sobre las fotos de `data/cl_plates/`.
- Fallan (esperable): patentes de Carabineros, formato anterior a 1985 y patentes muy pequeñas en la imagen.
- ~250 ms por imagen de 1280 px. El detector toma ~150 ms y el OCR ~16 ms → el siguiente paso es llevar el detector a la NPU.
- Las lecturas con confianza de OCR baja (< 0,8) deben descartarse: el corrector puede "acomodar" una lectura errónea a un formato válido.

## Uso

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
taskset -c 6,7 .venv/bin/python scripts/test_images.py data/cl_plates   # guarda imágenes anotadas en results/
```

`taskset -c 6,7` usa los 2 núcleos rápidos (Cortex-A76).

## Estructura

```
control_patente/chile.py      validación y corrección de formatos chilenos
scripts/test_images.py        prueba sobre una carpeta de imágenes
scripts/bench.py, split.py    benchmarks de detector / OCR
scripts/download_commons.py   descarga las fotos de prueba
scripts/commons_credits.py    genera los créditos de las fotos
data/cl_plates/               fotos de prueba (Wikimedia Commons) + CREDITS.md
```

## Conteo de vehículos que entran y salen

```bash
.venv/bin/python -m control_patente.conteo --fuente 0            # webcam, pantalla completa
.venv/bin/python -m control_patente.conteo --fuente 0 --ventana  # webcam, ventana normal
.venv/bin/python -m control_patente.conteo --fuente rtsp://... --headless --patentes
```

- Detecta autos, motos, buses y camiones con YOLOv5 en la NPU (~43 ms/cuadro) y los sigue entre cuadros.
- Cuenta cada vehículo una vez al cruzar la línea; la flecha verde indica el sentido que cuenta como ENTRA.
- **En la ventana:** arrastra con el mouse para dibujar la línea (cualquier ángulo); el botón **INVERTIR** (o tecla `i`) cambia el sentido de entrada; **REINICIAR** (o tecla `r`) vuelve el marcador a 0 sin borrar datos (queda registrado en la tabla `reinicios`). El marcador parte en 0 en cada inicio. Se guarda en `config_linea.json` y se reutiliza en modo `--headless`.
- Con `--patentes`, intenta leer la patente de cada vehículo en segundo plano sin frenar el conteo.
- Resultados en la tabla `conteos` de la base SQLite (`--db`) y, con `--csv CARPETA`, un CSV por día.

### Modo kiosko al encender

En la Orange Pi (escritorio XFCE con inicio de sesión automático):

```bash
scripts/instalar_autoinicio.sh            # instala ~/.config/autostart/conteo_vehiculos.desktop
sudo reboot                               # al volver, el conteo se abre solo con la webcam
scripts/instalar_autoinicio.sh --quitar   # para desactivarlo
```

- `scripts/autoinicio_conteo.sh` espera la webcam, evita que la pantalla se apague y lanza `scripts/iniciar_conteo.sh` (webcam 0, con lectura de patentes).
- Si el programa se cae, se vuelve a abrir a los 5 s. Si se cierra con **CERRAR**, `q` o `Esc`, queda cerrado hasta el próximo reinicio (o hasta abrirlo con el ícono del escritorio).
- En HDMI se abre en una ventana para poder usar el escritorio. En el LCD se mantiene la pantalla completa. Si faltan cuadros durante 6 s, el conteo se cierra con error y el autoinicio espera la webcam para reintentar.

### Monitor HDMI enchufable y pantalla Waveshare 3,5"

La Orange Pi usa la pantalla SPI Waveshare 3,5" y, opcionalmente, un monitor HDMI. El modo de X se elige **solo al arrancar** (`/usr/local/lib/waveshare-lcd/start-xorg.sh`):

| Al iniciar la sesión | Escritorio |
|---|---|
| Sin monitor HDMI/DP | Escritorio virtual de 960×640 (driver `dummy`) copiado al LCD de 3,5" |
| Con monitor HDMI/DP | Escritorio en el monitor, y también copiado al LCD |

Para que enchufar o desenchufar el HDMI funcione con el equipo encendido, se instala un vigilante (una vez, con sudo):

```bash
sudo scripts/instalar_hotplug_hdmi.sh     # servicio systemd hotplug-hdmi
journalctl -t hotplug-hdmi -f             # ver qué hace
```

- `scripts/hotplug_hdmi.sh` revisa cada 2 s si hay monitor conectado y en qué modo corre X. Si no coinciden (dos lecturas seguidas), reinicia LightDM. El autologin y el autoinicio vuelven a abrir el conteo en la pantalla que corresponda.
- El cambio toma entre 10 y 20 s y en ese tiempo no se cuenta. Lo ya contado queda en la base de datos.
- Desinstalar: `sudo systemctl disable --now hotplug-hdmi && sudo rm /etc/systemd/system/hotplug-hdmi.service`.

**Puntero en el LCD.** La copia original al LCD (`mirror-desktop.py`) no muestra el puntero del mouse. `scripts/instalar_autoinicio.sh` instala también `~/.config/autostart/waveshare-mirror.desktop`, que reemplaza al del sistema por `scripts/mirror_lcd.py`. Esa versión dibuja el puntero (con XFixes), convierte a RGB565 con Pillow (~3 ms por cuadro en vez de ~45 ms) y no reenvía por SPI los cuadros que no cambiaron. Para volver a la original, borra ese archivo `.desktop`.

### Reparto de la CPU

El Allwinner A733 tiene 2 núcleos rápidos (A76: 6 y 7) y 6 lentos (A55: 0-5). La NPU hace la detección de vehículos.

| Proceso | Núcleos | Notas |
|---|---|---|
| Conteo (`iniciar_conteo.sh`) | 6, 7 | Con los A55 incluidos no rendía más: 22,4 contra 24,0 cuadros/s, y la lectura de patentes ~270 ms por recorte en ambos casos. |
| Espejo del LCD (`mirror_lcd.py`) | 0-3, `nice 10` | 3 cuadros/s, ~23 % de un núcleo lento. |

Para destinar todos los recursos al reconocimiento, el conteo corre también sin pantalla (`--headless`). En ese caso no hacen falta ni el espejo ni el escritorio.

### Dónde quedan los resultados

Con `scripts/iniciar_conteo.sh` (y por lo tanto con el autoinicio) todo se guarda en `pruebas/`, que **no se sube al repositorio** (contiene patentes, que son datos personales):

| Archivo | Contenido |
|---|---|
| `pruebas/conteo.db` | Base SQLite: tabla `conteos` (fecha/hora, ENTRA/SALE, clase, patente, recorte) y tabla `reinicios`. Se acumula entre reinicios; nunca se borra sola. |
| `pruebas/csv/conteo_AAAA-MM-DD.csv` | Un CSV por día, actualizado con cada vehículo contado (separador `;`, se abre directo en Excel). |
| `pruebas/capturas_conteo/` | Recortes de los vehículos cuya patente se leyó. |
| `pruebas/conteo.log` | Registro del programa (inicios, cambios de línea, errores). |

Para exportar otro rango de fechas o ver los totales por día:

```bash
.venv/bin/python -m control_patente.exportar --db pruebas/conteo.db --resumen
.venv/bin/python -m control_patente.exportar --db pruebas/conteo.db --desde 2026-12-01 --hasta 2026-12-31 --salida diciembre.csv
```

### Chequeo remoto liviano (SSH/PuTTY, sin pantalla)

Cada 5 s (`--estado-cada`) el conteo deja en `/dev/shm/control_patente/` (en RAM, no gasta la SD) un `estado.json` (~200 bytes) y una `miniatura.jpg` del cuadro anotado (160 px, ~3 KB). Desde una sesión SSH:

```bash
.venv/bin/python -m control_patente.estado                     # 16:27:00 E12 S9 +3 7.8fps | ENTRA auto 14:02:58 BBBB10
.venv/bin/python -m control_patente.estado --imagen            # + miniatura a color (~23 KB a 60 columnas)
.venv/bin/python -m control_patente.estado --imagen --modo ascii -w 60   # ~1 KB: para enlaces lentos
.venv/bin/python -m control_patente.estado --imagen --seguir 10          # se refresca solo si hay datos nuevos
```

Si el resumen tiene más de 3 intervalos de antigüedad, avisa `SIN DATOS`: el contador está detenido. La línea de texto y el `--json` están pensados para enviarse por LoRa o una red de poca capacidad. **Ojo:** incluyen la última patente leída, que es un dato personal: no los mandes por un enlace sin cifrar. Para ver cualquier imagen en la terminal: `python -m control_patente.terminal foto.jpg --modo 256`. En PuTTY: *Translation → UTF-8* y *Colours → 24-bit*.

## Próximos pasos

1. Script de video: detección de movimiento → seguimiento → votación entre cuadros → línea virtual (entra/sale) → SQLite.
2. Mejorar los detectores y recompilarlos para la NPU (formato `.nb`, toolkit Acuity): primero llevar el detector de patentes a la NPU, después reentrenar con imágenes de la cámara real y evaluar YOLOv8/YOLO11. Detalle en [docs/mejoras_detector.md](docs/mejoras_detector.md).
3. Servicio `systemd` headless (sin pantalla); con pantalla ya existe el modo kiosko.

## Licencias

| Componente | Licencia |
|---|---|
| Software (`control_patente/`, `scripts/`) | [GPL-3.0-only](LICENSE) |
| Documentación | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Imágenes de prueba | Licencia original de cada archivo ([créditos](data/cl_plates/CREDITS.md)) |
| Nombres y logos C+ / UDD | Reservados ([TRADEMARKS.md](TRADEMARKS.md)) |

Detalle en [NOTICE.md](NOTICE.md) y [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Para contribuir, ver [CONTRIBUTING.md](CONTRIBUTING.md). Para citar, ver [CITATION.cff](CITATION.cff).

> **Aviso de uso.** Este software se proporciona tal como está, sin garantía y conforme a su licencia. C+/UDD no garantiza compatibilidad, disponibilidad, ausencia de errores o vulnerabilidades ni idoneidad para aplicaciones críticas. El usuario es responsable de probar, validar e integrar el material en su propio contexto. Este aviso no agrega restricciones a la licencia. Ver [DISCLAIMER.md](DISCLAIMER.md).

> **Datos personales.** Los registros de patentes con fecha y hora pueden ser datos personales. Las bases de datos y capturas generadas por el sistema no se publican en este repositorio. Ver [data/DATA_README.md](data/DATA_README.md).

> **No respaldo.** Las modificaciones, productos o servicios de terceros basados en este material no representan necesariamente a Centro C+ ni a Universidad del Desarrollo.
