"""Pruebas del paquete XDC (formato mini-app de Delta Chat/ArcaneChat)."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from xnova.xdc import LIMITE_XDC, build_xdc, validar_xdc


class TestXdc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ruta = build_xdc(cls.tmp.name)
        cls.zf = zipfile.ZipFile(cls.ruta)
        cls.nombres = set(cls.zf.namelist())

    @classmethod
    def tearDownClass(cls):
        cls.zf.close()
        cls.tmp.cleanup()

    def test_archivos_obligatorios(self):
        self.assertIn("index.html", self.nombres)
        self.assertIn("manifest.toml", self.nombres)
        self.assertIn("icon.png", self.nombres)

    def test_manifest(self):
        manifest = self.zf.read("manifest.toml").decode()
        self.assertIn('name = "XNova Revive"', manifest)
        self.assertIn("source_code_url", manifest)

    def test_tamaño_bajo_limite(self):
        import os

        tam = os.path.getsize(self.ruta)
        self.assertLess(tam, LIMITE_XDC)

    def test_zip_sano(self):
        validar_xdc(self.ruta)  # no debe lanzar
        self.assertIsNone(self.zf.testzip())

    def test_recursos_referenciados_existen(self):
        html = self.zf.read("index.html").decode()
        refs = set(re.findall(r'(?:src|href)="([^"]+)"', html))
        patron = re.compile(r"^[\w./-]+\.(png|jpg|jpeg|js|html|css|toml|svg)$")
        comprobadas = 0
        for ref in refs:
            if ref == "webxdc.js":
                continue  # lo inyecta el mensajero (no va en el .xdc)
            if not patron.match(ref):
                continue  # fragmentos de JS que el regex alcanza a tocar
            comprobadas += 1
            self.assertIn(ref, self.nombres, f"referencia rota: {ref}")
        self.assertGreaterEqual(comprobadas, 5)  # banner, icono, pestañas…

    def test_iconos_del_juego_presentes(self):
        from xnova import game

        for d in list(game.EDIFICIOS.values()) + list(game.TECNOLOGIAS.values()) + list(
            game.NAVES.values()
        ):
            self.assertIn(d["icono"], self.nombres, f"falta {d['icono']}")
        for r in ("metal", "cristal", "deuterio", "energia"):
            self.assertIn(f"img/rec_{r}.png", self.nombres)

    def test_javascript_sintaxis(self):
        if not shutil.which("node"):
            self.skipTest("node no disponible")
        html = self.zf.read("index.html").decode()
        bloques = re.findall(r"<script>(.*?)</script>", html, re.S)
        self.assertTrue(bloques)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False
        ) as fh:
            fh.write(bloques[-1])
            ruta = fh.name
        try:
            res = subprocess.run(
                ["node", "--check", ruta], capture_output=True, text=True
            )
            self.assertEqual(res.returncode, 0, res.stderr)
        finally:
            Path(ruta).unlink(missing_ok=True)

    def test_usa_api_webxdc(self):
        html = self.zf.read("index.html").decode()
        self.assertIn('src="webxdc.js"', html)
        self.assertIn("setUpdateListener", html)
        self.assertIn("sendUpdate", html)
        self.assertIn("setUpdateListener(function", html.replace("\n", " "))


if __name__ == "__main__":
    unittest.main()
