# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Conteo de vehículos que entran y salen de una calle.

Detecta vehículos (auto, moto, bus, camión) con YOLOv5 en la NPU, los sigue entre cuadros y
cuenta cada cruce de una línea virtual según su sentido. Opcionalmente intenta leer la patente
en segundo plano (CPU) sin frenar el conteo.

Ejemplos:
  python -m control_patente.conteo --fuente 0                        # webcam, pantalla completa
  python -m control_patente.conteo --fuente 0 --linea h:0.6:abajo    # línea horizontal

En la ventana: arrastra con el mouse para dibujar la línea; botón INVERTIR (o tecla i) cambia
qué sentido es ENTRA; botón REINICIAR (o tecla r) vuelve el contador a 0 (los datos quedan en la BD). La línea se guarda en --config y se usa también en modo --headless.
  python -m control_patente.conteo --fuente rtsp://... --headless --patentes

Los resultados quedan en --db (SQLite: tablas conteos y reinicios), un CSV por día en --csv y los
recortes con patente en --capturas. Para exportar otro rango: python -m control_patente.exportar.

Chequeo remoto liviano (SSH/PuTTY, sin pantalla): cada --estado-cada segundos deja un resumen y una
miniatura en --estado; se ven con: python -m control_patente.estado --imagen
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
from .estado import CARPETA as CARPETA_ESTADO, EscritorEstado
from .exportar import csv_del_dia
from .vehiculos import CLASES_VEHICULO, DetectorVehiculos
from .linea import LineaConteo
from .video import Camara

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
    def __init__(self, ruta, carpeta_csv=""):
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.lock = threading.Lock()
        self.carpeta_csv = carpeta_csv  # si se da, mantiene al día un CSV por fecha
        self.db.execute("""CREATE TABLE IF NOT EXISTS conteos (
            id INTEGER PRIMARY KEY, ts TEXT NOT NULL, direccion TEXT NOT NULL, clase TEXT,
            vehiculo_id INTEGER, patente TEXT, captura TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_conteos_ts ON conteos(ts)")
        self.db.execute("CREATE TABLE IF NOT EXISTS reinicios (id INTEGER PRIMARY KEY, ts TEXT NOT NULL, motivo TEXT)")
        self.db.commit()
        self.ultima_patente = (None, None)  # (fila, patente) para el resumen remoto

    def contar(self, v, direccion):
        with self.lock:
            cur = self.db.execute("INSERT INTO conteos (ts, direccion, clase, vehiculo_id) VALUES (?,?,?,?)",
                                  (dt.datetime.now().isoformat(timespec="seconds"), direccion, v.clase, v.id))
            self.db.commit()
            self._csv()
            return cur.lastrowid

    def _csv(self, fecha=None):
        if self.carpeta_csv:
            try:
                csv_del_dia(self.db, self.carpeta_csv, fecha)
            except OSError as e:  # el conteo sigue aunque falle el CSV (p. ej. disco lleno)
                log.warning("No se pudo escribir el CSV: %s", e)

    def poner_patente(self, fila, patente, captura):
        with self.lock:
            self.db.execute("UPDATE conteos SET patente=?, captura=? WHERE id=?", (patente, captura, fila))
            self.ultima_patente = (fila, patente)
            self.db.commit()
            ts = self.db.execute("SELECT ts FROM conteos WHERE id=?", (fila,)).fetchone()
            self._csv(ts[0][:10] if ts else None)

    def marcar_reinicio(self, motivo):
        """Deja constancia en la BD de desde cuándo cuenta el marcador (no borra conteos)."""
        with self.lock:
            self.db.execute("INSERT INTO reinicios (ts, motivo) VALUES (?, ?)",
                            (dt.datetime.now().isoformat(timespec="seconds"), motivo))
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


def monitores():
    """Salidas HDMI/DP conectadas; si cambian hay que volver a ajustar la pantalla completa."""
    drm = pathlib.Path("/sys/class/drm")
    estados = [*drm.glob("card*-HDMI-*/status"), *drm.glob("card*-DP-*/status")]
    return tuple(sorted(e.parent.name for e in estados if e.read_text().strip() == "connected"))


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", default="0", help="índice de webcam (0), URL rtsp:// o archivo de video")
    ap.add_argument("--ancho", type=int, default=1280)
    ap.add_argument("--alto", type=int, default=720)
    ap.add_argument("--headless", action="store_true", help="sin ventana (producción)")
    ap.add_argument("--ventana", action="store_true", help="ventana normal en vez de pantalla completa")
    ap.add_argument("--linea", default=None,
                    help="línea inicial: v:0.5:derecha, h:0.6:abajo o x1,y1,x2,y2[:+|-] (fracciones). "
                         "Si se indica, reemplaza la guardada en --config")
    ap.add_argument("--config", default="config_linea.json", help="archivo donde se guarda la línea")
    ap.add_argument("--conf", type=float, default=0.35, help="confianza mínima del detector de vehículos")
    ap.add_argument("--min-cuadros", type=int, default=3, help="cuadros mínimos de seguimiento para contar")
    ap.add_argument("--patentes", action="store_true", help="intentar leer la patente de cada vehículo contado")
    ap.add_argument("--db", default="conteo.db")
    ap.add_argument("--csv", default="", help="carpeta donde mantener un CSV por día (conteo_AAAA-MM-DD.csv)")
    ap.add_argument("--capturas", default="", help="carpeta para guardar recortes con patente leída")
    ap.add_argument("--grabar", default="", help="guardar el video anotado en este archivo .mp4")
    ap.add_argument("--estado", default=CARPETA_ESTADO,
                    help="carpeta del resumen para chequeo remoto ('' = no escribir)")
    ap.add_argument("--estado-cada", type=float, default=5.0, help="segundos entre resúmenes")
    ap.add_argument("--modelo", default="/opt/yolov5/model/yolov5.nb")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for n in ("open_image_models", "fast_alpr", "fast_plate_ocr"):
        logging.getLogger(n).setLevel(logging.WARNING)

    fuente = int(a.fuente) if a.fuente.isdigit() else a.fuente
    cam = Camara(fuente, a.ancho, a.alto)
    det = DetectorVehiculos(a.modelo, conf=a.conf)
    linea = LineaConteo.desde_texto(a.linea) if a.linea else LineaConteo.cargar(a.config, "v:0.5:derecha")
    reg = RegistroConteo(a.db, a.csv)
    lector = None
    if a.patentes:
        lector = LectorPatentes(reg, a.capturas)
        lector.start()
    seg = Seguidor()
    hoy_e, hoy_s = reg.totales_hoy()
    marcador = {"ENTRA": 0, "SALE": 0, "desde": dt.datetime.now()}  # lo que se muestra; parte en 0
    sesion = {"ENTRA": 0, "SALE": 0}
    reg.marcar_reinicio("inicio")
    estado = EscritorEstado(a.estado, a.estado_cada) if a.estado else None
    ultimo = None  # último vehículo contado, para el resumen remoto
    log.info("Iniciado. Fuente=%s línea=%s->%s sentido=%+d db=%s (antes hoy: %d entran, %d salen)", a.fuente,
             linea.p1, linea.p2, linea.sentido, a.db, hoy_e, hoy_s)

    VENTANA = "Conteo de vehiculos"
    ui = {"botones": {}, "cerrar": False, "arrastre": None, "cambio": False, "tam": (1, 1), "reiniciar": False,
          "monitores": None, "t_pantalla": 0.0}
    if not a.headless:
        cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO | cv2.WINDOW_GUI_NORMAL)
        cv2.resizeWindow(VENTANA, 1280, 720)
        cv2.moveWindow(VENTANA, 0, 0)

        def en_boton(x, y):
            for nombre, (x1, y1, x2, y2) in ui["botones"].items():
                if x1 <= x <= x2 and y1 <= y <= y2:
                    return nombre
            return None

        def mouse(ev, x, y, *_):
            w, h = ui["tam"]
            if ev == cv2.EVENT_LBUTTONDOWN:
                b = en_boton(x, y)
                if b == "CERRAR":
                    ui["cerrar"] = True
                elif b == "REINICIAR":
                    ui["reiniciar"] = True
                elif b == "INVERTIR":
                    linea.invertir()
                    ui["cambio"] = True
                else:
                    ui["arrastre"] = [(x, y), (x, y)]
            elif ev == cv2.EVENT_MOUSEMOVE and ui["arrastre"]:
                ui["arrastre"][1] = (x, y)
            elif ev == cv2.EVENT_LBUTTONUP and ui["arrastre"]:
                (x1, y1), (x2, y2) = ui["arrastre"]
                ui["arrastre"] = None
                if np.hypot(x2 - x1, y2 - y1) > 30:  # ignorar clics sueltos
                    linea.p1, linea.p2 = (x1 / w, y1 / h), (x2 / w, y2 / h)
                    ui["cambio"] = True
        cv2.setMouseCallback(VENTANA, mouse)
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
            ui["tam"] = (w, h)
            t = time.time()
            if ui["reiniciar"]:
                ui["reiniciar"] = False
                marcador.update(ENTRA=0, SALE=0, desde=dt.datetime.now())
                for v in seg.vehiculos:  # los que ya están en pantalla no se cuentan de nuevo
                    v.lado_ini = linea.lado(v.centro, w, h)
                reg.marcar_reinicio("boton")
                log.info("Contador reiniciado")
            if ui["cambio"]:
                ui["cambio"] = False
                linea.guardar(a.config)
                for v in seg.vehiculos:  # reiniciar el lado de referencia para no contar por el cambio de línea
                    v.lado_ini = linea.lado(v.centro, w, h)
                log.info("Línea actualizada: %s -> %s, ENTRA hacia lado %+d (guardada en %s)",
                         tuple(round(c, 3) for c in linea.p1), tuple(round(c, 3) for c in linea.p2),
                         linea.sentido, a.config)
            dets = det.detectar(cuadro)
            for v in seg.actualizar(dets, t):
                terminar(v)

            for v in seg.vehiculos:
                if v.t_ult != t:
                    continue
                lado = linea.lado(v.centro, w, h)
                if v.lado_ini is None:
                    v.lado_ini = linea.lado(v.puntos[0], w, h)
                if v.contado is None and lado != v.lado_ini and v.visto >= a.min_cuadros \
                        and linea.dentro_del_tramo(v.centro, w, h):
                    d = linea.direccion(v.lado_ini, lado)
                    v.contado = reg.contar(v, d)
                    sesion[d] += 1
                    marcador[d] += 1
                    ultimo = {"fila": v.contado, "dir": d, "clase": v.clase, "hora": f"{dt.datetime.now():%H:%M:%S}"}
                    log.info("%-5s %-6s #%d  (marcador: %d entran, %d salen)", d, v.clase, v.id,
                             marcador["ENTRA"], marcador["SALE"])
                if lector:  # guardar el recorte más grande que no toque los bordes
                    x1, y1, x2, y2 = map(int, v.caja)
                    area = (x2 - x1) * (y2 - y1)
                    if area > v.area_rec and x1 > 2 and y1 > 2 and x2 < w - 2 and y2 < h - 2:
                        v.recorte, v.area_rec = cuadro[y1:y2, x1:x2].copy(), area

            n_fps += 1
            if time.time() - t_fps >= 2:
                fps, n_fps, t_fps = n_fps / (time.time() - t_fps), 0, time.time()

            toca_estado = estado is not None and estado.toca()
            if not a.headless or a.grabar or toca_estado:
                vis = cuadro
                linea.dibujar(vis)
                if ui["arrastre"]:
                    cv2.line(vis, ui["arrastre"][0], ui["arrastre"][1], (255, 255, 255), 2, cv2.LINE_AA)
                for v in seg.vehiculos:
                    x1, y1, x2, y2 = map(int, v.caja)
                    color = (0, 255, 0) if v.contado else (255, 200, 0)
                    cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(vis, f"#{v.id} {v.clase}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                    pts = np.array(v.puntos, np.int32)
                    if len(pts) > 1:
                        cv2.polylines(vis, [pts], False, color, 2)
                me, ms = marcador["ENTRA"], marcador["SALE"]
                cv2.rectangle(vis, (0, 0), (430, 130), (0, 0, 0), -1)
                cv2.putText(vis, f"ENTRAN: {me}", (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
                cv2.putText(vis, f"SALEN:  {ms}", (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 140, 255), 2)
                cv2.putText(vis, f"balance {me - ms:+d}   {fps:.1f} FPS", (10, 98),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                cv2.putText(vis, f"desde {marcador['desde']:%H:%M:%S}", (10, 120),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
                if toca_estado:
                    if ultimo and reg.ultima_patente[0] == ultimo["fila"]:
                        ultimo["patente"] = reg.ultima_patente[1]
                    try:
                        estado.escribir({"entra": me, "sale": ms, "fps": round(fps, 1),
                                         "desde": f"{marcador['desde']:%H:%M:%S}", "ultimo": ultimo}, vis)
                    except OSError as e:
                        log.warning("No se pudo escribir el estado remoto: %s", e)
                        estado.t_ult = time.time()
                if a.grabar:
                    if grabador is None:
                        grabador = cv2.VideoWriter(a.grabar, cv2.VideoWriter_fourcc(*"mp4v"),
                                                   cam.fps_fuente if cam.es_archivo else 15, (w, h))
                    grabador.write(vis)
                if not a.headless:
                    x = w - 10
                    for nombre, color in (("CERRAR", (0, 0, 200)), ("INVERTIR", (150, 90, 0)), ("REINICIAR", (0, 120, 0))):
                        ancho = 30 + 20 * len(nombre)
                        ui["botones"][nombre] = (x - ancho, 10, x, 60)
                        cv2.rectangle(vis, (x - ancho, 10), (x, 60), color, -1)
                        cv2.putText(vis, nombre, (x - ancho + 15, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
                        x -= ancho + 10
                    cv2.putText(vis, "Arrastra con el mouse para dibujar la linea de conteo", (10, h - 12),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                    cv2.imshow(VENTANA, vis)
                    if not a.ventana and time.time() - ui["t_pantalla"] >= 2:
                        # pantalla completa siempre; se vuelve a aplicar si se conecta o desconecta un monitor
                        ui["t_pantalla"] = time.time()
                        mon = monitores()
                        if mon != ui["monitores"]:
                            ui["monitores"] = mon
                            cv2.setWindowProperty(VENTANA, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_NORMAL)
                            cv2.waitKey(1)
                            cv2.setWindowProperty(VENTANA, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
                            log.info("Pantalla completa (monitores: %s)", ", ".join(mon) or "solo LCD 3,5\"")
                    k = cv2.waitKey(1) & 0xFF
                    if k == ord("r"):
                        ui["reiniciar"] = True
                    if k == ord("i"):
                        linea.invertir()
                        ui["cambio"] = True
                    try:
                        cerrada = cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1
                    except cv2.error:  # la ventana ya fue destruida (cerrada con la X)
                        cerrada = True
                    if ui["cerrar"] or k in (ord("q"), 27) or cerrada:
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
        log.info("Terminado. Esta sesión: %d entran, %d salen.", sesion["ENTRA"], sesion["SALE"])


if __name__ == "__main__":
    import os
    main()
    logging.shutdown()
    os._exit(0)  # evita el cierre abrupto de hilos de ONNX Runtime/NPU al salir
