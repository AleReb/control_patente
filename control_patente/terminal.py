# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Dibuja imágenes en la terminal (PuTTY, xterm, consola SSH) sin entorno gráfico.

Modos, de más a menos bytes:
  color  24 bits con medios bloques ▀ (2 píxeles por celda)
  256    paleta xterm-256 con medios bloques (PuTTY viejo)
  gris   escala de grises de 256 colores con medios bloques
  ascii  solo caracteres " .:-=+*#%@" sin códigos de color: lo más liviano

  python -m control_patente.terminal foto.jpg --modo ascii -w 60
"""
import argparse
import shutil
import sys

import cv2
import numpy as np

MODOS = ("color", "256", "gris", "ascii")
_RAMPA = np.array(list(" .:-=+*#%@"))


def _a256(rgb):
    """RGB (N,3) uint8 -> índices xterm-256 (cubo 6x6x6)."""
    v = rgb.astype(np.int32)
    q = np.where(v < 48, 0, np.where(v < 115, 1, (v - 35) // 40))
    return 16 + 36 * q[:, 0] + 6 * q[:, 1] + q[:, 2]


def a_texto(img_bgr, ancho=80, alto_max=24, modo="color"):
    """Convierte una imagen BGR (numpy) en texto para la terminal."""
    if modo not in MODOS:
        raise ValueError(f"modo debe ser uno de {MODOS}")
    h, w = img_bgr.shape[:2]
    # en la terminal una celda es ~2 veces más alta que ancha
    filas_por_celda = 1 if modo == "ascii" else 2
    esc = min(ancho / w, alto_max * 2 / h)
    nw = max(1, int(w * esc))
    nh = max(filas_por_celda, int(h * esc / 2 * filas_por_celda))
    nh -= nh % filas_por_celda
    img = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_AREA)

    if modo == "ascii":
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        idx = (g.astype(np.int32) * (len(_RAMPA) - 1) // 255)
        return "\n".join("".join(_RAMPA[fila]).rstrip() for fila in idx)

    if modo == "gris":
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.int32)
        cod = 232 + g * 23 // 255
        fmt = lambda a, b: "\x1b[38;5;%d;48;5;%dm" % (a, b)
    elif modo == "256":
        rgb = img[:, :, ::-1].reshape(-1, 3)
        cod = _a256(rgb).reshape(nh, nw)
        fmt = lambda a, b: "\x1b[38;5;%d;48;5;%dm" % (a, b)
    else:
        cod = img[:, :, ::-1]
        fmt = lambda a, b: "\x1b[38;2;%d;%d;%d;48;2;%d;%d;%dm" % (*a, *b)

    lineas = []
    for y in range(0, nh, 2):
        partes, prev = [], None
        for x in range(nw):
            a, b = cod[y, x], cod[y + 1, x]
            clave = (tuple(a), tuple(b)) if modo == "color" else (int(a), int(b))
            if clave != prev:  # no repetir códigos iguales: menos bytes por el enlace
                partes.append(fmt(*clave))
                prev = clave
            partes.append("▀")
        partes.append("\x1b[0m")
        lineas.append("".join(partes))
    return "\n".join(lineas)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("imagenes", nargs="+")
    ap.add_argument("-w", "--ancho", type=int, default=0, help="columnas (0 = ancho de la terminal)")
    ap.add_argument("--modo", choices=MODOS, default="color")
    a = ap.parse_args()
    cols, filas = shutil.get_terminal_size((80, 24))
    for ruta in a.imagenes:
        img = cv2.imread(ruta)
        if img is None:
            print(f"no se pudo leer {ruta}", file=sys.stderr)
            continue
        print(a_texto(img, a.ancho or cols, max(4, filas - 2), a.modo))


if __name__ == "__main__":
    main()
