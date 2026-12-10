"""Pruebas de normalización de argv (paneles que lanzan `python bot.py`)."""

import unittest

from xnova.arranque import preparar_argv

HOME = "/home/container/data"


class TestPrepararArgv(unittest.TestCase):
    def test_sin_argumentos_aniade_c_y_serve(self):
        argv = ["bot.py"]
        self.assertEqual(preparar_argv(argv, HOME), ["bot.py", "-c", HOME, "serve"])

    def test_ya_con_serve_no_lo_duplica(self):
        argv = ["bot.py", "serve"]
        self.assertEqual(preparar_argv(argv, HOME), ["bot.py", "-c", HOME, "serve"])

    def test_respeta_c_explicito(self):
        argv = ["bot.py", "-c", "/otra/carpeta", "serve"]
        self.assertEqual(
            preparar_argv(argv, HOME), ["bot.py", "-c", "/otra/carpeta", "serve"]
        )

    def test_respeta_config_dir_con_igual(self):
        argv = ["bot.py", "--config-dir=/otra"]
        self.assertEqual(preparar_argv(argv, HOME), ["bot.py", "--config-dir=/otra", "serve"])

    def test_respeta_otro_subcomando(self):
        argv = ["bot.py", "link"]
        self.assertEqual(preparar_argv(argv, HOME), ["bot.py", "-c", HOME, "link"])

    def test_no_confunde_valores_de_flags_con_subcomando(self):
        argv = ["bot.py", "--logging", "debug"]
        self.assertEqual(
            preparar_argv(argv, HOME), ["bot.py", "-c", HOME, "--logging", "debug", "serve"]
        )


if __name__ == "__main__":
    unittest.main()
