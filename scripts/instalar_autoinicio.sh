#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Hace que el conteo de vehículos se abra solo, en pantalla completa, al encender la Orange Pi.
# Uso: scripts/instalar_autoinicio.sh          (instalar)
#      scripts/instalar_autoinicio.sh --quitar (desinstalar)
set -e
raiz="$(cd "$(dirname "$0")/.." && pwd)"
destino="$HOME/.config/autostart/conteo_vehiculos.desktop"
espejo="$HOME/.config/autostart/waveshare-mirror.desktop"  # mismo nombre: reemplaza al de /etc/xdg/autostart
if [ "$1" = "--quitar" ]; then
    rm -f "$destino" "$espejo" && echo "Autoinicio quitado ($destino, $espejo)"
    exit 0
fi
mkdir -p "$(dirname "$destino")"
cat > "$destino" <<DESK
[Desktop Entry]
Type=Application
Name=Conteo de vehículos (autoinicio)
Comment=Abre el conteo en pantalla completa al iniciar sesión
Exec=$raiz/scripts/autoinicio_conteo.sh
Terminal=false
X-GNOME-Autostart-enabled=true
DESK
# espejo del LCD 3,5" que también dibuja el puntero (el original del sistema no lo muestra),
# en núcleos lentos (A55 0-3) y baja prioridad para no restarle CPU al conteo (núcleos 6-7)
cat > "$espejo" <<DESK
[Desktop Entry]
Type=Application
Name=Waveshare LCD (con puntero)
Exec=sh -c 'test -e /run/waveshare-lcd/desktop-direct || exec taskset -c 0-3 nice -n 10 /usr/bin/python3 $raiz/scripts/mirror_lcd.py'
Terminal=false
DESK
echo "Espejo del LCD con puntero: $espejo"
echo "Autoinicio instalado: $destino -> $raiz/scripts/autoinicio_conteo.sh"
