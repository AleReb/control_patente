#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Hace que el conteo de vehículos se abra solo, en pantalla completa, al encender la Orange Pi.
# Uso: scripts/instalar_autoinicio.sh          (instalar)
#      scripts/instalar_autoinicio.sh --quitar (desinstalar)
set -e
raiz="$(cd "$(dirname "$0")/.." && pwd)"
destino="$HOME/.config/autostart/conteo_vehiculos.desktop"
if [ "$1" = "--quitar" ]; then
    rm -f "$destino" && echo "Autoinicio quitado ($destino)"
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
echo "Autoinicio instalado: $destino -> $raiz/scripts/autoinicio_conteo.sh"
