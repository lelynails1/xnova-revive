"""Pruebas de persistencia (SQLite)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xnova import game
from xnova.store import Store


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "xnova.db")
        self.store = Store(self.db)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_crear_y_leer_jugador(self):
        estado = game.nuevo_estado("Ana")
        self.store.crear_jugador(7, "ana@arcanechat.me", "Ana", estado)
        j = self.store.get_jugador(7)
        self.assertIsNotNone(j)
        self.assertEqual(j["nombre"], "Ana")
        self.assertEqual(j["addr"], "ana@arcanechat.me")
        self.assertEqual(j["estado"]["recursos"]["metal"], estado["recursos"]["metal"])

    def test_guardar_estado(self):
        estado = game.nuevo_estado("Ana")
        self.store.crear_jugador(7, "a@b.c", "Ana", estado)
        estado["recursos"]["metal"] = 12345.0
        self.store.guardar_estado(7, estado)
        j = self.store.get_jugador(7)
        self.assertEqual(j["estado"]["recursos"]["metal"], 12345.0)

    def test_jugador_inexistente(self):
        self.assertIsNone(self.store.get_jugador(999))

    def test_instancias_y_serial(self):
        self.store.vincular_instancia(100, 7, serial=0)
        inst = self.store.get_instancia(100)
        self.assertEqual(inst["chat_id"], 7)
        self.assertEqual(inst["ultimo_serial"], 0)
        self.store.guardar_serial(100, 42)
        self.assertEqual(self.store.get_instancia(100)["ultimo_serial"], 42)

    def test_ultima_instancia(self):
        self.store.vincular_instancia(100, 7)
        self.store.vincular_instancia(200, 7)
        inst = self.store.get_ultima_instancia(7)
        self.assertEqual(inst["msg_id"], 200)

    def test_bienvenida_una_sola_vez(self):
        self.assertFalse(self.store.ya_dio_bienvenida(7))
        self.store.marcar_bienvenida(7)
        self.assertTrue(self.store.ya_dio_bienvenida(7))
        # segunda vez no se marca como nueva
        self.store.marcar_bienvenida(7)
        self.assertTrue(self.store.ya_dio_bienvenida(7))

    def test_reinicio_conserva_todo(self):
        estado = game.nuevo_estado("Ana")
        self.store.crear_jugador(7, "a@b.c", "Ana", estado)
        self.store.vincular_instancia(100, 7, serial=5)
        self.store.marcar_bienvenida(7)
        self.store.close()
        # nuevo proceso, misma base de datos
        store2 = Store(self.db)
        self.assertIsNotNone(store2.get_jugador(7))
        self.assertEqual(store2.get_instancia(100)["ultimo_serial"], 5)
        self.assertTrue(store2.ya_dio_bienvenida(7))
        store2.close()
        self.store = Store(self.db)  # para el tearDown


    def test_outbox_actualizaciones(self):
        """El outbox cohesiona por instancia y se limpia al enviarse."""
        clave = (1 << 32) | 42
        self.store.encolar_actualizacion(clave, '{"payload":1}')
        self.store.encolar_actualizacion(clave, '{"payload":2}')
        pend = self.store.pendientes_actualizaciones()
        self.assertEqual(len(pend), 1, "solo debe quedarse el estado más reciente")
        self.assertEqual(pend[0]["payload"], '{"payload":2}')
        # otra instancia no interfiera
        clave2 = (1 << 32) | 43
        self.store.encolar_actualizacion(clave2, '{"payload":3}')
        self.assertEqual(len(self.store.pendientes_actualizaciones()), 2)
        self.store.marcar_actualizacion_enviada(pend[0]["id"])
        restantes = self.store.pendientes_actualizaciones()
        self.assertEqual(len(restantes), 1)
        self.assertEqual(restantes[0]["instclave"], clave2)


if __name__ == "__main__":
    unittest.main()
