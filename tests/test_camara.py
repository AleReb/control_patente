# SPDX-License-Identifier: GPL-3.0-only
import unittest
from unittest.mock import Mock, patch

import cv2

from control_patente.video import Camara, tecla_ventana


class PruebaCamara(unittest.TestCase):
    def setUp(self):
        self.cam = Camara.__new__(Camara)
        self.cam.fin = False

    def test_cerrar_sin_primer_cuadro(self):
        self.cam.leer = Mock(return_value=(None, 0))
        self.assertEqual(list(self.cam.cuadros(lambda: True)), [])

    def test_corte_temporal_sin_repetir_cuadro(self):
        self.cam.leer = Mock(side_effect=[("a", 1), ("a", 1), ("b", 2), ("b", 2)])
        atender = Mock(side_effect=[False, True])
        self.assertEqual(list(self.cam.cuadros(atender)), ["a", "b"])

    def test_corte_permanente(self):
        self.cam.leer = Mock(return_value=("a", 1))
        cuadros = self.cam.cuadros(lambda: False, limite=0)
        self.assertEqual(next(cuadros), "a")
        with self.assertRaisesRegex(SystemExit, "Sin cuadros"):
            next(cuadros)

    def test_cierre_qt(self):
        with patch.object(cv2, "waitKey", return_value=-1), \
                patch.object(cv2, "getWindowProperty", side_effect=cv2.error()):
            self.assertEqual(tecla_ventana("prueba"), 27)
