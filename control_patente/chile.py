# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Validación y corrección de patentes chilenas.

Formatos:
  - Autos actuales (2007+): LLLL·NN   solo consonantes BCDFGHJKLPRSTVWXYZ
  - Autos antiguos:         LL·NNNN
  - Motos actuales:         LLL·NN
  - Motos antiguas:         LL·NNN
"""
import re

CONSONANTES = "BCDFGHJKLPRSTVWXYZ"
LETRAS = "ABCDEFGHIJKLMNOPRSTUVWXYZ"

FORMATOS = [  # (nombre, patrón de tipos, alfabeto de letras)
    ("auto_nuevo", "LLLLNN", CONSONANTES),
    ("auto_antiguo", "LLNNNN", LETRAS),
    ("moto_nueva", "LLLNN", CONSONANTES),
    ("moto_antigua", "LLNNN", LETRAS),
]

# Confusiones típicas del OCR
A_NUMERO = {"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "J": "1", "T": "1",
            "Z": "2", "E": "3", "A": "4", "S": "5", "G": "6", "B": "8", "R": "8"}
A_LETRA = {"0": "D", "1": "L", "2": "Z", "3": "B", "4": "A", "5": "S", "6": "G", "7": "T", "8": "B",
           "O": "D", "Q": "D", "A": "R", "E": "F", "I": "L", "U": "V", "M": "H", "N": "H"}


def limpiar(texto: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (texto or "").upper())


def _ajustar(texto, patron, alfabeto):
    out, cambios = [], 0
    for c, tipo in zip(texto, patron):
        if tipo == "N":
            if not c.isdigit():
                c2 = A_NUMERO.get(c)
                if c2 is None:
                    return None, 99
                c, cambios = c2, cambios + 1
        else:
            if c not in alfabeto:
                c2 = A_LETRA.get(c)
                if c2 is None or c2 not in alfabeto:
                    return None, 99
                c, cambios = c2, cambios + 1
        out.append(c)
    return "".join(out), cambios


def corregir(texto: str):
    """Devuelve (patente, formato, n_cambios) o (None, None, None) si no calza con ningún formato."""
    t = limpiar(texto)
    mejor = (None, None, 99)
    for nombre, patron, alfabeto in FORMATOS:
        if len(t) != len(patron):
            continue
        p, c = _ajustar(t, patron, alfabeto)
        if p and c < mejor[2]:
            mejor = (p, nombre, c)
    return mejor if mejor[0] else (None, None, None)


def formatear(p: str) -> str:
    """BBBB10 -> BB·BB·10 ; AB1234 -> AB·12·34"""
    if not p:
        return ""
    if len(p) == 6:
        return f"{p[:2]}·{p[2:4]}·{p[4:]}"
    return f"{p[:-2]}·{p[-2:]}" if p[2].isalpha() else f"{p[:2]}·{p[2:]}"
