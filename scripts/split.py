# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
import time, cv2, numpy as np
from fast_alpr import ALPR
img=cv2.imread("test_imgs/sample.png")
a=ALPR(detector_model="yolo-v9-t-384-license-plate-end2end", ocr_model="cct-xs-v1-global-model")
d=a.detector.predict(img); b=d[0].bounding_box
crop=img[b.y1:b.y2,b.x1:b.x2]
for name,f in [("detector",lambda:a.detector.predict(img)),("ocr",lambda:a.ocr.predict(crop))]:
    f(); t=time.perf_counter()
    for _ in range(30): f()
    print(name, round((time.perf_counter()-t)/30*1000,1),"ms")
