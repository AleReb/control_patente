# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
import sys, time, cv2
from fast_alpr import ALPR
img = cv2.imread(sys.argv[1])
for det, ocr in [("yolo-v9-t-384-license-plate-end2end","cct-xs-v1-global-model"),
                 ("yolo-v9-t-256-license-plate-end2end","cct-xs-v1-global-model")]:
    alpr = ALPR(detector_model=det, ocr_model=ocr)
    alpr.predict(img)
    N=20; t=time.perf_counter()
    for _ in range(N): r = alpr.predict(img)
    dt=(time.perf_counter()-t)/N*1000
    print(f"{det} + {ocr}: {dt:.1f} ms/frame ({1000/dt:.1f} FPS)")
    for x in r: print("   ", x.ocr.text if x.ocr else None, x.ocr.confidence if x.ocr else None, round(x.detection.confidence,2))
