# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Conteo de vehículos que entran y salen de una calle.

Detecta vehículos (auto, moto, bus, camión) con YOLOv5 en la NPU, los sigue entre cuadros y
cuenta cada cruce de una línea virtual según su sentido. Opcionalmente intenta leer la patente
en segundo plano (CPU) sin frenar el conteo.

Ejemplos:
  python -m control_patente.conteo --fuente 0                        # webcam con ventana
  python -m control_patente.conteo --fuente 0 --linea h:0.6:abajo    # línea horizontal
  python -m control_patente.conteo --fuente rtsp://... --headless --patentes
"""
import argparse
import collections
import datetime as dt
import logging
import pathlib
import queue
import sqlite3
import threading
import time

import cv2
import numpy as np

from .chile import corregir, formatear
from .vehiculos import CLASES_VEHICULO, DetectorVehiculos
from .video import Camara, Linea

log = logging.getLogger("conteo")


# --------------------------------------------------------------------------- seguimiento
class Vehiculo:
    _sig = 1

    def __init__(self, caja, clase, conf, t):
        self.id = Vehiculo._sig
        Vehiculo._sig += 1
        self.caja, self.t_ult, self.visto = caja, t, 1
        self.clases = collections.Counter({clase: conf})
        self.puntos = collections.deque([self.centro], maxlen=40)
        self.lado_ini = None
        self.contado = None          # id de fila en la BD cuando ya se contó
        self.recorte, self.area_rec = None, 0

    @property
    def centro(self):
        x1, y1, x2, y2 = self.caja
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    @property
    def clase(self):
        return CLASES_VEHICULO.get(self.clases.most_common(1)[0][0], "?")

    def actualizar(self, caja, clase, conf, t):
        self.caja, self.t_ult = caja, t
        self.visto += 1
        self.clases[clase] += conf
        self.puntos.append(self.centro)


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-6)


class Seguidor:
    """Asociación codiciosa por IoU y distancia, con predicción lineal de la posición
    (los autos rápidos se mueven mucho entre cuadros)."""

    def __init__(self, ttl=0.8):
        self.vehiculos, self.ttl = [], ttl

    def actualizar(self, dets, t):
        pares = []
        for v in self.vehiculos:
            # predicción: última posición + último desplazamiento
            dx = dy = 0
            if len(v.puntos) >= 2:
                dx, dy = v.puntos[-1][0] - v.puntos[-2][0], v.puntos[-1][1] - v.puntos[-2][1]
            pc = (v.centro[0] + dx, v.centro[1] + dy)
            w = v.caja[2] - v.caja[0]
            h = v.caja[3] - v.caja[1]
            for j, d in enumerate(dets):
                cx, cy = (d[0] + d[2]) / 2, (d[1] + d[3]) / 2
                dist = np.hypot(cx - pc[0], cy - pc[1]) / max(w, h, 1)
                io = _iou(v.caja, d[:4])
                if io > 0.1 or dist < 1.0:
                    pares.append((io - dist, v, j))
        pares.sort(key=lambda x: -x[0])
        usados_v, usados_d = set(), set()
        for _, v, j in pares:
            if v.id in usados_v or j in usados_d:
                continue
            usados_v.add(v.id)
            usados_d.add(j)
            d = dets[j]
            v.actualizar(tuple(d[:4]), d[5], d[4], t)
        for j, d in enumerate(dets):
            if j not in usados_d:
                self.vehiculos.append(Vehiculo(tuple(d[:4]), d[5], d[4], t))
        vencidos = [v for v in self.vehiculos if t - v.t_ult > self.ttl]
        self.vehiculos = [v for v in self.vehiculos if t - v.t_ult <= self.ttl]
        return vencidos


# --------------------------------------------------------------------------- base de datos
class RegistroConteo:
    def __init__(self, ruta):
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("""CREATE TABLE IF NOT EXISTS conteos (
            id INTEGER PRIMARY KEY, ts TEXT NOT NULL, direccion TEXT NOT NULL, clase TEXT,
            vehiculo_id INTEGER, patente TEXT, captura TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_conteos_ts ON conteos(ts)")
        self.db.commit()

    def contar(self, v, direccion):
        with self.lock:
            cur = self.db.execute("INSERT INTO conteos (ts, direccion, clase, vehiculo_id) VALUES (?,?,?,?)",
                                  (dt.datetime.now().isoformat(timespec="seconds"), direccion, v.clase, v.id))
            self.db.commit()
            return cur.lastrowid

    def poner_patente(self, fila, patente, captura):
        with self.lock:
            self.db.execute("UPDATE conteos SET patente=?, captura=? WHERE id=?", (patente, captura, fila))
            self.db.commit()

    def totales_hoy(self):
        hoy = dt.date.today().isoformat()
        with self.lock:
            r = dict(self.db.execute("SELECT direccion, COUNT(*) FROM conteos WHERE ts >= ? GROUP BY direccion",
                                     (hoy,)).fetchall())
        return r.get("ENTRA", 0), r.get("SALE", 0)


# --------------------------------------------------------------------------- patentes en segundo plano
class LectorPatentes(threading.Thread):
    """Lee la patente del mejor recorte de cada vehículo contado, sin bloquear el conteo."""

    def __init__(self, registro, carpeta, conf_min=0.8):
        super().__init__(daemon=True)
        self.cola = queue.Queue(maxsize=8)
        self.reg, self.carpeta, self.conf_min = registro, carpeta, conf_min
        if carpeta:
            pathlib.Path(carpeta).mkdir(parents=True, exist_ok=True)

    def enviar(self, fila, recorte):
        try:
            self.cola.put_nowait((fila, recorte))
        except queue.Full:
            log.debug("cola de patentes llena; se omite")

    def run(self):
        from fast_alpr import ALPR
        alpr = ALPR(detector_model="yolo-v9-t-384-license-plate-end2end", ocr_model="cct-xs-v1-global-model")
        while True:
            fila, rec = self.cola.get()
            mejor = (None, 0.0)
            for r in alpr.predict(rec):
                if not (r.ocr and r.ocr.text):
                    continue
                c = r.ocr.confidence
                c = float(np.mean(c)) if isinstance(c, (list, tuple, np.ndarray)) else float(c)
                pat = corregir(r.ocr.text)[0] if c >= self.conf_min else None
                if pat and c > mejor[1]:
                    mejor = (pat, c)
            if mejor[0]:
                ruta = None
                if self.carpeta:
                    ruta = str(pathlib.Path(self.carpeta) / f"{dt.datetime.now():%Y%m%d_%H%M%S}_{mejor[0]}.jpg")
                    cv2.imwrite(ruta, rec)
                self.reg.poner_patente(fila, mejor[0], ruta)
                log.info("   patente fila %d: %s (%.0f%%)", fila, formatear(mejor[0]), mejor[1] * 100)


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", default="0", help="índice de webcam (0), URL rtsp:// o archivo de video")
    ap.add_argument("--ancho", type=int, default=1280)
    ap.add_argument("--alto", type=int, default=720)
    ap.add_argument("--headless", action="store_true", help="sin ventana (producción)")
    ap.add_argument("--linea", default="v:0.5:derecha",
                    help="orientación:posición:sentido_de_ENTRADA, ej. v:0.5:derecha o h:0.6:abajo")
    ap.add_argument("--conf", type=float, default=0.35, help="confianza mínima del detector de vehículos")
    ap.add_argument("--min-cuadros", type=int, default=3, help="cuadros mínimos de seguimiento para contar")
    ap.add_argument("--patentes", action="store_true", help="intentar leer la patente de cada vehículo contado")
    ap.add_argument("--db", default="conteo.db")
    ap.add_argument("--capturas", default="", help="carpeta para guardar recortes con patente leída")
    ap.add_argument("--grabar", default="", help="guardar el video anotado en este archivo .mp4")
    ap.add_argument("--modelo", default="/opt/yolov5/model/yolov5.nb")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for n in ("open_image_models", "fast_alpr", "fast_plate_ocr"):
        logging.getLogger(n).setLevel(logging.WARNING)

    fuente = int(a.fuente) if a.fuente.isdigit() else a.fuente
    cam = Camara(fuente, a.ancho, a.alto)
    det = DetectorVehiculos(a.modelo, conf=a.conf)
    o, pos, sentido = a.linea.split(":")
    linea = Linea(o, float(pos), sentido)
    reg = RegistroConteo(a.db)
    lector = None
    if a.patentes:
        lector = LectorPatentes(reg, a.capturas)
        lector.start()
    seg = Seguidor()
    entran, salen = reg.totales_hoy()
    sesion = {"ENTRA": 0, "SALE": 0}
    log.info("Iniciado. Fuente=%s línea=%s db=%s (hoy: %d entran, %d salen)", a.fuente, a.linea, a.db, entran, salen)

    VENTANA = "Conteo de vehiculos"
    boton = {"caja": (0, 0, 0, 0), "cerrar": False}
    if not a.headless:
        cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO | cv2.WINDOW_GUI_NORMAL)
        cv2.resizeWindow(VENTANA, 1280, 720)
        cv2.moveWindow(VENTANA, 0, 0)

        def click(ev, x, y, *_):
            x1, y1, x2, y2 = boton["caja"]
            if ev == cv2.EVENT_LBUTTONDOWN and x1 <= x <= x2 and y1 <= y <= y2:
                boton["cerrar"] = True
        cv2.setMouseCallback(VENTANA, click)
    grabador = None

    def terminar(v):
        if lector and v.contado and v.recorte is not None:
            lector.enviar(v.contado, v.recorte)

    ultimo_n, t_fps, n_fps, fps = -1, time.time(), 0, 0.0
    try:
        while True:
            cuadro, n = cam.leer()
            if cam.fin and cuadro is None:
                break
            if cuadro is None or n == ultimo_n:
                time.sleep(0.003)
                continue
            ultimo_n = n
            h, w = cuadro.shape[:2]
            t = time.time()
            dets = det.detectar(cuadro)
            for v in seg.actualizar(dets, t):
                terminar(v)

            for v in seg.vehiculos:
                if v.t_ult != t:
                    continue
                lado = linea.lado(v.centro, w, h)
                if v.lado_ini is None:
                    v.lado_ini = linea.lado(v.puntos[0], w, h)
                if v.contado is None and lado != v.lado_ini and v.visto >= a.min_cuadros:
                    d = linea.direccion(v.lado_ini, lado)
                    v.contado = reg.contar(v, d)
                    sesion[d] += 1
                    if d == "ENTRA":
                        entran += 1
                    else:
                        salen += 1
                    log.info("%-5s %-6s #%d  (hoy: %d entran, %d salen)", d, v.clase, v.id, entran, salen)
                if lector:  # guardar el recorte más grande que no toque los bordes
                    x1, y1, x2, y2 = map(int, v.caja)
                    area = (x2 - x1) * (y2 - y1)
                    if area > v.area_rec and x1 > 2 and y1 > 2 and x2 < w - 2 and y2 < h - 2:
                        v.recorte, v.area_rec = cuadro[y1:y2, x1:x2].copy(), area

            n_fps += 1
            if time.time() - t_fps >= 2:
                fps, n_fps, t_fps = n_fps / (time.time() - t_fps), 0, time.time()

            if not a.headless or a.grabar:
                vis = cuadro
                linea.dibujar(vis)
                _flechas(vis, linea)
                for v in seg.vehiculos:
                    x1, y1, x2, y2 = map(int, v.caja)
                    color = (0, 255, 0) if v.contado else (255, 200, 0)
                    cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(vis, f"#{v.id} {v.clase}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                    pts = np.array(v.puntos, np.int32)
                    if len(pts) > 1:
                        cv2.polylines(vis, [pts], False, color, 2)
                cv2.rectangle(vis, (0, 0), (430, 110), (0, 0, 0), -1)
                cv2.putText(vis, f"ENTRAN: {entran}", (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
                cv2.putText(vis, f"SALEN:  {salen}", (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 140, 255), 2)
                cv2.putText(vis, f"balance {entran - salen:+d}   {fps:.1f} FPS", (10, 100),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                if a.grabar:
                    if grabador is None:
                        grabador = cv2.VideoWriter(a.grabar, cv2.VideoWriter_fourcc(*"mp4v"),
                                                   cam.fps_fuente if cam.es_archivo else 15, (w, h))
                    grabador.write(vis)
                if not a.headless:
                    bx2 = w - 10
                    boton["caja"] = (bx2 - 150, 10, bx2, 60)
                    cv2.rectangle(vis, boton["caja"][:2], boton["caja"][2:], (0, 0, 200), -1)
                    cv2.putText(vis, "CERRAR", (bx2 - 135, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
                    cv2.imshow(VENTANA, vis)
                    k = cv2.waitKey(1) & 0xFF
                    if boton["cerrar"] or k in (ord("q"), 27) or cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
                        break
    except KeyboardInterrupt:
        pass
    finally:
        for v in seg.vehiculos:
            terminar(v)
        if lector:
            t0 = time.time()
            while not lector.cola.empty() and time.time() - t0 < 10:
                time.sleep(0.2)
        cam.cerrar()
        if grabador:
            grabador.release()
        if not a.headless:
            cv2.destroyAllWindows()
        log.info("Terminado. Esta sesión: %d entran, %d salen. Hoy: %d entran, %d salen.",
                 sesion["ENTRA"], sesion["SALE"], entran, salen)


def _flechas(img, linea):
    """Rotula a qué lado de la línea está ENTRA."""
    h, w = img.shape[:2]
    if linea.o == "v":
        x = int(linea.pos * w)
        d = 1 if linea.sentido == "derecha" else -1
        y = h - 30
        cv2.arrowedLine(img, (x - 60 * d, y), (x + 60 * d, y), (0, 255, 0), 3, tipLength=0.3)
        cv2.putText(img, "ENTRA", (x - 30, y - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    else:
        y = int(linea.pos * h)
        d = 1 if linea.sentido == "abajo" else -1
        x = w - 60
        cv2.arrowedLine(img, (x, y - 50 * d), (x, y + 50 * d), (0, 255, 0), 3, tipLength=0.3)
        cv2.putText(img, "ENTRA", (x - 90, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)


if __name__ == "__main__":
    import os
    main()
    logging.shutdown()
    os._exit(0)  # evita el cierre abrupto de hilos de ONNX Runtime/NPU al salir
