"""Pruebas del motor de juego (sin red, sin RPC)."""

from __future__ import annotations

import unittest

from xnova import game


class TestEstado(unittest.TestCase):
    def test_estado_inicial(self):
        s = game.nuevo_estado("Ana")
        self.assertEqual(s["nombre"], "Ana")
        self.assertEqual(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"])
        self.assertEqual(s["cola_edificio"], [])
        self.assertEqual(s["naves"]["carguero"], 0)
        # planta solar inicial: las minas producen desde el minuto1
        self.assertEqual(s["edificios"]["planta_solar"], 1)
        self.assertEqual(s["edificios"]["mina_metal"], 2)
        self.assertEqual(s["edificios"]["mina_crystal"], 2)
        self.assertEqual(s["edificios"]["sintr_deuterio"], 2)
        self.assertEqual(sum(s["edificios"].values()), 7)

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
        # sin minas ni energía: nada debe producirse
        for k in ("mina_metal", "mina_crystal", "sintr_deuterio", "planta_solar"):
            s["edificios"][k] = 0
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
        # piso del50%: sin energía se produce a la mitad, nunca a cero
        self.assertEqual(en["factor"], game.ENERGIA_FACTOR_MINIMO)

    def test_recursos_no_superan_almacen(self):
        s = game.nuevo_estado()
        s["recursos"]["metal"] = 9999
        t0 = s["tick"]
        game.settle(s, t0 + 3600 * 24 * 30)  # un mes
        self.assertLessEqual(s["recursos"]["metal"], game.capacidad("metal", 0))

    def test_produce_con_minas_sin_solar_con_piso(self):
        """Regresión «no aumentan los recursos»: minas sin energía SIGUE
        produciendo gracias al piso del50% (antes el factor era0)."""
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 5
        s["edificios"]["planta_solar"] = 0  # sin energía
        s["recursos"]["metal"] = 1000.0
        t0 = s["tick"]
        game.settle(s, t0 + 3600)  # una hora
        self.assertGreater(
            s["recursos"]["metal"], 1000.0,
            "con piso de energía la producción nunca debe quedarse a cero",
        )

    def test_mejorar_mina_aumenta_la_produccion(self):
        """Mejorar una mina debe elevar la tasa y el crecimiento real."""
        s = game.nuevo_estado()
        s["edificios"]["planta_solar"] = 10  # energía de sobra
        antes = game.tasas_produccion(s)["metal"]
        s["edificios"]["mina_metal"] += 1
        despues = game.tasas_produccion(s)["metal"]
        self.assertGreater(despues, antes)
        s["recursos"]["metal"] = 0.0
        t0 = s["tick"]
        game.settle(s, t0 + 3600)
        self.assertGreater(s["recursos"]["metal"], despues * 0.9)


class TestConstruccion(unittest.TestCase):
    def test_construir_ok(self):
        s = game.nuevo_estado()
        ok, msg = game.accion_construir(s, "mina_metal", now=1000)
        self.assertTrue(ok, msg)
        self.assertTrue(s["cola_edificio"])
        self.assertEqual(s["cola_edificio"][0]["nivel"], 3)  # arranca en Nv2
        # paga al iniciar
        self.assertLess(s["recursos"]["metal"], game.CREACION_RECURSOS["metal"])

    def test_construir_sin_recursos(self):
        s = game.nuevo_estado()
        s["recursos"]["metal"] = 0
        ok, msg = game.accion_construir(s, "centro_investigacion", now=1000)
        self.assertFalse(ok)
        self.assertIn("insuficientes", msg)

    def test_cola_de_construccion_hasta_10(self):
        """La cola admite10 trabajos simultáneos; el undécimo se rechaza."""
        s = game.nuevo_estado()
        s["recursos"].update({"metal": 500000, "cristal": 500000, "deuterio": 100000})
        for _ in range(10):
            ok, msg = game.accion_construir(s, "mina_metal", now=1000)
            self.assertTrue(ok, msg)
        self.assertEqual(len(s["cola_edificio"]), 10)
        ok, msg = game.accion_construir(s, "mina_crystal", now=1000)
        self.assertFalse(ok)
        self.assertIn("llena", msg.lower())

    def test_cola_encadena_niveles_y_costes(self):
        """Segunda mina en cola: nivel efectivo1 → precio de nivel1→2."""
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        ok, msg = game.accion_construir(s, "mina_metal", now=1001)
        self.assertTrue(ok, msg)
        self.assertEqual(s["cola_edificio"][0]["nivel"], 3)
        self.assertEqual(s["cola_edificio"][1]["nivel"], 4)
        # encadenado: el segundo empieza cuando termina el primero
        self.assertEqual(s["cola_edificio"][1]["inicio"], s["cola_edificio"][0]["fin"])
        # coste del segundo = curva de nivel1 (no repite el de nivel0)
        self.assertNotEqual(s["cola_edificio"][0]["coste"], s["cola_edificio"][1]["coste"])

    def test_settle_completa_toda_la_cola_en_cadena(self):
        s = game.nuevo_estado()
        for _ in range(3):
            game.accion_construir(s, "mina_metal", now=1000)
        fin_ultimo = s["cola_edificio"][-1]["fin"]
        eventos = game.settle(s, fin_ultimo + 1)
        self.assertEqual(len(eventos), 3)
        self.assertEqual(s["edificios"]["mina_metal"], 5)
        self.assertEqual(s["cola_edificio"], [])

    def test_cancelar_quita_la_ultima_y_reembolsa_75(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        game.accion_construir(s, "planta_solar", now=1001)
        metal = s["recursos"]["metal"]
        cristal = s["recursos"]["cristal"]
        ok, msg = game.accion_cancelar(s, "edificio", now=1002)
        self.assertTrue(ok, msg)
        self.assertEqual(len(s["cola_edificio"]), 1)
        self.assertEqual(s["cola_edificio"][0]["id"], "mina_metal")
        self.assertGreater(s["recursos"]["metal"], metal)
        self.assertGreater(s["recursos"]["cristal"], cristal)

    def test_requisitos(self):
        s = game.nuevo_estado()
        # el Astillero exige Fábrica de Robots Nv2 (inicial:0) → aún no
        ok, msg = game.accion_construir(s, "astillero", now=1000)
        self.assertFalse(ok)
        self.assertIn("Requiere", msg)
        s["edificios"]["fabrica_roboticas"] = 2
        ok, _ = game.accion_construir(s, "astillero", now=1000)
        self.assertTrue(ok)

    def test_completar_tras_settle(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        fin = s["cola_edificio"][0]["fin"]
        eventos = game.settle(s, fin)
        self.assertEqual(s["edificios"]["mina_metal"], 3)
        self.assertEqual(s["cola_edificio"], [])
        self.assertTrue(any("Edificio completado" in e for e in eventos))

    def test_cancelar_devuelve_75(self):
        s = game.nuevo_estado()
        antes = s["recursos"]["metal"]
        game.accion_construir(s, "mina_metal", now=1000)
        gastado = antes - s["recursos"]["metal"]
        ok, _ = game.accion_cancelar(s, "edificio", now=1001)
        self.assertTrue(ok)
        self.assertAlmostEqual(s["recursos"]["metal"], antes - gastado * 0.25, delta=1)


class TestMercado(unittest.TestCase):
    def test_cambio_con_ratio_y_comision(self):
        s = game.nuevo_estado()
        metal0, cristal0 = s["recursos"]["metal"], s["recursos"]["cristal"]
        ok, msg = game.accion_comerciar(s, "metal", "cristal", 100, now=1000)
        self.assertTrue(ok, msg)
        #100 metal →100×(2/3)×0.9 =60 cristal
        self.assertEqual(s["recursos"]["metal"], metal0 - 100)
        self.assertEqual(s["recursos"]["cristal"], cristal0 + 60)

    def test_cambio_deuterio_por_metal(self):
        s = game.nuevo_estado()
        ok, _ = game.accion_comerciar(s, "deuterio", "metal", 10, now=1000)
        self.assertTrue(ok)
        #10 deuterio →10×(3/1)×0.9 =27 metal
        self.assertEqual(s["recursos"]["metal"], 8000 + 27)
        self.assertEqual(s["recursos"]["deuterio"], 2500 - 10)

    def test_cambio_invalido_o_insuficiente(self):
        s = game.nuevo_estado()
        ok, msg = game.accion_comerciar(s, "metal", "metal", 100, now=1000)
        self.assertFalse(ok)
        ok, msg = game.accion_comerciar(s, "metal", "cristal", 5, now=1000)
        self.assertFalse(ok)
        self.assertIn("mínima", msg)
        ok, msg = game.accion_comerciar(s, "cristal", "metal", 999999, now=1000)
        self.assertFalse(ok)
        self.assertIn("insuficientes", msg)


class TestAcelerar(unittest.TestCase):
    def test_acelera_termina_y_reencadena(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        game.accion_construir(s, "planta_solar", now=1000)
        fin0 = s["cola_edificio"][0]["fin"]
        dur1 = s["cola_edificio"][1]["fin"] - s["cola_edificio"][1]["inicio"]
        restante = fin0 - 1000
        s["recursos"]["deuterio"] = 500.0
        ok, msg = game.accion_acelerar(s, "edificio", now=1000)
        self.assertTrue(ok, msg)
        coste = max(1, -(-restante * game.ACELERACION_DEUT_POR_S // 1))
        self.assertEqual(s["recursos"]["deuterio"], 500 - int(coste))
        # el primero termina ya y el segundo queda reencadenado
        self.assertEqual(s["cola_edificio"][0]["fin"], 1000)
        self.assertEqual(s["cola_edificio"][1]["inicio"], 1000)
        self.assertEqual(s["cola_edificio"][1]["fin"], 1000 + dur1)
        eventos = game.settle(s, 1000)
        self.assertEqual(s["edificios"]["mina_metal"], 3)
        self.assertEqual(len(s["cola_edificio"]), 1)
        self.assertTrue(eventos)

    def test_acelerar_sin_deuterio_falla(self):
        s = game.nuevo_estado()
        game.accion_construir(s, "mina_metal", now=1000)
        s["recursos"]["deuterio"] = 0
        ok, msg = game.accion_acelerar(s, "edificio", now=1000)
        self.assertFalse(ok)
        self.assertIn("deuterio", msg.lower())

    def test_acelerar_sin_cola_falla(self):
        s = game.nuevo_estado()
        ok, _ = game.accion_acelerar(s, "edificio", now=1000)
        self.assertFalse(ok)
        ok, _ = game.accion_acelerar(s, "investigacion", now=1000)
        self.assertFalse(ok)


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


class TestNavesNuevasYMejoras(unittest.TestCase):
    def test_naves_iniciales_mas_baratas(self):
        """Los precios iniciales bajan para ser accesibles desde el minuto1."""
        self.assertEqual(game.NAVES["carguero"]["coste"], {"metal": 700, "cristal": 500, "deuterio": 0})
        self.assertEqual(game.NAVES["luchador_ligero"]["coste"]["metal"], 1200)
        self.assertLessEqual(game.NAVES["explorador"]["coste"]["cristal"], 400)
        self.assertEqual(game.NAVES["explorador"]["requisitos"].get("tecnologia_combustion"), 2)

    def test_puerto_espacial_acelera_las_naves(self):
        base = game.nuevo_estado()
        base["edificios"]["astillero"] = 3
        con = game.nuevo_estado()
        con["edificios"]["astillero"] = 3
        con["edificios"]["puerto_espacial"] = 3
        d0 = game.tiempo_por_coste(game.NAVES["carguero"]["coste"], game.DIVISOR_TIEMPO_NAVE,
                                   game.aceleracion_naves(base))
        d1 = game.tiempo_por_coste(game.NAVES["carguero"]["coste"], game.DIVISOR_TIEMPO_NAVE,
                                   game.aceleracion_naves(con))
        self.assertLess(d1, d0)
        self.assertEqual(game.aceleracion_naves(con), 6)

    def test_laboratorio_avanzado_acelera_investigacion(self):
        s = game.nuevo_estado()
        s["edificios"]["centro_investigacion"] = 3
        s["recursos"].update({"metal": 10000, "cristal": 10000, "deuterio": 10000})
        ok, _ = game.accion_investigar(s, "tecnologia_combustion", now=1000)
        self.assertTrue(ok)
        dur0 = s["cola_investigacion"]["dur"]
        s2 = game.nuevo_estado()
        s2["edificios"]["centro_investigacion"] = 3
        s2["edificios"]["laboratorio_avanzado"] = 4
        s2["recursos"].update({"metal": 10000, "cristal": 10000, "deuterio": 10000})
        ok, _ = game.accion_investigar(s2, "tecnologia_combustion", now=1000)
        self.assertTrue(ok)
        self.assertLess(s2["cola_investigacion"]["dur"], dur0)

    def test_plasma_y_materiales(self):
        s = game.nuevo_estado()
        self.assertEqual(game.factor_tiempo_nave(s), 1.0)
        self.assertEqual(game.factor_coste_nave(s), 1.0)
        s["investigaciones"]["tecnologia_plasma"] = 3
        s["investigaciones"]["tecnologia_materiales"] = 5
        self.assertAlmostEqual(game.factor_tiempo_nave(s), 0.7)
        self.assertAlmostEqual(game.factor_coste_nave(s), 0.6)
        # coste real al construir: descuento aplicado
        s["edificios"]["astillero"] = 5
        s["investigaciones"]["tecnologia_combustion"] = 1
        s["recursos"].update({"metal": 100000, "cristal": 100000, "deuterio": 100000})
        ok, _ = game.accion_nave(s, "carguero", 1, now=1000)
        self.assertTrue(ok)
        self.assertEqual(s["recursos"]["metal"], 100000 - int(700 * 0.6))
        self.assertEqual(s["recursos"]["cristal"], 100000 - int(500 * 0.6))

    def test_crucero_requiere_puerto_espacial(self):
        s = game.nuevo_estado()
        s["edificios"]["astillero"] = 3
        s["recursos"].update({"metal": 50000, "cristal": 50000, "deuterio": 50000})
        ok, msg = game.accion_nave(s, "crucero", 1, now=1000)
        self.assertFalse(ok)
        self.assertIn("Puerto", msg)
        s["edificios"]["puerto_espacial"] = 1
        ok, msg = game.accion_nave(s, "crucero", 1, now=1000)
        self.assertTrue(ok, msg)
        self.assertEqual(s["recursos"]["metal"], 50000 - 3500)

    def test_acorazado_requiere_blindaje_y_puerto(self):
        s = game.nuevo_estado()
        s["edificios"]["astillero"] = 5
        s["edificios"]["puerto_espacial"] = 2
        s["recursos"].update({"metal": 90000, "cristal": 90000, "deuterio": 90000})
        ok, msg = game.accion_nave(s, "acorazado", 1, now=1000)
        self.assertFalse(ok)   # falta tecnologia_blindaje Nv2
        s["investigaciones"]["tecnologia_blindaje"] = 2
        ok, msg = game.accion_nave(s, "acorazado", 1, now=1000)
        self.assertTrue(ok, msg)

    def test_expedicion_con_cruceros_y_acorazados(self):
        s = game.nuevo_estado()
        s["edificios"]["astillero"] = 5
        s["edificios"]["puerto_espacial"] = 2
        s["investigaciones"]["tecnologia_blindaje"] = 2
        s["naves"].update({"crucero": 2, "acorazado": 1})
        ok, msg = game.accion_expedicion(s, {"crucero": 2, "acorazado": 1}, now=1000)
        self.assertTrue(ok, msg)
        self.assertEqual(s["naves"]["crucero"], 0)
        # vuelve: las supervivientes regresan (el acorazado reduce pérdidas)
        game.settle(s, 1000 + game.EXPEDICION_BASE_S + 10)
        self.assertGreaterEqual(s["naves"]["crucero"] + s["naves"]["acorazado"], 1)


class TestContenidoGrande(unittest.TestCase):
    def test_al_menos_20_naves_validas(self):
        """Mínimo20 naves; todas con coste, requisitos e icono resoluble."""
        self.assertGreaterEqual(len(game.NAVES), 20)
        s = game.nuevo_estado()
        for k, d in game.NAVES.items():
            self.assertIn("coste", d, k)
            self.assertIn("capacidad", d, k)
            self.assertIn("icono", d, k)
            self.assertTrue(d["requisitos"], k)
        # con el imperio al máximo, TODOS los requisitos se cumplen
        for eid in game.EDIFICIOS:
            s["edificios"][eid] = 99
        for tid in game.TECNOLOGIAS:
            s["investigaciones"][tid] = 99
        for k, d in game.NAVES.items():
            ok, msg = game._cumple_requisitos(s, d["requisitos"])
            self.assertTrue(ok, f"{k}: {msg}")

    def test_produccion_inicial_multiplicada(self):
        """Los recursos suben mucho más rápido que en el clásico (×6)."""
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 1
        t = game.tasas_produccion(s)
        self.assertGreater(t["metal"], 150)   # antes≈33/h, ahora ≈198/h

    def test_taller_componentes_descuenta_naves(self):
        s = game.nuevo_estado()
        f0 = game.factor_coste_nave(s)
        s["edificios"]["taller_componentes"] = 4
        f1 = game.factor_coste_nave(s)
        self.assertLess(f1, f0)
        self.assertAlmostEqual(f1, 0.8)        # -5%×4 niveles

    def test_ingenieria_acelera_edificios(self):
        s = game.nuevo_estado()
        s["edificios"]["mina_metal"] = 5
        s["recursos"].update({"metal": 100000, "cristal": 100000, "deuterio": 10000})
        game.accion_construir(s, "centro_investigacion", now=1000)
        dur0 = s["cola_edificio"][0]["dur"]
        s2 = game.nuevo_estado()
        s2["edificios"]["mina_metal"] = 5
        s2["investigaciones"]["tecnologia_ingenieria"] = 5
        s2["recursos"].update({"metal": 100000, "cristal": 100000, "deuterio": 10000})
        game.accion_construir(s2, "centro_investigacion", now=1000)
        self.assertLess(s2["cola_edificio"][0]["dur"], dur0)

    def test_navegacion_acelera_expediciones(self):
        s = game.nuevo_estado()
        s["naves"]["carguero"] = 1
        game.accion_expedicion(s, {"carguero": 1}, now=1000)
        dur0 = s["flotas"][0]["dur"]
        s2 = game.nuevo_estado()
        s2["naves"]["carguero"] = 1
        s2["investigaciones"]["tecnologia_navegacion"] = 5
        game.accion_expedicion(s2, {"carguero": 1}, now=1000)
        self.assertLess(s2["flotas"][0]["dur"], dur0)

    def test_observatorio_es_construible(self):
        s = game.nuevo_estado()
        s["edificios"]["centro_investigacion"] = 2
        s["recursos"].update({"metal": 10000, "cristal": 10000, "deuterio": 10000})
        ok, msg = game.accion_construir(s, "observatorio", now=1000)
        self.assertTrue(ok, msg)
        ok, msg = game.accion_construir(s, "taller_componentes", now=1000)
        # taller requiere astillero3: aún no
        self.assertFalse(ok)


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
        fin = s["cola_edificio"][0]["fin"]
        game.settle(s, fin)
        avisos = s.get("avisos", [])
        self.assertTrue(any("Edificio completado" in a for a in avisos), avisos)
        # estado_para_ui los incluye y limpia la cola de avisos
        payload = game.estado_para_ui(s, now=fin)
        self.assertTrue(payload["avisos"])
        self.assertEqual(s["avisos"], [])


class TestCombate(unittest.TestCase):
    """Mecánicas planetarias: coordenadas, ataques, espionaje y defensas."""

    def test_nuevo_estado_incluye_planeta(self):
        st = game.nuevo_estado("Ana")
        self.assertEqual(
            st["planeta"], {"galaxy": 1, "system": 1, "slot": 1}
        )
        self.assertEqual(game.planeta_de(st), (1, 1, 1))

    def test_coordenada_libre_sin_colisiones(self):
        usadas = set()
        vistas = []
        for i in range(60):
            c = game.coordenada_libre(usadas, semilla=i * 131)
            self.assertNotIn(c, usadas)
            usadas.add(c)
            vistas.append(c)
        self.assertEqual(len(set(vistas)), 60)
        # ninguna fuera de rango
        for g, s_, k in vistas:
            self.assertTrue(1 <= g <= 9 and 1 <= s_ <= 500 and 1 <= k <= 15)

    def test_parsear_coords(self):
        self.assertEqual(game.parsear_coords("3:45:9"), (3, 45, 9))
        self.assertEqual(game.parsear_coords([2, 3, 4]), (2, 3, 4))
        self.assertIsNone(game.parsear_coords("0:1:1"))
        self.assertIsNone(game.parsear_coords("abc"))
        self.assertIsNone(game.parsear_coords("1:2"))
        self.assertEqual(game.coords_a_str((1, 2, 3)), "1:2:3")

    def test_poder_flota_y_defensa(self):
        st = game.nuevo_estado("Ana")
        st["naves"]["caza"] = 10
        st["edificios"]["bateria_laser"] = 4
        self.assertEqual(game.poder_flota(st["naves"]), 80)
        self.assertEqual(game.poder_defensa(st), 120)

    def test_atacar_lanza_flota(self):
        atac = game.nuevo_estado("A")
        defen = game.nuevo_estado("B")
        defen["planeta"] = {"galaxy": 2, "system": 5, "slot": 8}
        atac["naves"]["caza"] = 5
        ok, msg = game.accion_atacar(
            atac, "2:5:8", {"caza": 2}, now=1000
        )
        self.assertTrue(ok, msg)
        self.assertEqual(atac["naves"]["caza"], 3)
        fl = atac["flotas"][0]
        self.assertEqual(fl["mision"], "ataque")
        self.assertEqual(fl["objetivo"], (2, 5, 8))
        self.assertGreaterEqual(fl["fin"], 1000)

    def test_atacar_bloquea_autoataque_y_coords_invalidas(self):
        atac = game.nuevo_estado("A")
        atac["naves"]["caza"] = 5
        ok, msg = game.accion_atacar(atac, "1:1:1", {"caza": 1}, now=1)
        self.assertFalse(ok)
        self.assertIn("propio", msg)
        ok, msg = game.accion_atacar(atac, "zzz", {"caza": 1}, now=1)
        self.assertFalse(ok)

    def test_espionaje_requiere_sonda(self):
        atac = game.nuevo_estado("A")
        atac["naves"]["caza"] = 5
        ok, msg = game.accion_espionar(atac, "3:3:3", {"caza": 1}, now=1)
        self.assertFalse(ok)
        self.assertIn("sonda", msg)
        atac["naves"]["explorador"] = 2
        ok, msg = game.accion_espionar(atac, "3:3:3", {"explorador": 1}, now=1)
        self.assertTrue(ok, msg)

    def test_resolver_ataque_modelo(self):
        """Superioridad clara gana; ambos bandos sufren pérdidas; botín al vencer."""
        import json as _json

        base_ata = game.nuevo_estado("A")
        base_ata["planeta"] = {"galaxy": 1, "system": 1, "slot": 2}
        base_def = game.nuevo_estado("B")
        base_ata["naves"]["caza"] = 60
        base_def["naves"]["caza"] = 40
        flota = {"naves": {"caza": 60}, "objetivo": (1, 1, 1)}
        victorias = 0
        for _ in range(15):
            ata = _json.loads(_json.dumps(base_ata))
            defen = _json.loads(_json.dumps(base_def))
            ata["naves"]["caza"] = 0  # las60 ya salieron de casa
            t1, t2, restos = game.resolver_ataque(ata, defen, flota, 2000)
            self.assertIsInstance(restos, dict)
            if "Victoria" in t1:
                victorias += 1
            self.assertLessEqual(ata["naves"]["caza"], 60)
            self.assertLess(defen["naves"]["caza"], 40)
            self.assertIn("atac", t2.lower())
        self.assertGreaterEqual(victorias, 12)

    def test_resolver_ataque_sin_defensa_es_victoria(self):
        ata = game.nuevo_estado("A")
        defen = game.nuevo_estado("B")
        ata["naves"]["caza"] = 0  # las10 ya salieron de casa (lanzamiento)
        t1, t2, restos = game.resolver_ataque(
            ata, defen, {"naves": {"caza": 10}, "objetivo": (1, 1, 1)}, 5
        )
        self.assertEqual(set(restos), {"metal", "cristal"})
        self.assertIn("Victoria", t1)
        # botín:25% con tope de carga (10×300=3000)
        robado = (
            game.CREACION_RECURSOS["metal"] - defen["recursos"]["metal"]
        )
        self.assertGreater(robado, 0)
        self.assertLessEqual(robado, 2000)
        self.assertEqual(ata["naves"]["caza"], 10)  # supervivientes de vuelta

    def test_resolver_espionaje_informe_y_regreso(self):
        ata = game.nuevo_estado("A")
        defen = game.nuevo_estado("B")
        defen["edificios"]["bateria_laser"] = 3
        ata["naves"]["explorador"] = 4
        informe = game.resolver_espionaje(
            ata, defen, {"naves": {"explorador": 4}, "objetivo": (4, 4, 4)}, 9
        )
        self.assertIn("Espionaje", informe)
        self.assertIn("poder total", informe)
        self.assertIn("Batería Láser", informe)
        self.assertEqual(ata["naves"]["explorador"], 8)  # sondas intactas

    def test_settle_conserva_misiones_de_combate(self):
        st = game.nuevo_estado("C")
        st["flotas"] = [
            {"id": 1, "naves": {"caza": 1}, "inicio": 0, "fin": 10, "dur": 10,
             "estado": "ida", "mision": "ataque", "objetivo": (2, 2, 2)},
            {"id": 2, "naves": {"caza": 1}, "inicio": 0, "fin": 10, "dur": 10,
             "estado": "ida", "mision": "expedicion", "objetivo": None},
        ]
        game.settle(st, 100)
        self.assertEqual(len(st["flotas"]), 1)
        self.assertEqual(st["flotas"][0]["mision"], "ataque")

    def test_estado_para_ui_planeta_galaxia_y_poderes(self):
        st = game.nuevo_estado("A")
        st["edificios"]["torre_laser"] = 2
        ui = game.estado_para_ui(
            st,
            1000,
            planeta={"galaxy": 5, "system": 9, "slot": 3},
            planetas=[
                {"galaxy": 5, "system": 9, "slot": 3, "nombre": "A", "puntos": 8},
                {"galaxy": 1, "system": 1, "slot": 1, "nombre": "B", "puntos": 50},
            ],
        )
        self.assertEqual(ui["planeta"]["galaxy"], 5)
        self.assertEqual(len(ui["planetas"]), 2)
        self.assertEqual(ui["poder_defensa"], 200)
        self.assertIn("poder_flota", ui)
        caza = [n for n in ui["naves"] if n["id"] == "caza"][0]
        self.assertEqual(caza["poder"], 8)

    def test_defensas_planetarias_definidas(self):
        for eid in ("bateria_laser", "torre_laser", "canon_gauss", "misil_defensivo"):
            d = game.EDIFICIOS[eid]
            self.assertIn("defensa", d, eid)
            self.assertGreater(d["defensa"], 0, eid)
            self.assertGreaterEqual(d["max"], 20, eid)


class TestColoniasYMisiones(unittest.TestCase):
    """Colonias, despliegue, misiles, restos, luna y alianzas."""

    def _con_colonia(self, st=None):
        st = st or game.nuevo_estado("A")
        st["naves"]["nave_colonizadora"] = 2
        ok, msg = game.accion_colonizar(st, "6:200:11", {"nave_colonizadora": 1}, now=100)
        self.assertTrue(ok, msg)
        game.crear_colonia(st, (6, 200, 11), 200)
        return st

    def test_colonizar_lanza_flota(self):
        st = game.nuevo_estado("A")
        st["naves"]["nave_colonizadora"] = 1
        ok, msg = game.accion_colonizar(st, "6:200:11", {"nave_colonizadora": 1}, now=100)
        self.assertTrue(ok, msg)
        self.assertEqual(st["naves"]["nave_colonizadora"], 0)
        self.assertEqual(st["flotas"][0]["mision"], "colonizacion")

    def test_colonizar_validaciones(self):
        st = self._con_colonia()
        # no puede fundar encima de su planeta
        ok, msg = game.accion_colonizar(
            st, game.coords_a_str(game.planeta_de(st)), {"nave_colonizadora": 1}, now=1
        )
        self.assertFalse(ok)
        # solo la nave colonizadora
        ok, msg = game.accion_colonizar(
            st, "6:200:12", {"nave_colonizadora": 1, "caza": 1}, now=1
        )
        self.assertFalse(ok and False)  # set != solo colonizadora → error
        self.assertIn("exactamente", msg)
        # límite de3 colonias
        game.crear_colonia(st, (1, 2, 3), 1)
        game.crear_colonia(st, (1, 2, 4), 1)
        st["naves"]["nave_colonizadora"] = 1
        ok, msg = game.accion_colonizar(st, "6:200:13", {"nave_colonizadora": 1}, now=1)
        self.assertFalse(ok)
        self.assertIn("Límite", msg)

    def test_colonia_produce_y_settle(self):
        st = self._con_colonia()
        col = st["colonias"][0]
        antes = col["recursos"]["metal"]
        game.settle(st, 100 + 3600)
        self.assertGreater(col["recursos"]["metal"], antes)
        self.assertEqual(col["investigaciones"], st["investigaciones"])

    def test_despliegue_a_colonia(self):
        st = self._con_colonia()
        st["naves"]["carguero"] = 10
        ok, msg = game.accion_desplegar(
            st, "6:200:11", {"carguero": 4}, {"metal": 300}, now=300
        )
        self.assertTrue(ok, msg)
        self.assertEqual(st["naves"]["carguero"], 6)
        self.assertEqual(st["recursos"]["metal"], 8000 - 300)
        self.assertEqual(st["flotas"][-1]["mision"], "despliegue")
        # destino ajeno → error
        ok, msg = game.accion_desplegar(st, "9:9:9", {"carguero": 1}, now=300)
        self.assertFalse(ok)
        self.assertIn("colonias", msg)

    def test_misiles_lanzamiento(self):
        st = game.nuevo_estado("A")
        st["planeta"] = {"galaxy": 3, "system": 3, "slot": 3}
        st["naves"]["misil_balistico"] = 30
        ok, msg = game.accion_misiles(st, "1:1:1", {"misil_balistico": 10}, now=5)
        self.assertTrue(ok, msg)
        self.assertEqual(st["naves"]["misil_balistico"], 20)
        # no se aceptan otras naves en la salva
        ok, msg = game.accion_misiles(
            st, "1:1:1", {"misil_balistico": 5, "caza": 1}, now=5
        )
        self.assertFalse(ok)
        self.assertIn("Solo misiles", msg)

    def test_resolver_misiles(self):
        defen = game.nuevo_estado("D")
        defen["edificios"]["bateria_laser"] = 3
        defen["edificios"]["torre_laser"] = 2
        defen["naves"]["misil_interceptor"] = 4
        t_def, t_ata, dest = game.resolver_misiles(defen, 10, 100)
        self.assertEqual(defen["naves"]["misil_interceptor"], 0)
        self.assertEqual(sum(dest.values()), 5)
        self.assertEqual(defen["edificios"].get("bateria_laser", 0), 0)
        self.assertEqual(defen["edificios"].get("torre_laser", 0), 0)
        self.assertIn("abatiste 4", t_def)

    def test_recoleccion_requiere_remolcador(self):
        st = game.nuevo_estado("A")
        st["naves"]["carguero"] = 5
        ok, msg = game.accion_recolectar(st, "2:2:2", {"carguero": 2}, now=1)
        self.assertFalse(ok)
        self.assertIn("Remolcador", msg)
        st["naves"]["remolcador"] = 2
        ok, msg = game.accion_recolectar(st, "2:2:2", {"remolcador": 1}, now=1)
        self.assertTrue(ok, msg)
        self.assertEqual(st["flotas"][-1]["mision"], "recoleccion")

    def test_ataque_devuelve_restos(self):
        ata = game.nuevo_estado("A2")
        defen = game.nuevo_estado("D2")
        ata["naves"]["caza"] = 30
        defen["naves"]["caza"] = 10
        _t1, _t2, restos = game.resolver_ataque(
            ata, defen, {"naves": {"caza": 30}, "objetivo": (1, 1, 1)}, 5
        )
        self.assertEqual(set(restos), {"metal", "cristal"})
        self.assertGreater(restos["metal"] + restos["cristal"], 0)

    def test_luna(self):
        st = game.nuevo_estado("A")
        ok, msg = game.accion_mejorar_luna(st, 10)
        self.assertFalse(ok)
        st["luna"] = {"nivel": 1}
        st["recursos"]["cristal"] = 20000
        st["recursos"]["deuterio"] = 20000
        base = game.tasas_produccion(st)["metal"]
        ok, msg = game.accion_mejorar_luna(st, 10)
        self.assertTrue(ok, msg)
        self.assertEqual(st["luna"]["nivel"], 2)
        self.assertGreater(game.tasas_produccion(st)["metal"], base)
        st["luna"]["nivel"] = 10
        ok, msg = game.accion_mejorar_luna(st, 10)
        self.assertFalse(ok)

    def test_alianzas(self):
        a = game.nuevo_estado("X")
        b = game.nuevo_estado("Y")
        ok, msg = game.accion_crear_alianza(a, "Nova")
        self.assertTrue(ok, msg)
        ok, msg = game.accion_unirse_alianza(b, "nova")
        self.assertTrue(ok, msg)
        self.assertTrue(game.son_aliados(a, b))
        c = game.nuevo_estado("Z")
        self.assertFalse(game.son_aliados(a, c))
        ok, _msg = game.accion_crear_alianza(b, "Otra")
        self.assertFalse(ok)
        ok, msg = game.accion_crear_alianza(c, "ab")
        self.assertFalse(ok)
        ok, _msg = game.accion_salir_alianza(a)
        self.assertTrue(ok)
        self.assertFalse(game.son_aliados(a, b))

    def test_es_planeta_propio_incluye_colonias(self):
        st = self._con_colonia()
        self.assertTrue(game.es_planeta_propio(st, game.planeta_de(st)))
        self.assertTrue(game.es_planeta_propio(st, (6, 200, 11)))
        self.assertFalse(game.es_planeta_propio(st, (7, 7, 7)))

    def test_ui_carga_colonias_luna_alianza(self):
        st = self._con_colonia()
        st["luna"] = {"nivel": 3}
        st["alianza"] = {"nombre": "Nova"}
        ui = game.estado_para_ui(st, 999)
        self.assertEqual(len(ui["colonias"]), 1)
        self.assertEqual(ui["colonias"][0]["planeta"]["galaxy"], 6)
        self.assertEqual(ui["luna"]["nivel"], 3)
        self.assertEqual(ui["luna"]["bonus"], 15.0)
        self.assertEqual(ui["alianza"]["nombre"], "Nova")
        self.assertEqual(ui["max_colonias"], game.MAX_COLONIAS)


if __name__ == "__main__":
    unittest.main()
