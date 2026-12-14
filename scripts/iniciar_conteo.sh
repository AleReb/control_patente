#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Inicia el conteo de vehículos con la webcam y ventana. Log en pruebas/conteo.log
cd "$(dirname "$0")/.." || exit 1
mkdir -p pruebas
exec 9>pruebas/.camara.lock
flock -n 9 || { echo "La cámara ya está en uso por otro programa de control_patente"; exit 0; }
export DISPLAY="${DISPLAY:-:0}"
exec taskset -c 4-7 .venv/bin/python -u -m control_patente.conteo --fuente 0 --patentes \
     --db pruebas/conteo.db --csv pruebas/csv --capturas pruebas/capturas_conteo "$@" >> pruebas/conteo.log 2>&1
