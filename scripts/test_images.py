# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Prueba ALPR sobre una carpeta de imágenes: lectura cruda, corregida y tiempos.
Uso: python scripts/test_images.py data/cl_plates [--det yolo-v9-t-384-license-plate-end2end] [--out results/]
"""
import argparse, pathlib, sys, time, cv2
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from fast_alpr import ALPR
from control_patente.chile import corregir, formatear

ap = argparse.ArgumentParser()
ap.add_argument("carpeta"); ap.add_argument("--det", default="yolo-v9-t-384-license-plate-end2end")
ap.add_argument("--ocr", default="cct-xs-v1-global-model"); ap.add_argument("--out", default="results")
a = ap.parse_args()
out = pathlib.Path(a.out); out.mkdir(exist_ok=True)
alpr = ALPR(detector_model=a.det, ocr_model=a.ocr)
tiempos = []
for f in sorted(pathlib.Path(a.carpeta).iterdir()):
    img = cv2.imread(str(f))
    if img is None: continue
    t = time.perf_counter(); res = alpr.predict(img); dt = (time.perf_counter() - t) * 1000
    tiempos.append(dt)
    lecturas = []
    for r in res:
        b = r.detection.bounding_box
        crudo = r.ocr.text if r.ocr else ""
        conf = r.ocr.confidence if r.ocr else 0
        conf = sum(conf) / len(conf) if isinstance(conf, list) else conf
        pat, fmt, cambios = corregir(crudo)
        lecturas.append(f"{crudo:<10} -> {formatear(pat) or '¿?':<10} {fmt or '':<13} ocr={conf:.2f} det={r.detection.confidence:.2f}")
        cv2.rectangle(img, (b.x1, b.y1), (b.x2, b.y2), (0, 255, 0), 2)
        cv2.putText(img, pat or crudo, (b.x1, max(20, b.y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
    cv2.imwrite(str(out / f.name), img)
    print(f"{f.name[:60]:<60} {img.shape[1]}x{img.shape[0]} {dt:6.0f} ms")
    for l in lecturas or ["(sin patente detectada)"]: print("      ", l)
print(f"\nPromedio: {sum(tiempos)/len(tiempos):.0f} ms/imagen en {len(tiempos)} imágenes")
