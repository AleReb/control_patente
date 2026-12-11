# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Detector de vehículos YOLOv5s (COCO) en la NPU del A733."""
import cv2
import numpy as np

from .npu import RedNPU

CLASES_VEHICULO = {2: "auto", 3: "moto", 5: "bus", 7: "camion"}
ANCLAS = [[(10, 13), (16, 30), (33, 23)], [(30, 61), (62, 45), (59, 119)], [(116, 90), (156, 198), (373, 326)]]
PASOS = [8, 16, 32]


def _sig(x):
    return 1 / (1 + np.exp(-x))


class DetectorVehiculos:
    def __init__(self, modelo="/opt/yolov5/model/yolov5.nb", conf=0.35, nms=0.45, clases=CLASES_VEHICULO):
        self.red = RedNPU(modelo)
        self.lado = self.red.entradas[0].dims[0]
        self.conf, self.nms, self.clases = conf, nms, clases
        self._grillas = {}

    def _grilla(self, ny, nx):
        if (ny, nx) not in self._grillas:
            yv, xv = np.meshgrid(np.arange(ny), np.arange(nx), indexing="ij")
            self._grillas[(ny, nx)] = np.stack((xv, yv), -1).reshape(1, ny, nx, 2).astype(np.float32)
        return self._grillas[(ny, nx)]

    def detectar(self, bgr):
        """Devuelve lista de (x1, y1, x2, y2, conf, clase_id) en coordenadas de la imagen original."""
        h, w = bgr.shape[:2]
        s = self.lado
        rgb = cv2.cvtColor(cv2.resize(bgr, (s, s)), cv2.COLOR_BGR2RGB)
        salidas = self.red.ejecutar(rgb.transpose(2, 0, 1))  # NCHW uint8
        cajas, confs, ids = [], [], []
        for out, anclas, paso in zip(salidas, ANCLAS, PASOS):
            p = out[0]  # (3, ny, nx, 85)
            obj = _sig(p[..., 4])
            m = obj > self.conf * 0.5
            if not m.any():
                continue
            ny, nx = p.shape[1:3]
            g = np.broadcast_to(self._grilla(ny, nx), (3, ny, nx, 2))[m]
            a = np.broadcast_to(np.array(anclas, np.float32).reshape(3, 1, 1, 2), (3, ny, nx, 2))[m]
            sel = _sig(p[m])
            xy = (sel[:, :2] * 2 - 0.5 + g) * paso
            wh = (sel[:, 2:4] * 2) ** 2 * a
            cls = sel[:, 5:] * sel[:, 4:5]
            cid = cls.argmax(1)
            cf = cls[np.arange(len(cid)), cid]
            k = (cf > self.conf) & np.isin(cid, list(self.clases))
            if not k.any():
                continue
            xy, wh, cf, cid = xy[k], wh[k], cf[k], cid[k]
            x1y1 = xy - wh / 2
            cajas += np.concatenate([x1y1, wh], 1).tolist(); confs += cf.tolist(); ids += cid.tolist()
        if not cajas:
            return []
        idx = cv2.dnn.NMSBoxesBatched(cajas, confs, ids, self.conf, self.nms)
        sx, sy = w / s, h / s
        res = []
        for i in np.array(idx).flatten():
            x, y, bw, bh = cajas[i]
            res.append((max(0, x * sx), max(0, y * sy), min(w, (x + bw) * sx), min(h, (y + bh) * sy), confs[i], ids[i]))
        return res
