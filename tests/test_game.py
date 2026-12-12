"""Pruebas del motor de juego (sin red, sin RPC)."""

from __future__ import annotations

import unittest

from xnova import game


class TestEstado(unittest.TestCase):
    def test_estado_inicial(self):
        s = game.nuevo_estado("Ana")
        self.assertEqual(s["nombre"], "Ana")
        self.assertEqual(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"])
        self.assertIsNone(s["cola_edificio"])
        self.assertEqual(s["naves"]["carguero"], 0)
        self.assertEqual(sum(s["edificios"].values()), 0)

    def test_costes_crecen_exponencial(self):
        c0 = game.coste_edificio("mina_metal", 0)
        c5 = game.coste_edificio("mina_metal", 5)
        self.assertEqual(c0, {"metal": 60, "cristal": 15, "deuterio": 0})
        self.assertGreater(c5["metal"], c0["metal"] * 7)

    def test_capacidad_almacen(self):
        self.assertEqual(game.capacidad("metal", 0), 10000)
        self.assertEqual(game.capacidad("metal", 1), 25000)


class TestProduccion(unittest.TestCase):
    def test_produce_sin_edificios(self):
        s = game.nuevo_estado()
        t0 = s["tick"]
        game.settle(s, t0 + 3600)
        self.assertEqual(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"])

    def test_produce_con_minas(self):
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 5
        s["edificios"]["planta_solar"] = 5
        t0 = s["tick"]
        game.settle(s, t0 + 3600)
        # producción horaria de una mina de metal nv5: 30*5*1.1^5 ≈ 241
        self.assertGreater(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"] + 200)

    def test_energia_limita_produccion(self):
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 10  # consume mucha energía
        s["edificios"]["planta_solar"] = 0  # nada de energía
        en = game.energia_actual(s)
        self.assertEqual(en["producida"], 0)
        self.assertGreater(en["usada"], 0)
        self.assertEqual(en["factor"], 0.0)

    def test_recursos_no_superan_almacen(self):
        s = game.nuevo_estado()
        s["recursos"]["metal"] = 9999
        t0 = s["tick"]
        game.settle(s, t0 + 3600 * 24 * 30)  # un mes
        self.assertLessEqual(s["recursos"]["metal"], game.capacidad("metal", 0))


class TestConstruccion(unittest.TestCase):
    def test_construir_ok(self):
        s = game.nuevo_estado()
        ok, msg = game.accion_construir(s, "mina_metal", now=1000)
        self.assertTrue(ok, msg)
        self.assertIsNotNone(s["cola_edificio"])
        self.assertEqual(s["cola_edificio"]["nivel"], 1)
        # paga al iniciar
        self.assertLess(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"])

    def test_construir_sin_recursos(self):
        s = game.nuevo_estado()
        s["recursos"]["metal"] = 0
        ok, msg = game.accion_construir(s, "centro_investigacion", now=1000)
        self.assertFalse(ok)
        self.assertIn("insuficientes", msg)

    def test_construir_ocupa_la_cola(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        ok, msg = game.accion_construir(s, "mina_crystal", now=1000)
        self.assertFalse(ok)
        self.assertIn("construcción", msg.lower())

    def test_requisitos(self):
        s = game.nuevo_estado()
        ok, msg = game.accion_construir(s, "sintr_deuterio", now=1000)
        self.assertFalse(ok)
        self.assertIn("Requiere", msg)
        s["edificios"]["mina_crystal"] = 2
        ok, _ = game.accion_construir(s, "sintr_deuterio", now=1000)
        self.assertTrue(ok)

    def test_completar_tras_settle(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        fin = s["cola_edificio"]["fin"]
        eventos = game.settle(s, fin)
        self.assertEqual(s["edificios"]["mina_metal"], 1)
        self.assertIsNone(s["cola_edificio"])
        self.assertTrue(any("Edificio completado" in e for e in eventos))

    def test_cancelar_devuelve_75(self):
        s = game.nuevo_estado()
        antes = s["recursos"]["metal"]
        game.accion_construir(s, "mina_metal", now=1000)
        gastado = antes - s["recursos"]["metal"]
        ok, _ = game.accion_cancelar(s, "edificio", now=1001)
        self.assertTrue(ok)
        self.assertAlmostEqual(s["recursos"]["metal"], antes - gastado * 0.25, delta=1)


class TestInvestigacion(unittest.TestCase):
    def test_requiere_laboratorio(self):
        s = game.nuevo_estado()
        ok, msg = game.accion_investigar(s, "tecnologia_energia", now=1000)
        self.assertFalse(ok)
        self.assertIn("Centro de Investigación", msg)

    def test_investigar_ok(self):
        s = game.nuevo_estado()
        s["edificios"]["centro_investigacion"] = 1
        ok, msg = game.accion_investigar(s, "tecnologia_energia", now=1000)
        self.assertTrue(ok, msg)
        self.assertIsNotNone(s["cola_investigacion"])
        fin = s["cola_investigacion"]["fin"]
        game.settle(s, fin)
        self.assertEqual(s["investigaciones"]["tecnologia_energia"], 1)

    def test_tecnoologia_laser_mejora_produccion(self):
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 5
        s["edificios"]["planta_solar"] = 5
        base = game.tasas_produccion(s)["metal"]
        s["investigaciones"]["tecnologia_laser"] = 5
        con_bonus = game.tasas_produccion(s)["metal"]
        self.assertAlmostEqual(con_bonus, base * 1.2, places=3)


class TestNaves(unittest.TestCase):
    def _preparar(self):
        s = game.nuevo_estado()
        s["edificios"]["astillero"] = 2
        s["investigaciones"]["tecnologia_combustion"] = 1
        return s

    def test_construir_nave(self):
        s = self._preparar()
        ok, msg = game.accion_nave(s, "carguero", 2, now=1000)
        self.assertTrue(ok, msg)
        self.assertEqual(len(s["cola_naves"]), 1)
        fin = s["cola_naves"][0]["fin"]
        game.settle(s, fin)
        self.assertEqual(s["naves"]["carguero"], 2)

    def test_cola_secuencial(self):
        s = self._preparar()
        game.accion_nave(s, "carguero", 1, now=1000)
        game.accion_nave(s, "luchador_ligero", 1, now=1000)
        self.assertEqual(len(s["cola_naves"]), 2)
        fin1 = s["cola_naves"][0]["fin"]
        fin2 = s["cola_naves"][1]["fin"]
        self.assertGreaterEqual(fin2, fin1)
        game.settle(s, fin1)
        self.assertEqual(s["naves"]["carguero"], 1)
        self.assertEqual(s["naves"]["luchador_ligero"], 0)

    def test_sin_recursos(self):
        s = self._preparar()
        s["recursos"]["metal"] = 10
        ok, msg = game.accion_nave(s, "carguero", 1, now=1000)
        self.assertFalse(ok)
        self.assertIn("insuficientes", msg)


class TestExpediciones(unittest.TestCase):
    def _con_naves(self):
        s = game.nuevo_estado()
        s["edificios"]["astillero"] = 1
        s["investigaciones"]["tecnologia_combustion"] = 1
        s["naves"]["carguero"] = 5
        s["naves"]["explorador"] = 2
        return s

    def test_lanzar(self):
        s = self._con_naves()
        ok, msg = game.accion_expedicion(s, {"carguero": 3, "explorador": 1}, now=1000)
        self.assertTrue(ok, msg)
        self.assertEqual(s["naves"]["carguero"], 2)
        self.assertEqual(s["naves"]["explorador"], 1)
        self.assertEqual(len(s["flotas"]), 1)

    def test_no_mas_naves_de_las_que_hay(self):
        s = self._con_naves()
        ok, msg = game.accion_expedicion(s, {"carguero": 99}, now=1000)
        self.assertFalse(ok)
        self.assertIn("suficientes", msg)

    def test_regreso_con_botin_y_perdidas(self):
        s = self._con_naves()
        game.accion_expedicion(s, {"carguero": 3, "explorador": 1}, now=1000)
        metal_antes = s["recursos"]["metal"]
        fin = s["flotas"][0]["fin"]
        eventos = game.settle(s, fin)
        # flota de vuelta
        self.assertEqual(len(s["flotas"]), 0)
        # supervivientes: naves = 5 originales - perdidas (0..totales)
        self.assertLessEqual(s["naves"]["carguero"], 5)
        self.assertGreaterEqual(s["naves"]["carguero"], 3 - 3)  # nunca negativo
        # botín recibido (o tope de almacén)
        self.assertGreaterEqual(s["recursos"]["metal"], metal_antes)
        self.assertTrue(any("Expedición" in e for e in eventos))
        self.assertEqual(s["viajes"], 1)
        self.assertIsNotNone(s["ultimo_viaje"])

    def test_botin_respeta_capacidad(self):
        s = self._con_naves()
        s["recursos"]["metal"] = game.capacidad("metal", 0) - 1
        game.accion_expedicion(s, {"carguero": 3}, now=1000)
        fin = s["flotas"][0]["fin"]
        game.settle(s, fin)
        self.assertLessEqual(s["recursos"]["metal"], game.capacidad("metal", 0))


class TestVistaUI(unittest.TestCase):
    def test_estado_para_ui(self):
        s = game.nuevo_estado("Lia")
        s["edificios"]["mina_metal"] = 3
        ui = game.estado_para_ui(s, now=s["tick"] + 10)
        self.assertEqual(ui["tipo"], "estado")
        self.assertEqual(ui["jugador"]["nombre"], "Lia")
        self.assertEqual(len(ui["edificios"]), len(game.EDIFICIOS))
        self.assertEqual(len(ui["investigaciones"]), len(game.TECNOLOGIAS))
        self.assertEqual(len(ui["naves"]), len(game.NAVES))
        # las definiciones incluyen el siguiente coste calculado
        mina = [e for e in ui["edificios"] if e["id"] == "mina_metal"][0]
        self.assertEqual(mina["nivel"], 3)
        self.assertIsNotNone(mina["siguiente"])
        self.assertIn("metal", mina["siguiente"]["coste"])
        self.assertGreater(mina["siguiente"]["tiempo"], 0)
        # serializable a JSON
        import json

        json.dumps(ui)

    def test_resumen_texto(self):
        s = game.nuevo_estado("Lia")
        txt = game.resumen_texto(s)
        self.assertIn("Lia", txt)
        self.assertIn("/restore", txt)


    def test_settle_registra_avisos_de_completado(self):
        """Los eventos de completado deben quedar como avisos (toast en el XDC)."""
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        fin = s["cola_edificio"]["fin"]
        game.settle(s, fin)
        avisos = s.get("avisos", [])
        self.assertTrue(any("Edificio completado" in a for a in avisos), avisos)
        # estado_para_ui los incluye y limpia la cola de avisos
        payload = game.estado_para_ui(s, now=fin)
        self.assertTrue(payload["avisos"])
        self.assertEqual(s["avisos"], [])


if __name__ == "__main__":
    unittest.main()
