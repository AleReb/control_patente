#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Copia el escritorio X11 al framebuffer del LCD Waveshare 3,5" (ili9486), incluido el puntero.

Reemplaza /usr/local/lib/waveshare-lcd/mirror-desktop.py mediante ~/.config/autostart/waveshare-mirror.desktop
(lo crea scripts/instalar_autoinicio.sh; borrar ese archivo vuelve al espejo original).
ImageGrab no captura el puntero, así que se lee con XFixes y se dibuja encima de cada cuadro.
"""

import ctypes
import ctypes.util
from pathlib import Path
from time import monotonic, sleep

from PIL import Image, ImageChops, ImageGrab

WIDTH = 480
HEIGHT = 320
FPS = 6
FPS_REPOSO = 3


class XFixesCursorImage(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort),
                ("xhot", ctypes.c_ushort), ("yhot", ctypes.c_ushort),
                ("cursor_serial", ctypes.c_ulong),
                ("pixels", ctypes.POINTER(ctypes.c_ulong)),
                ("atom", ctypes.c_ulong), ("name", ctypes.c_char_p)]


class Puntero:
    """Imagen y posición del puntero vía XFixes; si algo falla, devuelve None y el espejo sigue."""

    def __init__(self):
        self.x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        self.xf = ctypes.CDLL(ctypes.util.find_library("Xfixes") or "libXfixes.so.3")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XFree.argtypes = [ctypes.c_void_p]
        self.xf.XFixesGetCursorImage.restype = ctypes.POINTER(XFixesCursorImage)
        self.xf.XFixesGetCursorImage.argtypes = [ctypes.c_void_p]
        self.dpy = self.x11.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("no se pudo abrir el display X")
        self.serial = None
        self.imagen = None

    def leer(self):
        p = self.xf.XFixesGetCursorImage(self.dpy)
        if not p:
            return None
        try:
            c = p.contents
            if c.cursor_serial != self.serial:  # la forma cambió: convertir de nuevo
                n = c.width * c.height
                argb = bytearray(4 * n)
                for i in range(n):
                    v = c.pixels[i] & 0xFFFFFFFF
                    argb[4 * i:4 * i + 4] = v.to_bytes(4, "little")  # B G R A
                img = Image.frombytes("RGBA", (c.width, c.height), bytes(argb), "raw", "BGRA")
                # XFixes entrega alfa premultiplicado
                self.imagen = Image.frombytes("RGBa", img.size, img.tobytes()).convert("RGBA")
                self.serial = c.cursor_serial
            return c.x - c.xhot, c.y - c.yhot, c.xhot, c.yhot, self.imagen
        finally:
            self.x11.XFree(p)


graphics = Path("/sys/class/graphics")
panels = [
    fb for fb in graphics.glob("fb[0-9]*")
    if (fb / "name").read_text().strip() == "fb_ili9486"
]
if len(panels) != 1:
    raise SystemExit("No se encontró un único framebuffer fb_ili9486.")

panel = panels[0]
geometry = (panel / "virtual_size").read_text().strip()
stride = int((panel / "stride").read_text())
depth = int((panel / "bits_per_pixel").read_text())
if geometry != "480,320" or depth != 16 or stride != WIDTH * 2:
    raise SystemExit("El framebuffer no tiene el formato esperado de 480 × 320 RGB565.")

try:
    puntero = Puntero()
except OSError:
    puntero = None


# RGB888 -> RGB565 little-endian con tablas de Pillow (en C): ~3 ms por cuadro, contra ~45 ms en Python puro
_G_BAJO = [(v & 0x1C) << 3 for v in range(256)]
_B = [v >> 3 for v in range(256)]
_R = [v & 0xF8 for v in range(256)]
_G_ALTO = [v >> 5 for v in range(256)]


def rgb565(frame):
    r, g, b = frame.split()
    bajo = ImageChops.add(g.point(_G_BAJO), b.point(_B))
    alto = ImageChops.add(r.point(_R), g.point(_G_ALTO))
    return Image.merge("LA", (bajo, alto)).tobytes()


def cuadro():
    desktop = ImageGrab.grab().convert("RGB")
    w, h = desktop.size
    escala = min(WIDTH / w, HEIGHT / h)
    nw, nh = round(w * escala), round(h * escala)
    frame = Image.new("RGB", (WIDTH, HEIGHT))
    ox, oy = (WIDTH - nw) // 2, (HEIGHT - nh) // 2
    frame.paste(desktop.resize((nw, nh), Image.Resampling.BILINEAR), (ox, oy))
    if puntero:
        try:
            dato = puntero.leer()
        except Exception:  # nunca detener el espejo por el puntero
            dato = None
        if dato:
            x, y, xhot, yhot, img = dato
            # posición escalada, pero el puntero a tamaño natural para que se vea en el LCD chico
            px = ox + round((x + xhot) * escala) - xhot
            py = oy + round((y + yhot) * escala) - yhot
            frame.paste(img, (px, py), img)
    return frame


with (Path("/dev") / panel.name).open("r+b", buffering=0) as framebuffer:
    anterior = None
    activo_hasta = 0
    while True:
        started = monotonic()
        imagen = cuadro()
        if imagen != anterior:  # si nada cambió no se reenvía por SPI
            pixels = rgb565(imagen)
            framebuffer.seek(0)
            if framebuffer.write(pixels) != len(pixels):
                raise OSError("La escritura en el framebuffer quedó incompleta.")
            anterior = imagen
            activo_hasta = started + 1
        fps = FPS if started < activo_hasta else FPS_REPOSO
        sleep(max(0, 1 / fps - (monotonic() - started)))
