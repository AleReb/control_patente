# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Línea de conteo libre (cualquier ángulo), con sentido de entrada configurable y guardado en JSON."""
import json
import pathlib

import cv2
import numpy as np


class LineaConteo:
    """Segmento p1-p2 en coordenadas normalizadas (0..1). Cruzar hacia el lado `sentido` (+1/-1) es ENTRA.
    El lado +1 es el que queda a la izquierda de la flecha p1->p2 en la imagen (eje y hacia abajo)."""

    def __init__(self, p1=(0.5, 0.05), p2=(0.5, 0.95), sentido=1):
        self.p1, self.p2, self.sentido = tuple(p1), tuple(p2), sentido

    # ---- configuración
    @classmethod
    def desde_texto(cls, spec):
        """'v:0.5:derecha', 'h:0.6:abajo' o 'x1,y1,x2,y2[:+|-]' (fracciones)."""
        if spec[0] in "hv" and spec[1] == ":":
            o, pos, s = spec.split(":")
            pos = float(pos)
            if o == "v":
                lin = cls((pos, 0.02), (pos, 0.98))
                lin.sentido = lin._lado_de_vector((1, 0)) * (1 if s == "derecha" else -1)
            else:
                lin = cls((0.02, pos), (0.98, pos))
                lin.sentido = lin._lado_de_vector((0, 1)) * (1 if s == "abajo" else -1)
            return lin
        coords, _, s = spec.partition(":")
        x1, y1, x2, y2 = map(float, coords.split(","))
        return cls((x1, y1), (x2, y2), -1 if s == "-" else 1)

    @classmethod
    def cargar(cls, ruta, por_defecto):
        p = pathlib.Path(ruta)
        if p.is_file():
            d = json.loads(p.read_text())
            return cls(d["p1"], d["p2"], d.get("sentido", 1))
        return cls.desde_texto(por_defecto)

    def guardar(self, ruta):
        pathlib.Path(ruta).write_text(json.dumps({"p1": self.p1, "p2": self.p2, "sentido": self.sentido}, indent=2))

    def invertir(self):
        self.sentido *= -1

    # ---- geometría
    def _lado_de_vector(self, v):
        dx, dy = self.p2[0] - self.p1[0], self.p2[1] - self.p1[1]
        return 1 if dx * v[1] - dy * v[0] > 0 else -1

    def _norm(self, c, w, h):
        return c[0] / w, c[1] / h

    def lado(self, c, w, h):
        x, y = self._norm(c, w, h)
        dx, dy = self.p2[0] - self.p1[0], self.p2[1] - self.p1[1]
        return 1 if dx * (y - self.p1[1]) - dy * (x - self.p1[0]) > 0 else -1

    def dentro_del_tramo(self, c, w, h, margen=0.1):
        """True si la proyección del punto cae sobre el segmento (con margen), para no contar lo que pasa por fuera."""
        x, y = self._norm(c, w, h)
        d = np.array(self.p2) - np.array(self.p1)
        t = float(np.dot((x - self.p1[0], y - self.p1[1]), d) / (np.dot(d, d) + 1e-9))
        return -margen <= t <= 1 + margen

    def direccion(self, lado_ini, lado_fin):
        return "ENTRA" if lado_fin == self.sentido else "SALE"

    # ---- dibujo
    def dibujar(self, img, color=(0, 200, 255)):
        h, w = img.shape[:2]
        a = (int(self.p1[0] * w), int(self.p1[1] * h))
        b = (int(self.p2[0] * w), int(self.p2[1] * h))
        cv2.line(img, a, b, color, 3)
        cv2.circle(img, a, 7, color, -1)
        cv2.circle(img, b, 7, color, -1)
        # normal hacia el lado de ENTRA (en píxeles)
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = np.array([-dy, dx], float) * self.sentido  # vector hacia el lado +1 es (-dy, dx)
        n /= np.linalg.norm(n) + 1e-9
        m = np.array([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])
        L = 70
        ini, fin = tuple((m - n * L).astype(int)), tuple((m + n * L).astype(int))
        cv2.arrowedLine(img, ini, fin, (0, 255, 0), 4, tipLength=0.3)
        cv2.putText(img, "ENTRA", (fin[0] - 35, fin[1] + (25 if n[1] >= 0 else -12)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.8, (0, 255, 0), 2)
        cv2.putText(img, "SALE", (ini[0] - 30, ini[1] + (-12 if n[1] >= 0 else 25)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (0, 140, 255), 2)
