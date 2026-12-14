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
- **Abrir solo al encender:** `scripts/instalar_autoinicio.sh` agrega el conteo al inicio de sesión (pantalla completa, se reabre si se cae; con **CERRAR** queda cerrado hasta el próximo reinicio). Para quitarlo: `scripts/instalar_autoinicio.sh --quitar`.
- Con `--patentes`, intenta leer la patente de cada vehículo en segundo plano sin frenar el conteo.
- Resultados en la tabla `conteos` de la base SQLite (`--db`).

## Próximos pasos

1. Script de video: detección de movimiento → seguimiento → votación entre cuadros → línea virtual (entra/sale) → SQLite.
2. Conversión del detector a la NPU (formato `.nb`, toolkit Acuity).
3. Servicio `systemd` headless.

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
