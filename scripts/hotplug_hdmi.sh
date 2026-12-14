#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Vigila el HDMI/DP y reinicia la sesión gráfica (LightDM) cuando el monitor externo no coincide con
# el modo en que arrancó X. /usr/local/lib/waveshare-lcd/start-xorg.sh elige el modo solo al arrancar:
#   - sin monitor -> X "dummy" (escritorio virtual copiado al LCD 3,5"): el HDMI no muestra nada
#   - con monitor -> X normal en el HDMI
# Con el autologin y el autoinicio, el conteo se vuelve a abrir solo tras el reinicio.
# Lo corre el servicio hotplug-hdmi.service (como root).
INTERVALO=2
CONFIRMAR=2      # lecturas seguidas iguales antes de actuar (evita rebotes al enchufar)
ESPERA=20        # segundos de gracia tras reiniciar LightDM

monitor_conectado() {
    grep -qx connected /sys/class/drm/card*-HDMI-*/status /sys/class/drm/card*-DP-*/status 2>/dev/null
}

discrepancias=0
while sleep "$INTERVALO"; do
    systemctl is-active -q lightdm || { discrepancias=0; continue; }
    pgrep -x Xorg >/dev/null || { discrepancias=0; continue; }
    if pgrep -f 'Xorg.*headless-xorg\.conf' >/dev/null; then virtual=1; else virtual=0; fi
    if monitor_conectado; then hdmi=1; else hdmi=0; fi
    # discrepancia: hay monitor y X está en virtual, o no hay monitor y X no está en virtual
    if [ "$hdmi" -eq "$virtual" ]; then
        discrepancias=$((discrepancias + 1))
    else
        discrepancias=0
    fi
    if [ "$discrepancias" -ge "$CONFIRMAR" ]; then
        if [ "$hdmi" -eq 1 ]; then msg="monitor conectado"; else msg="monitor desconectado"; fi
        logger -t hotplug-hdmi "$msg; reiniciando LightDM para cambiar de modo"
        systemctl restart lightdm
        discrepancias=0
        sleep "$ESPERA"
    fi
done
