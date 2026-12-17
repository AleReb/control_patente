#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Arranque automático del conteo al iniciar sesión (lo llama ~/.config/autostart/conteo_vehiculos.desktop).
# Abre el conteo en pantalla completa y lo vuelve a abrir si se cae. Si se cierra con CERRAR/q/Esc
# (salida 0) no se reabre hasta el próximo reinicio.
cd "$(dirname "$0")/.." || exit 1
mkdir -p pruebas
export DISPLAY="${DISPLAY:-:0}"
xset s off -dpms s noblank 2>/dev/null   # que la pantalla no se apague
for _ in $(seq 30); do                   # esperar la webcam (hasta ~30 s tras el arranque)
    ls /dev/video* >/dev/null 2>&1 && break
    sleep 1
done
sleep 3                                  # dejar que el escritorio termine de cargar
while true; do
    while [ ! -c /dev/video0 ]; do sleep 2; done
    scripts/iniciar_conteo.sh "$@"
    estado=$?
    [ "$estado" -eq 0 ] && break
    echo "$(date '+%F %T') autoinicio: el conteo terminó con código $estado; se reabre en 5 s" >> pruebas/conteo.log
    sleep 5
done
