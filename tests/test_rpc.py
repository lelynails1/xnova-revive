"""Pruebas de la localización de deltachat-rpc-server (paneles con
`pip --prefix .local`, venvs, PATH normal)."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from xnova import rpc


class TestEncontrarRpcServer(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in rpc.VAR_ENTORNO}
        self._path = os.environ.get("PATH", "")
        self._sys_path = list(sys.path)
        # El sys.executable real (venv) sí tiene el binario: lo apartamos para
        # que las pruebas controlen el resultado.
        self._executable = sys.executable
        sys.executable = "/no-existe/python"
        for k in rpc.VAR_ENTORNO:
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.environ["PATH"] = self._path
        sys.path[:] = self._sys_path
        sys.executable = self._executable
        if hasattr(self, "tmp"):
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _fuera_del_path(self):
        """Vacía el PATH para que shutil.which no encuentre nada."""
        os.environ["PATH"] = ""

    def test_variable_de_entorno_tiene_prioridad(self):
        self.tmp = tempfile.mkdtemp()
        binario = Path(self.tmp) / "deltachat-rpc-server"
        binario.write_text("#!/bin/sh\n")
        os.environ["XNOVA_RPC_SERVER"] = str(binario)
        self.assertEqual(rpc.encontrar_rpc_server(), str(binario))

    def test_encuentra_en_prefix_local_simulado(self):
        # Estructura real de un panel: <root>/.local/lib/python3.11/site-packages
        self.tmp = tempfile.mkdtemp()
        self._fuera_del_path()
        sitio = Path(self.tmp) / ".local" / "lib" / "python3.11" / "site-packages"
        sitio.mkdir(parents=True)
        binario = Path(self.tmp) / ".local" / "bin" / "deltachat-rpc-server"
        binario.parent.mkdir(parents=True)
        binario.write_text("#!/bin/sh\n")
        sys.path[:] = [str(sitio)]
        self.assertEqual(rpc.encontrar_rpc_server(), str(binario))

    def test_no_encontrado_devuelve_none(self):
        self.tmp = tempfile.mkdtemp()
        self._fuera_del_path()
        sys.path[:] = [str(Path(self.tmp) / "site-packages")]  # no existe
        self.assertIsNone(rpc.encontrar_rpc_server())

    def test_asegurar_en_path_prepende_directorio(self):
        self.tmp = tempfile.mkdtemp()
        self._fuera_del_path()
        sitio = Path(self.tmp) / ".local" / "lib" / "python3.11" / "site-packages"
        sitio.mkdir(parents=True)
        binario = Path(self.tmp) / ".local" / "bin" / "deltachat-rpc-server"
        binario.parent.mkdir(parents=True)
        binario.write_text("#!/bin/sh\n")
        sys.path[:] = [str(sitio)]
        ruta = rpc.asegurar_en_path()
        self.assertEqual(ruta, str(binario))
        self.assertTrue(os.environ["PATH"].startswith(str(binario.parent)))
        # segunda llamada no duplica
        rpc.asegurar_en_path()
        self.assertEqual(os.environ["PATH"].count(str(binario.parent)), 1)

    def test_sin_binario_no_modifica_path(self):
        self.tmp = tempfile.mkdtemp()
        self._fuera_del_path()
        sys.path[:] = [str(Path(self.tmp) / "site-packages")]  # no existe
        self.assertIsNone(rpc.asegurar_en_path())
        self.assertEqual(os.environ["PATH"], "")


if __name__ == "__main__":
    unittest.main()
