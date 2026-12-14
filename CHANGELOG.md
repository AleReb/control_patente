# Changelog

## [Sin publicar]

### Añadido
- `control_patente/video.py`: webcam/RTSP/archivo → movimiento → detector+OCR → seguimiento → votación → cruce de línea (ENTRA/SALE) o modo alternado → SQLite + recortes.
- `scripts/video_sintetico.py`: video de prueba (auto que entra y sale).
- `control_patente/conteo.py`: conteo de vehículos (auto/moto/bus/camión) que entran y salen por cruce de línea, con YOLOv5 en la NPU (~43 ms/cuadro) y lectura de patente opcional en segundo plano.
- Línea de conteo editable con el mouse (cualquier ángulo), botón INVERTIR y guardado en `config_linea.json` (`control_patente/linea.py`).
- Botón REINICIAR (tecla `r`); el marcador parte en 0 en cada inicio y los reinicios quedan en la tabla `reinicios`.
- El conteo abre siempre en pantalla completa (`--ventana` para ventana normal) y la reajusta al conectar o desconectar un monitor HDMI/DP.
- Autoinicio al encender: `scripts/instalar_autoinicio.sh` + `scripts/autoinicio_conteo.sh` (reabre el conteo si se cae).
- Resultados en CSV: `--csv CARPETA` mantiene un `conteo_AAAA-MM-DD.csv` por día (lo usa `iniciar_conteo.sh` en `pruebas/csv/`), y `python -m control_patente.exportar` exporta cualquier rango o muestra totales por día.

### Corregido
- Cerrar la ventana con la X ya no termina con un error de OpenCV (`NULL guiReceiver`).
- `control_patente/npu.py`: acceso a la NPU VIP9000 vía VIPLite con ctypes.
- Probado con webcam Genius FaceCam 1000X (720p MJPG, 30 FPS).

## [0.1.0] – 2026-12-11

### Añadido
- Corrector de formatos de patentes chilenas (`control_patente/chile.py`).
- Script de prueba sobre carpetas de imágenes y benchmarks de detector/OCR.
- 25 imágenes de prueba de Wikimedia Commons con créditos.
- Licencias y avisos según la propuesta de licenciamiento C+ (GPL-3.0-only, CC-BY-SA-4.0).

### Resultados
- 20/20 patentes civiles leídas correctamente en Orange Pi 4 Pro (CPU), ~250 ms/imagen.
