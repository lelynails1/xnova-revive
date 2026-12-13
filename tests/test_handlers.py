"""Pruebas del flujo completo del bot con un RPC falso.

Simulan la conversación real: bienvenida tras verificar cifrado, /start con
envío del XDC, acciones del XDC (construir), comandos de texto, /restore y
el no-reproceso de acciones tras un reinicio.
"""

from __future__ import annotations

import json
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from xnova import game
from xnova.handlers import GameBot
from xnova.store import Store
from xnova.xdc import build_xdc

logging.basicConfig(level=logging.CRITICAL)


class FakeRpc:
    """Doble de prueba con la superficie mínima de RPC que usa GameBot."""

    def __init__(self):
        self.enviados: list[tuple[int, object]] = []  # (chat_id, MessageData)
        self.actualizaciones: dict[int, list[dict]] = {}
        self.serial = 0
        self.mensajes: dict[int, SimpleNamespace] = {}
        self.xdc_ids: list[int] = []  # msg_id crudos de los XDC enviados
        self._next_msg = 1000
        self.contacto = SimpleNamespace(
            address="jugador@arcanechat.me",
            name="Ana",
            name_and_addr="Ana <jugador@arcanechat.me>",
            is_bot=False,
        )

    # -- envíos -----------------------------------------------------------
    def send_msg(self, accid: int, chat_id: int, data) -> int:
        mid = self._next_msg
        self._next_msg += 1
        self.enviados.append((chat_id, data))
        es_xdc = bool(getattr(data, "file", None))
        self.mensajes[mid] = SimpleNamespace(
            chat_id=chat_id,
            text=getattr(data, "text", "") or "",
            sender=self.contacto,
            view_type="Webxdc" if es_xdc else "Text",
            file=getattr(data, "file", None),
        )
        if es_xdc:
            self.xdc_ids.append(mid)
        return mid

    def send_webxdc_status_update(self, accid: int, msg_id: int, update_str: str, descr) -> None:
        upd = json.loads(update_str)
        self.serial += 1
        item = dict(upd)
        item["serial"] = self.serial
        self.actualizaciones.setdefault(msg_id, []).append(item)

    def get_webxdc_status_updates(self, accid: int, msg_id: int, last: int) -> str:
        nuevos = [
            u for u in self.actualizaciones.get(msg_id, []) if int(u.get("serial", 0)) > last
        ]
        return json.dumps({"updates": nuevos})

    def get_message(self, accid: int, msg_id: int):
        return self.mensajes[msg_id]

    # -- contactos / securejoin -------------------------------------------
    def get_chat_securejoin_qr_code(self, accid: int, chat_id) -> str:
        return "https://arcanechat.me/#qrprueba"

    def create_chat_by_contact_id(self, accid: int, contact_id: int) -> int:
        return 42

    def get_contact(self, accid: int, contact_id: int):
        return self.contacto

    # -- utilidades de prueba ---------------------------------------------
    def simular_accion_xdc(self, msg_id: int, payload: dict) -> None:
        """El usuario pulsa un botón en el XDC: llega una actualización."""
        self.serial += 1
        self.actualizaciones.setdefault(msg_id, []).append(
            {"payload": payload, "serial": self.serial}
        )

    def textos(self, chat_id: int) -> list[str]:
        return [
            d.text for c, d in self.enviados if c == chat_id and getattr(d, "text", None)
        ]

    def xdc_enviados(self, chat_id: int) -> list:
        return [
            d
            for c, d in self.enviados
            if c == chat_id and getattr(d, "file", None) and str(d.file).endswith(".xdc")
        ]

    def ultima_actualizacion(self, msg_id: int) -> dict:
        return self.actualizaciones[msg_id][-1]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home = self.tmp.name
        self.store = Store(str(Path(home) / "xnova.db"))
        self.xdc = build_xdc(home)
        self.rpc = FakeRpc()
        self.log = logging.getLogger("test")
        self.bot = GameBot(self.rpc, self.log, self.store, self.xdc)
        self.chat = 7

    def k(self, ident):
        """Clave namespaced igual que la usa GameBot (accid=1 en las pruebas)."""
        return GameBot._clave(1, ident)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()


class TestBienvenida(Base):
    def test_securejoin_envia_bienvenida_con_reglas_y_start(self):
        self.bot.on_securejoin(1, 555)
        textos = self.rpc.textos(42)
        self.assertEqual(len(textos), 1)
        t = textos[0]
        self.assertIn("Bienvenido a XNova Revive", t)
        self.assertIn("reglas", t)
        self.assertIn("/start", t)

    def test_bienvenida_una_sola_vez(self):
        self.bot.on_securejoin(1, 555)
        msg = SimpleNamespace(
            chat_id=42, text="hola", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.on_mensaje(1, msg)
        # la segunda bienvenida no se repite; solo la respuesta al saludo
        textos = self.rpc.textos(42)
        self.assertEqual(sum("Bienvenido" in t for t in textos), 1)

    def test_primer_mensaje_sin_qr_tambien_saluda(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="hola bot", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.on_mensaje(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("Bienvenido" in t for t in textos))
        self.assertTrue(any("/start" in t for t in textos))

    def test_comando_desconocido(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/foo", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.on_mensaje(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("no reconocido" in t for t in textos))
        self.assertTrue(any("/help" in t for t in textos))


class TestStartYRestore(Base):
    def _start(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        return msg

    def test_start_crea_imperio_y_envia_xdc_con_estado(self):
        self._start()
        xdcs = self.rpc.xdc_enviados(self.chat)
        self.assertEqual(len(xdcs), 1)
        self.assertIn("XDC", xdcs[0].text)
        self.assertEqual(Path(xdcs[0].file).name, "xnova.xdc")
        # el estado se envió como actualización del XDC recién enviado
        msg_id = self.rpc.xdc_ids[-1]
        upd = self.rpc.ultima_actualizacion(msg_id)
        self.assertEqual(upd["payload"]["tipo"], "estado")
        self.assertIn("summary", upd)
        self.assertIsNotNone(self.store.get_jugador(self.k(self.chat)))

    def test_start_dos_veces_no_duplica_imperio(self):
        self._start()
        n_mensajes = len(self.rpc.enviados)
        self._start()
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("ya existe" in t for t in textos))
        # solo un XDC más como mucho, nunca un imperio nuevo
        j = self.store.get_jugador(self.k(self.chat))
        self.assertEqual(j["estado"]["recursos"]["metal"], game.CREACION_RECURSOS["metal"])

    def test_restore_reenvia_xdc_conservando_estado(self):
        self._start()
        # modificamos el imperio
        j = self.store.get_jugador(self.k(self.chat))
        j["estado"]["edificios"]["mina_metal"] = 4
        self.store.guardar_estado(self.k(self.chat), j["estado"])
        antes = len(self.rpc.xdc_enviados(self.chat))
        msg = SimpleNamespace(
            chat_id=self.chat, text="/restore", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_restore(1, msg)
        xdcs = self.rpc.xdc_enviados(self.chat)
        self.assertEqual(len(xdcs), antes + 1)
        msg_id = self.rpc.xdc_ids[-1]
        upd = self.rpc.ultima_actualizacion(msg_id)
        mina = [e for e in upd["payload"]["edificios"] if e["id"] == "mina_metal"][0]
        self.assertEqual(mina["nivel"], 4)

    def test_restore_sin_imperio(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/restore", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_restore(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("/start" in t for t in textos))


class TestAccionesXDC(Base):
    def _start(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        return self.rpc.xdc_ids[-1]

    def test_construir_descuenta_y_empuja_estado(self):
        msg_id = self._start()
        serial_antes = len(self.rpc.actualizaciones[msg_id])
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)
        j = self.store.get_jugador(self.k(self.chat))
        self.assertTrue(j["estado"]["cola_edificio"])
        self.assertLess(
            j["estado"]["recursos"]["metal"], game.CREACION_RECURSOS["metal"]
        )
        # se empujó un nuevo estado al XDC
        self.assertGreater(len(self.rpc.actualizaciones[msg_id]), serial_antes)
        upd = self.rpc.ultima_actualizacion(msg_id)
        self.assertEqual(upd["payload"]["tipo"], "estado")
        self.assertEqual(upd["payload"]["cola_edificio"][0]["id"], "mina_metal")

    def test_progreso_se_persiste_con_el_tiempo(self):
        """Regresión: el estado liquidado DEBE guardarse (bug "no avanza").

        Antes, on_webxdc_update guardaba ANTES de aplicar el tiempo, así que
        la producción y las colas completadas nunca se persistían: cada evento
        recargaba una instantánea vieja y el juego parecía congelado.
        """
        import time

        msg_id = self._start()
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)

        # Simulamos el paso del tiempo: cola vencida +60s de reloj.
        # La planta solar es requisito de energía para que la mina produzca.
        j = self.store.get_jugador(self.k(self.chat))
        e = j["estado"]
        ahora = int(time.time())
        e["edificios"]["planta_solar"] = 1
        e["cola_edificio"][0]["fin"] = ahora - 1
        e["cola_edificio"][0]["inicio"] = ahora - 100
        e["tick"] = ahora - 60
        self.store.guardar_estado(self.k(self.chat), e)

        self.rpc.simular_accion_xdc(msg_id, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, msg_id)

        guardado = self.store.get_jugador(self.k(self.chat))["estado"]
        # 1) la cola completada se persistió
        self.assertEqual(guardado["cola_edificio"], [])
        self.assertEqual(guardado["edificios"]["mina_metal"], 3)
        # 2) el reloj avanzó (no instantánea vieja)
        self.assertGreater(guardado["tick"], ahora - 60)

        # Segundo tramo: ahora con la mina activa,60s más de producción
        guardado["tick"] = int(time.time()) - 60
        metal_antes = guardado["recursos"]["metal"]
        self.store.guardar_estado(self.k(self.chat), guardado)

        self.rpc.simular_accion_xdc(msg_id, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, msg_id)
        final = self.store.get_jugador(self.k(self.chat))["estado"]
        self.assertGreater(
            final["recursos"]["metal"],
            metal_antes,
            "la producción debe acumularse y persistirse con el tiempo",
        )

    def test_accion_invalida_genera_aviso(self):
        msg_id = self._start()
        # el Astillero exige Fábrica de Robots Nv2 (inicial:0) → requisito
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "astillero"}
        )
        self.bot.on_webxdc_update(1, msg_id)
        upd = self.rpc.ultima_actualizacion(msg_id)
        self.assertEqual(upd["payload"]["tipo"], "estado")
        self.assertTrue(upd["payload"]["avisos"])
        self.assertIn("Requiere", upd["payload"]["avisos"][0])

    def test_no_reproceso_tras_reinicio(self):
        msg_id = self._start()
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)
        metal_tras_accion = self.store.get_jugador(self.k(self.chat))["estado"]["recursos"]["metal"]
        serial = self.store.get_instancia(self.k(msg_id))["ultimo_serial"]
        self.assertGreater(serial, 0)

        # "reinicio": nuevo GameBot + Store sobre la misma BD
        store2 = Store(self.store.db_path)
        bot2 = GameBot(self.rpc, self.log, store2, self.xdc)
        n_updates = len(self.rpc.actualizaciones[msg_id])
        bot2.on_webxdc_update(1, msg_id)
        # no hubo nuevas acciones → no se empuja estado ni se tocan recursos
        self.assertEqual(len(self.rpc.actualizaciones[msg_id]), n_updates)
        self.assertEqual(
            store2.get_jugador(self.k(self.chat))["estado"]["recursos"]["metal"],
            metal_tras_accion,
        )
        store2.close()

    def test_update_de_instancia_nueva_se_vincula(self):
        # instancia enviada por otro medio (p. ej. base de datos restaurada):
        # la primera actualización la vincula automáticamente a su chat
        self._start()
        otro = self.rpc.send_msg(1, self.chat, SimpleNamespace(file=self.xdc, text="copia"))
        self.rpc.simular_accion_xdc(otro, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, otro)
        inst = self.store.get_instancia(self.k(otro))
        self.assertIsNotNone(inst)
        self.assertEqual(inst["chat_id"], self.k(self.chat))
        # y el estado se empujó a esa instancia
        self.assertEqual(self.rpc.ultima_actualizacion(otro)["payload"]["tipo"], "estado")

    def test_update_sin_imperio_se_ignora(self):
        # un XDC de un chat sin /start no debe provocar errores
        mid = self.rpc.send_msg(1, 99, SimpleNamespace(file=self.xdc, text="x"))
        self.rpc.simular_accion_xdc(mid, {"accion": "construir", "edificio_id": "mina_metal"})
        self.bot.on_webxdc_update(1, mid)  # no lanza excepción
        self.assertIsNone(self.store.get_jugador(self.k(99)))


class TestComandosTexto(Base):
    def _start(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)

    def test_status(self):
        self._start()
        msg = SimpleNamespace(
            chat_id=self.chat, text="/status", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_status(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("Estado de tu imperio" in t for t in textos))

    def test_status_sin_imperio(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/status", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_status(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("/start" in t for t in textos))

    def test_reglas_y_ayuda(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/rules", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_reglas(1, msg)
        msg.text = "/help"
        self.bot.cmd_ayuda(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("Reglas de XNova" in t for t in textos))
        self.assertTrue(any("/restore" in t for t in textos))

    def test_invite_devuelve_enlace(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/invite", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_invite(1, msg)
        textos = self.rpc.textos(self.chat)
        self.assertTrue(any("https://arcanechat.me/#qrprueba" in t for t in textos))

    def test_ping(self):
        msg = SimpleNamespace(
            chat_id=self.chat, text="/ping", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_ping(1, msg)
        self.assertTrue(any("Pong" in t for t in self.rpc.textos(self.chat)))


class TestConversacionCompleta(Base):
    """Simula la vida real: llegada → cifrado → partida → juego → /restore."""

    def test_conversacion(self):
        # 1. el usuario escanea el QR del bot (cifrado verificado)
        self.bot.on_securejoin(1, 555)
        self.assertTrue(any("Bienvenido" in t for t in self.rpc.textos(42)))
        chat = 42
        # 2. envía /start
        msg = SimpleNamespace(
            chat_id=chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        self.assertEqual(len(self.rpc.xdc_enviados(chat)), 1)
        msg_id = self.rpc.xdc_ids[-1]
        # 3. abre el XDC y construye una mina
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)
        estado = self.store.get_jugador(self.k(chat))["estado"]
        self.assertTrue(estado["cola_edificio"])
        # 4. la construcción termina (el tiempo pasa)
        fin = estado["cola_edificio"][0]["fin"]
        game.settle(estado, fin)
        self.assertEqual(estado["edificios"]["mina_metal"], 3)
        self.store.guardar_estado(self.k(chat), estado)
        # 5. consulta su estado por texto
        msg.text = "/status"
        self.bot.cmd_status(1, msg)
        self.assertTrue(any("Puntos: 8" in t for t in self.rpc.textos(chat)))
        # 6. pierde el XDC y lo restaura
        msg.text = "/restore"
        self.bot.cmd_restore(1, msg)
        self.assertEqual(len(self.rpc.xdc_enviados(chat)), 2)
        # 7. el estado restaurado conserva la mina
        msg_id2 = self.rpc.xdc_ids[-1]
        upd = self.rpc.ultima_actualizacion(msg_id2)
        mina = [e for e in upd["payload"]["edificios"] if e["id"] == "mina_metal"][0]
        self.assertEqual(mina["nivel"], 3)
        # 8. la bienvenida no se repite en ningún paso
        self.assertEqual(
            sum("Bienvenido" in t for t in self.rpc.textos(chat)), 1
        )


class TestRanking(Base):
    def test_top_ordena_por_puntos_y_marca_al_jugador(self):
        # primer imperio: el nuestro (empieza con planta solar =1 punto)
        msg = SimpleNamespace(
            chat_id=self.chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        # segundo imperio con más puntos
        estado = game.nuevo_estado("Zoe")
        estado["edificios"]["mina_metal"] = 7
        self.store.crear_jugador(self.k(99), "zoe@xnova.test", "Zoe", estado)
        self.bot.cmd_top(1, msg)
        textos = self.rpc.textos(self.chat)
        top = [t for t in textos if "Ranking" in t][-1]
        self.assertIn("1. Zoe", top)
        self.assertIn("← tú", top)
        lineas = top.splitlines()
        self.assertLess(lineas.index([l for l in lineas if "Zoe" in l][0]),
                        lineas.index([l for l in lineas if "tú" in l][0]))


class TestTickerYOutbox(Base):
    """Progresión empujada por el servidor (ticker + outbox con reintentos)."""

    def _start(self) -> int:
        msg = SimpleNamespace(
            chat_id=self.chat, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        return self.rpc.xdc_ids[-1]

    def test_tick_completa_colas_y_empuja_el_aviso(self):
        """Sin que el cliente envíe nada, el ticker termina la construcción
        y empuja el estado con el aviso «Edificio completado»."""
        import time as _t

        msg_id = self._start()
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)

        # La cola vence en el pasado: el próximo tick debe completarla.
        j = self.store.get_jugador(self.k(self.chat))
        e = j["estado"]
        ahora = int(_t.time())
        e["cola_edificio"][0]["fin"] = ahora - 1
        e["cola_edificio"][0]["inicio"] = ahora - 100
        self.store.guardar_estado(self.k(self.chat), e)

        serial_antes = len(self.rpc.actualizaciones[msg_id])
        self.bot.tick_periodico()

        # 1) se empujó un estado nuevo sin intervención del cliente
        self.assertGreater(len(self.rpc.actualizaciones[msg_id]), serial_antes)
        upd = self.rpc.ultima_actualizacion(msg_id)
        self.assertEqual(upd["payload"]["cola_edificio"], [])
        self.assertEqual(upd["payload"]["edificios"][0]["nivel"] >= 0, True)
        # 2) el aviso de completado llega al cliente (toast)
        avisos = upd["payload"]["avisos"]
        self.assertTrue(any("completado" in a.lower() for a in avisos), avisos)
        # 3) y el estado quedó persistido (sin cola, con el nivel)
        guardado = self.store.get_jugador(self.k(self.chat))["estado"]
        self.assertEqual(guardado["cola_edificio"], [])
        self.assertEqual(guardado["edificios"]["mina_metal"], 3)

    def test_tick_latido_periodico_sin_acciones(self):
        """Con el XDC abierto y sin colas, el ticker mantiene viva la UI."""
        msg_id = self._start()
        serial_antes = len(self.rpc.actualizaciones.get(msg_id, []))
        # último empuje hace2 minutos → el latido (60 s) debe dispararse
        self.bot._ultimo_push[self.k(self.chat)] = __import__("time").time() - 120
        self.bot.tick_periodico()
        self.assertGreater(len(self.rpc.actualizaciones.get(msg_id, [])), serial_antes)

    def test_flush_reintenta_tras_fallo_de_envio(self):
        """Si el envío falla, la actualización queda encolada y se envía
        en el siguiente flush (no se pierde el estado)."""
        msg_id = self._start()

        original = self.rpc.send_webxdc_status_update

        def falla(*a, **k):
            raise RuntimeError("rate limited")

        enviadas_antes = len(self.rpc.actualizaciones.get(msg_id, []))
        self.rpc.send_webxdc_status_update = falla
        self.rpc.simular_accion_xdc(
            msg_id, {"accion": "construir", "edificio_id": "mina_metal"}
        )
        self.bot.on_webxdc_update(1, msg_id)

        # quedó pendiente en el outbox (además de la acción simulada de
        # entrada, no salió ningún estado nuevo)
        pendientes = self.store.pendientes_actualizaciones()
        self.assertTrue(pendientes)
        self.assertEqual(
            len(self.rpc.actualizaciones.get(msg_id, [])), enviadas_antes + 1
        )

        # expira el backoff y el siguiente flush la envía
        self.bot._reintento.clear()
        self.rpc.send_webxdc_status_update = original
        self.bot.flush_actualizaciones()
        self.assertFalse(self.store.pendientes_actualizaciones())
        self.assertTrue(self.rpc.actualizaciones.get(msg_id))

    def test_push_frecuente_no_acumula_outbox(self):
        """El outbox cohesiona: solo queda el estado más reciente."""
        msg_id = self._start()
        self.rpc.simular_accion_xdc(msg_id, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, msg_id)
        self.rpc.simular_accion_xdc(msg_id, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, msg_id)
        self.assertFalse(self.store.pendientes_actualizaciones())


class TestCombatePlanetario(Base):
    """Planetario + PvP end-to-end con el RPC falso."""

    def _start(self, chat_id: int) -> int:
        msg = SimpleNamespace(
            chat_id=chat_id, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        return self.rpc.xdc_ids[-1]

    def _estado(self, chat_id: int) -> dict:
        return self.store.get_jugador(self.k(chat_id))["estado"]

    def test_dos_jugadores_reciben_planetas_distintos(self):
        self._start(7)
        self._start(99)
        p1 = self._estado(7)["planeta"]
        p2 = self._estado(99)["planeta"]
        self.assertNotEqual(
            (p1["galaxy"], p1["system"], p1["slot"]),
            (p2["galaxy"], p2["system"], p2["slot"]),
        )

    def test_estado_incluye_galaxia(self):
        msg_id = self._start(7)
        self._start(99)
        self.rpc.simular_accion_xdc(msg_id, {"accion": "pedir_estado"})
        self.bot.on_webxdc_update(1, msg_id)
        upd = self.rpc.ultima_actualizacion(msg_id)
        planetas = upd["payload"]["planetas"]
        self.assertEqual(len(planetas), 2)
        self.assertIn("galaxy", upd["payload"]["planeta"])

    def test_ataque_end_to_end(self):
        msg_a = self._start(7)
        self._start(99)
        coords = self._estado(99)["planeta"]
        objetivo = f"{coords['galaxy']}:{coords['system']}:{coords['slot']}"
        # equipo del atacante
        j = self.store.get_jugador(self.k(7))
        j["estado"]["naves"]["caza"] = 10
        self.store.guardar_estado(self.k(7), j["estado"])
        # lanza el ataque desde el XDC
        self.rpc.simular_accion_xdc(
            msg_a,
            {"accion": "atacar", "objetivo": objetivo, "naves": {"caza": 3}},
        )
        self.bot.on_webxdc_update(1, msg_a)
        st = self._estado(7)
        self.assertEqual(len(st["flotas"]), 1)
        self.assertEqual(st["flotas"][0]["mision"], "ataque")
        self.assertEqual(st["naves"]["caza"], 7)
        # la flota llega: forzamos el tiempo y latimos
        st["flotas"][0]["fin"] = 1
        self.store.guardar_estado(self.k(7), st)
        self.bot.tick_periodico()
        # flota resuelta + ambos bandos enterados
        self.assertEqual(self._estado(7)["flotas"], [])
        upd_a = self.rpc.ultima_actualizacion(msg_a)
        avisos_a = " ".join(upd_a["payload"]["avisos"])
        self.assertIn(objetivo, avisos_a)
        j_def = self.store.get_jugador(self.k(99))
        avisos_d = " ".join(j_def["estado"].get("avisos") or [])
        if not avisos_d:
            # el tick del defensor ya lo empujó: miramos su última actualización
            msg_d = self.rpc.xdc_ids[-1]
            avisos_d = " ".join(
                self.rpc.ultima_actualizacion(msg_d)["payload"]["avisos"]
            )
        self.assertIn("atacado", avisos_d)

    def test_espionaje_end_to_end(self):
        msg_a = self._start(7)
        self._start(99)
        coords = self._estado(99)["planeta"]
        objetivo = f"{coords['galaxy']}:{coords['system']}:{coords['slot']}"
        j = self.store.get_jugador(self.k(7))
        j["estado"]["naves"]["explorador"] = 5
        self.store.guardar_estado(self.k(7), j["estado"])
        self.rpc.simular_accion_xdc(
            msg_a,
            {"accion": "espionar", "objetivo": objetivo, "naves": {"explorador": 2}},
        )
        self.bot.on_webxdc_update(1, msg_a)
        st = self._estado(7)
        self.assertEqual(st["flotas"][0]["mision"], "espionaje")
        st["flotas"][0]["fin"] = 1
        self.store.guardar_estado(self.k(7), st)
        self.bot.tick_periodico()
        upd_a = self.rpc.ultima_actualizacion(msg_a)
        avisos = " ".join(upd_a["payload"]["avisos"])
        self.assertIn("Espionaje", avisos)
        self.assertIn("poder total", avisos)
        # sondas de vuelta
        self.assertEqual(self._estado(7)["naves"]["explorador"], 5)

    def test_ataque_a_planeta_inexistente(self):
        msg_a = self._start(7)
        j = self.store.get_jugador(self.k(7))
        j["estado"]["naves"]["caza"] = 5
        self.store.guardar_estado(self.k(7), j["estado"])
        self.rpc.simular_accion_xdc(
            msg_a,
            {"accion": "atacar", "objetivo": "9:500:15", "naves": {"caza": 1}},
        )
        self.bot.on_webxdc_update(1, msg_a)
        upd = self.rpc.ultima_actualizacion(msg_a)
        textos = " ".join(upd["payload"]["avisos"])
        self.assertIn("No existe ningún planeta", textos)
        self.assertEqual(self._estado(7)["flotas"], [])


class TestMisionesImperio(Base):
    """Colonias, misiles, restos y alianzas end-to-end con el RPC falso."""

    def _start(self, chat_id: int) -> int:
        msg = SimpleNamespace(
            chat_id=chat_id, text="/start", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_start(1, msg)
        return self.rpc.xdc_ids[-1]

    def _estado(self, chat_id: int) -> dict:
        return self.store.get_jugador(self.k(chat_id))["estado"]

    def _dar(self, chat_id: int, **naves) -> None:
        j = self.store.get_jugador(self.k(chat_id))
        j["estado"]["naves"].update(naves)
        self.store.guardar_estado(self.k(chat_id), j["estado"])

    def _llegada(self, chat_id: int) -> None:
        """Fuerza la llegada de todas las flotas y latimos el tick."""
        j = self.store.get_jugador(self.k(chat_id))
        for f in j["estado"].get("flotas") or []:
            f["fin"] = 1
        self.store.guardar_estado(self.k(chat_id), j["estado"])
        self.bot.tick_periodico()

    def _slot_libre(self) -> str:
        for cand in ("8:400:12", "8:400:13", "8:400:14", "2:500:15"):
            g, s_, k = (int(x) for x in cand.split(":"))
            if self.bot._coords_libres((g, s_, k)):
                return cand
        raise AssertionError("sin slot libre")

    def test_comando_alianza_crear_unirse_info(self):
        self._start(7)
        self._start(99)
        msg = SimpleNamespace(
            chat_id=7, text="/alianza crear Nova", sender=self.rpc.contacto,
            view_type="Text",
        )
        self.bot.cmd_alianza(1, msg)
        self.assertEqual(self._estado(7)["alianza"]["nombre"], "Nova")
        self.assertTrue(any("Nova" in t for t in self.rpc.textos(7)))
        msg99 = SimpleNamespace(
            chat_id=99, text="/alianza unirse Nova", sender=self.rpc.contacto,
            view_type="Text",
        )
        self.bot.cmd_alianza(1, msg99)
        self.assertEqual(self._estado(99)["alianza"]["nombre"], "Nova")
        # info
        msg_info = SimpleNamespace(
            chat_id=7, text="/alianza", sender=self.rpc.contacto, view_type="Text"
        )
        self.bot.cmd_alianza(1, msg_info)
        ultimo = self.rpc.textos(7)[-1]
        self.assertIn("2 miembro", ultimo)

    def test_ataque_a_aliado_bloqueado(self):
        self._start(7)
        self._start(99)
        for cid in (7, 99):
            j = self.store.get_jugador(self.k(cid))
            j["estado"]["alianza"] = {"nombre": "Nova"}
            self.store.guardar_estado(self.k(cid), j["estado"])
        coords = self._estado(99)["planeta"]
        objetivo = f"{coords['galaxy']}:{coords['system']}:{coords['slot']}"
        self._dar(7, caza=10)
        msg_a = None
        for mid in reversed(self.rpc.xdc_ids):
            if self.rpc.mensajes[mid].chat_id == 7:
                msg_a = mid
                break
        self.rpc.simular_accion_xdc(
            msg_a, {"accion": "atacar", "objetivo": objetivo, "naves": {"caza": 3}}
        )
        self.bot.on_webxdc_update(1, msg_a)
        upd = self.rpc.ultima_actualizacion(msg_a)
        textos = " ".join(upd["payload"]["avisos"])
        self.assertIn("aliado", textos)
        self.assertEqual(self._estado(7)["flotas"], [])

    def test_colonia_despliegue_end_to_end(self):
        msg_a = self._start(7)
        self._start(99)
        objetivo = self._slot_libre()
        self._dar(7, nave_colonizadora=2, carguero=8)
        self.rpc.simular_accion_xdc(
            msg_a, {"accion": "colonizar", "objetivo": objetivo, "naves": {"nave_colonizadora": 1}}
        )
        self.bot.on_webxdc_update(1, msg_a)
        st = self._estado(7)
        self.assertEqual(st["flotas"][0]["mision"], "colonizacion")
        self.assertEqual(st["naves"]["nave_colonizadora"], 1)
        self._llegada(7)
        st = self._estado(7)
        self.assertEqual(len(st["colonias"]), 1)
        avisos = " ".join(
            self.rpc.ultima_actualizacion(msg_a)["payload"]["avisos"]
        )
        self.assertIn("Colonia fundada", avisos)
        # despliegue de naves + recursos a la colonia
        self.rpc.simular_accion_xdc(
            msg_a,
            {"accion": "desplegar", "objetivo": objetivo,
             "naves": {"carguero": 4}, "recursos": {"metal": 500}},
        )
        self.bot.on_webxdc_update(1, msg_a)
        st = self._estado(7)
        self.assertEqual(st["flotas"][-1]["mision"], "despliegue")
        self._llegada(7)
        st = self._estado(7)
        col = st["colonias"][0]
        self.assertEqual(col["naves"].get("carguero"), 4)
        self.assertGreaterEqual(col["recursos"]["metal"], 4500)

    def test_misiles_end_to_end(self):
        msg_a = self._start(7)
        self._start(99)
        coords = self._estado(99)["planeta"]
        objetivo = f"{coords['galaxy']}:{coords['system']}:{coords['slot']}"
        # defensa del rival
        jdef = self.store.get_jugador(self.k(99))
        jdef["estado"]["edificios"]["bateria_laser"] = 2
        jdef["estado"]["naves"]["misil_interceptor"] = 1
        self.store.guardar_estado(self.k(99), jdef["estado"])
        self._dar(7, misil_balistico=20)
        self.rpc.simular_accion_xdc(
            msg_a, {"accion": "misiles", "objetivo": objetivo, "naves": {"misil_balistico": 8}}
        )
        self.bot.on_webxdc_update(1, msg_a)
        self._llegada(7)
        jdef = self.store.get_jugador(self.k(99))
        #1 interceptor abate1,7 impactan → batería (2) destruida y sobran
        self.assertEqual(jdef["estado"]["edificios"].get("bateria_laser", 0), 0)
        self.assertEqual(jdef["estado"]["naves"].get("misil_interceptor", 0), 0)
        self.assertTrue(any("abatiste" in a for a in jdef["estado"].get("avisos") or []))
        self.assertEqual(self._estado(7)["naves"]["misil_balistico"], 12)

    def test_recoleccion_end_to_end(self):
        msg_a = self._start(7)
        self._start(99)
        coords = self._estado(99)["planeta"]
        objetivo = f"{coords['galaxy']}:{coords['system']}:{coords['slot']}"
        self.store.sumar_restos(objetivo, 1200, 600)
        self._dar(7, remolcador=3)
        metal_antes = self._estado(7)["recursos"]["metal"]
        self.rpc.simular_accion_xdc(
            msg_a, {"accion": "recolectar", "objetivo": objetivo, "naves": {"remolcador": 2}}
        )
        self.bot.on_webxdc_update(1, msg_a)
        self._llegada(7)
        st = self._estado(7)
        self.assertGreater(st["recursos"]["metal"], metal_antes)
        restos = self.store.leer_restos(objetivo)
        self.assertLess(restos["metal"], 1200)
        avisos = " ".join(
            self.rpc.ultima_actualizacion(msg_a)["payload"]["avisos"]
        )
        self.assertIn("Recolección", avisos)


if __name__ == "__main__":
    unittest.main()
