#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Inicia control_patente con la webcam y ventana de vista previa. Log en pruebas/webcam.log
cd "$(dirname "$0")/.." || exit 1
mkdir -p pruebas
exec 9>pruebas/.webcam.lock
flock -n 9 || { echo "Ya está corriendo"; exit 0; }
export DISPLAY="${DISPLAY:-:0}"
exec taskset -c 6,7 .venv/bin/python -u -m control_patente.video --fuente 0 --diagnostico \
     --db pruebas/webcam.db --capturas pruebas/capturas_webcam "$@" >> pruebas/webcam.log 2>&1
