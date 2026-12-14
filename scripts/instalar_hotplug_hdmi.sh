#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Instala el vigilante de HDMI (requiere sudo):  sudo scripts/instalar_hotplug_hdmi.sh
# Desinstalar: sudo systemctl disable --now hotplug-hdmi && sudo rm /etc/systemd/system/hotplug-hdmi.service
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Ejecuta con sudo: sudo $0"; exit 1; }
cd "$(dirname "$0")"
install -D -m 755 hotplug_hdmi.sh /usr/local/lib/control_patente/hotplug_hdmi.sh
install -m 644 hotplug-hdmi.service /etc/systemd/system/hotplug-hdmi.service
systemctl daemon-reload
systemctl enable --now hotplug-hdmi.service
echo "Listo. Registro: journalctl -t hotplug-hdmi -f"
