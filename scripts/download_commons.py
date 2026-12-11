# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Descarga fotos de patentes chilenas desde Wikimedia Commons (versión de 1280 px).

Uso: python scripts/download_commons.py data/cl_plates
"""
import json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request

TITLES = [
 "Chile 2014 new license plate.jpg", "Patente chilena.jpg",
 "Mercedes-Benz GLA 200 4Matic - Atras.jpg", "Mercedes-Benz GLA 200 4Matic.jpg",
 "Paris Motor Show 2018, Paris (1Y7A1953).jpg",
 *[f"License plate of Chile {i:02d}.jpg" for i in range(1, 11)],
 "Matrícula automovilística Chile 2014 DI*82•41 particular con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 GK•SB*78 particular con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 JC•RX*19 particular con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 UH*29•55 particular con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 FF•XP*87 taxi con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 GV•KX*58 radiotaxi-turismo con FE-Schrift.jpg",
 "Matrícula automovilística Chile 2014 BJH•61 motocicleta con FE-Schrift.jpg",
 "Matrícula automovilística Chile 1985 CC•CC*55 particular.jpg",
 "Matrícula automovilística Chile 1985 XW*78•18 particular.jpg",
 "Matrícula automovilística Chile 1985 DT•RC*78 particular.jpg",
]
UA = {"User-Agent": "alpr-test/1.0 (research script)"}


def nombre_local(titulo):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", titulo)


def get(url):
    for i in range(6):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(10 * (i + 1))
    raise RuntimeError("rate limited: " + url)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    for t in TITLES:
        destino = out / nombre_local(t)
        if destino.exists():
            continue
        time.sleep(3)
        q = urllib.parse.urlencode({"action": "query", "titles": "File:" + t, "prop": "imageinfo",
                                    "iiprop": "url", "iiurlwidth": "1280", "format": "json"})
        pages = json.loads(get("https://commons.wikimedia.org/w/api.php?" + q))["query"]["pages"]
        info = next(iter(pages.values())).get("imageinfo")
        if not info:
            print("NO", t)
            continue
        destino.write_bytes(get(info[0].get("thumburl") or info[0]["url"]))
        print("ok", destino.name)


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
