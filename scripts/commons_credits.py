# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Genera data/cl_plates/CREDITS.md con autor y licencia de cada foto (Wikimedia Commons)."""
import json, re, sys, time, urllib.parse, urllib.request, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from download_commons import TITLES  # noqa  (importa solo la lista; la descarga se salta si ya existen)
UA = {"User-Agent": "alpr-test/1.0 (research script)"}
strip = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()
rows = []
for i in range(0, len(TITLES), 10):
    q = urllib.parse.urlencode({"action": "query", "titles": "|".join("File:" + t for t in TITLES[i:i+10]),
        "prop": "imageinfo", "iiprop": "extmetadata|url", "format": "json"})
    data = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://commons.wikimedia.org/w/api.php?" + q, headers=UA), timeout=60).read())
    for p in data["query"]["pages"].values():
        m = p["imageinfo"][0]["extmetadata"]; g = lambda k: strip(m.get(k, {}).get("value"))
        t = p["title"][5:]
        rows.append((re.sub(r"[^A-Za-z0-9._-]+", "_", t), g("Artist"), g("LicenseShortName"),
                     g("LicenseUrl"), p["imageinfo"][0]["descriptionurl"]))
    time.sleep(2)
out = ["# Créditos de las imágenes de prueba", "",
       "Fotos obtenidas de Wikimedia Commons, redimensionadas a 1280 px de ancho. **No están cubiertas por la licencia del proyecto**: cada una conserva su licencia original indicada abajo.", "",
       "| Archivo | Autor | Licencia | Fuente |", "|---|---|---|---|"]
for f, a, l, u, d in sorted(rows):
    out.append(f"| `{f}` | {a or '—'} | [{l}]({u}) | [Commons]({d}) |" if u else f"| `{f}` | {a or '—'} | {l} | [Commons]({d}) |")
pathlib.Path(sys.argv[1]).write_text("\n".join(out) + "\n"); print("\n".join(out))
