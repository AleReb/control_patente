# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Genera un video de prueba: una foto de auto/patente que baja (entra) y luego sube (sale).
Uso: python scripts/video_sintetico.py data/cl_plates/Mercedes-Benz_GLA_200_4Matic.jpg salida.mp4
"""
import sys, cv2, numpy as np
foto = cv2.imread(sys.argv[1]); W, H, FPS = 1280, 720, 15
s = 420 / foto.shape[0]; foto = cv2.resize(foto, None, fx=s, fy=s)
fh, fw = foto.shape[:2]
vw = cv2.VideoWriter(sys.argv[2], cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
def cuadro(y):
    f = np.full((H, W, 3), 60, np.uint8)
    y0, y1 = max(0, y), min(H, y + fh); x0 = (W - fw) // 2
    if y1 > y0: f[y0:y1, x0:x0 + fw] = foto[y0 - y:y1 - y]
    return f
quieto = [cuadro(-fh)] * FPS  # 1 s vacío
ys = np.linspace(-fh * 0.6, H - fh * 0.3, FPS * 4).astype(int)  # 4 s bajando
for f in quieto + [cuadro(y) for y in ys] + quieto * 2 + [cuadro(y) for y in ys[::-1]] + quieto:
    vw.write(f)
vw.release(); print("ok", sys.argv[2])
