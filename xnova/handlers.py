"""Lógica del bot: bienvenida, comandos y acciones del XDC.

Las funciones de esta capa hablan con una interfaz mínima ``rpc`` (la del
núcleo Delta Chat vía JSON-RPC), por lo que pueden probarse con un doble
falso sin necesidad de red ni de cuentas reales.

Las claves de la base de datos se namespaced por cuenta (``accid << 32 |
id``) para que dos cuentas atendidas por el mismo proceso nunca colisionen.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from deltachat2 import MessageData, Viewtype

from . import config as C
from . import game
from .store import Store


class GameBot:
    """Orquesta el juego sobre un chat dado."""

    def __init__(self, rpc: Any, logger: logging.Logger, store: Store, xdc_path: str) -> None:
        self.rpc = rpc
        self.logger = logger
        self.store = store
        self.xdc_path = xdc_path
        # outbox: retraso de reintentos por instancia y límites conocidos
        self._reintento: dict[int, float] = {}
        self._limites: dict[int, tuple[int, int]] = {}  # instclave → (intervalo, máx. bytes)
        self._ultimo_push: dict[int, float] = {}        # chat → ts del último empuje

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    @staticmethod
    def _clave(accid: int, ident: int) -> int:
        """Combina cuenta + id de chat/mensaje en una clave única."""
        return (int(accid) << 32) | (int(ident) & 0xFFFFFFFF)

    @staticmethod
    def _chat_id(msg: Any) -> int:
        return int(msg.chat_id)

    @staticmethod
    def _quien(msg: Any) -> tuple[str, str]:
        """(addr, nombre) del remitente del mensaje."""
        sender = getattr(msg, "sender", None)
        if sender is not None:
            addr = getattr(sender, "address", "") or ""
            nombre = (
                getattr(sender, "name", "")
                or getattr(sender, "name_and_addr", "")
                or addr
                or "Comandante"
            )
            return addr, nombre
        return "", "Comandante"

    # ------------------------------------------------------------------
    # Planetas con coordenadas + galaxia + misiones de combate
    # ------------------------------------------------------------------

    @staticmethod
    def _parsear_estado(crudo: Any) -> dict[str, Any]:
        if isinstance(crudo, str):
            try:
                return json.loads(crudo)
            except (TypeError, ValueError):
                return {}
        return crudo if isinstance(crudo, dict) else {}

    def _coords_usadas(self) -> set[tuple[int, int, int]]:
        usadas: set[tuple[int, int, int]] = set()
        for j in self.store.listar_jugadores():
            pl = self._parsear_estado(j.get("estado")).get("planeta")
            if isinstance(pl, dict):
                try:
                    usadas.add(
                        (
                            int(pl.get("galaxy", 1)),
                            int(pl.get("system", 1)),
                            int(pl.get("slot", 1)),
                        )
                    )
                except (TypeError, ValueError):
                    continue
        return usadas

    def _asignar_planeta(self, nombre: str) -> dict[str, int]:
        """Coordenadas únicas para un imperio nuevo (hash del nombre + sonda)."""
        semilla = int(hashlib.md5(str(nombre).encode("utf-8")).hexdigest()[:8], 16)
        g, s_, k = game.coordenada_libre(self._coords_usadas(), semilla)
        return {"galaxy": g, "system": s_, "slot": k}

    def _asegurar_planeta(self, estado: dict[str, Any]) -> None:
        """Imperios antiguos sin coordenadas reciben un planeta en el primer tick."""
        if isinstance(estado.get("planeta"), dict):
            return
        estado["planeta"] = self._asignar_planeta(estado.get("nombre", "Comandante"))

    def _jugador_por_coords(
        self, texto: Any
    ) -> tuple[int | None, dict[str, Any] | None]:
        """(clave de juego, estado) del imperio cuyas coordenadas coinciden."""
        coords = game.parsear_coords(texto)
        if coords is None:
            return None, None
        for j in self.store.listar_jugadores():
            est = self._parsear_estado(j.get("estado"))
            if game.planeta_de(est) == coords:
                return int(j["chat_id"]), est
        return None, None

    def _galaxia(self) -> list[dict[str, Any]]:
        """Lista de planetas conocidos para la vista Galaxia del XDC."""
        out: list[dict[str, Any]] = []
        for j in self.store.listar_jugadores():
            est = self._parsear_estado(j.get("estado"))
            g, s_, k = game.planeta_de(est)
            out.append(
                {
                    "galaxy": g,
                    "system": s_,
                    "slot": k,
                    "nombre": est.get("nombre") or j.get("nombre") or "Comandante",
                    "puntos": game.puntos(est),
                }
            )
        out.sort(key=lambda pl: (pl["galaxy"], pl["system"], pl["slot"]))
        return out

    def _resolver_misiones(self, kc: int, estado: dict[str, Any]) -> None:
        """Liquida ataques/espionajes que ya llegaron (necesitan la BD).

        El ataque se resuelve contra el estado del DEFENSOR en la base de
        datos; ambos bandos reciben un aviso (el del defensor se empuja con
        su propio tick).
        """
        ahora = int(time.time())
        pendientes = [
            f
            for f in estado.get("flotas") or []
            if ahora >= int(f.get("fin") or 0)
            and f.get("mision") in ("ataque", "espionaje")
        ]
        if not pendientes:
            return
        resueltos: set[int] = set()
        for f in pendientes:
            coords = f.get("objetivo")
            texto_coords = ":".join(str(x) for x in coords) if coords else ""
            kc_def, defensor = self._jugador_por_coords(texto_coords)
            if defensor is None:
                for k, c in (f.get("naves") or {}).items():
                    estado["naves"][k] = estado["naves"].get(k, 0) + int(c)
                game.avisar(
                    estado,
                    f"Misión #{f.get('id')} cancelada: el planeta "
                    f"[{texto_coords}] ya no existe.",
                )
                resueltos.add(int(f.get("id") or 0))
                continue
            if kc_def == kc:
                continue  # (autoataque bloqueado al lanzar) — se reintenta
            if f.get("mision") == "ataque":
                t_ata, t_def = game.resolver_ataque(estado, defensor, f, ahora)
                game.avisar(estado, t_ata)
                game.avisar(defensor, t_def)
            else:
                game.avisar(
                    estado, game.resolver_espionaje(estado, defensor, f, ahora)
                )
            self.store.guardar_estado(kc_def, defensor)
            resueltos.add(int(f.get("id") or 0))
        if resueltos:
            estado["flotas"] = [
                f for f in estado.get("flotas") or []
                if int(f.get("id") or 0) not in resueltos
            ]

    def _push_estado(self, accid: int, msg_id: int, state: dict[str, Any]) -> None:
        """Encola el estado para el XDC e intenta enviarlo al momento.

        El envío real va por el outbox (`flush_actualizaciones`): si falla,
        se reintenta en el siguiente tick en lugar de perder la actualización.
        """
        payload = game.estado_para_ui(
            state, planeta=state.get("planeta"), planetas=self._galaxia()
        )
        resumen = (
            f"⛏{int(payload['recursos']['metal'])} "
            f"💎{int(payload['recursos']['cristal'])} "
            f"🧪{int(payload['recursos']['deuterio'])} "
            f"⭐{payload['jugador']['puntos']}"
        )
        update = json.dumps(
            {"payload": payload, "summary": resumen[:49]}, ensure_ascii=False
        )
        clave = self._clave(accid, msg_id)
        self.store.encolar_actualizacion(clave, update)
        # Registro el empuje para que el latido del ticker (60 s) no lo
        # confunda con «nunca se ha empujado» y sature el XDC.
        inst = self.store.get_instancia(clave)
        if inst:
            self._ultimo_push[int(inst["chat_id"])] = time.time()
        self.flush_actualizaciones()

    def _limites_update(self, accid: int, msg_id: int) -> tuple[int, int]:
        """(send_update_interval, send_update_max_size) de la instancia."""
        clave = self._clave(accid, msg_id)
        if clave not in self._limites:
            intervalo, maximo = 10_000, 128_000
            try:
                info = self.rpc.get_webxdc_info(accid, msg_id)
                intervalo = int(getattr(info, "send_update_interval", None) or intervalo)
                maximo = int(getattr(info, "send_update_max_size", None) or maximo)
            except Exception:  # noqa: BLE001  (RPCs de prueba sin get_webxdc_info)
                pass
            self._limites[clave] = (intervalo, maximo)
        return self._limites[clave]

    @staticmethod
    def _reducir_update(update: str, maximo: int) -> str:
        """Reduce un update que supera el límite de tamaño de la instancia."""
        obj = json.loads(update)
        payload = obj.get("payload") or {}
        payload.pop("ultimo_viaje", None)
        if isinstance(payload.get("avisos"), list):
            payload["avisos"] = payload["avisos"][:5]
        for k in ("edificios", "investigaciones", "naves"):
            for d in payload.get(k) or []:
                if isinstance(d, dict):
                    d.pop("desc", None)
                    d.pop("requisitos", None)
        if len(json.dumps(obj, ensure_ascii=False).encode("utf-8")) > maximo:
            # Último recurso: estado mínimo (el cliente vuelve a renderizar
            # con el siguiente estado completo).
            payload = {
                "tipo": "estado",
                "v": 1,
                "t": payload.get("t"),
                "jugador": payload.get("jugador"),
                "recursos": payload.get("recursos"),
                "cola_edificio": payload.get("cola_edificio"),
                "cola_investigacion": payload.get("cola_investigacion"),
                "cola_naves": payload.get("cola_naves"),
                "flotas": payload.get("flotas"),
                "avisos": payload.get("avisos", []),
                "nota": "Estado reducido por tamaño; vuelve a abrir el juego.",
            }
            obj = {"payload": payload, "summary": obj.get("summary", "")}
        return json.dumps(obj, ensure_ascii=False)

    def flush_actualizaciones(self) -> None:
        """Envía por el outbox las actualizaciones pendientes (con reintentos)."""
        for fila in self.store.pendientes_actualizaciones():
            instclave = int(fila["instclave"])
            accid = instclave >> 32
            msg_id = instclave & 0xFFFFFFFF
            ahora = time.time()
            if ahora < self._reintento.get(instclave, 0.0):
                continue  # esperando al siguiente intento tras un fallo
            update = fila["payload"]
            try:
                maximo = self._limites_update(accid, msg_id)[1]
                if len(update.encode("utf-8")) > maximo:
                    update = self._reducir_update(update, maximo)
                self.rpc.send_webxdc_status_update(
                    accid, msg_id, update, "estado del juego"
                )
                self.store.marcar_actualizacion_enviada(int(fila["id"]))
                self._reintento.pop(instclave, None)
            except Exception as exc:  # noqa: BLE001
                # Se reintenta en el próximo tick (5 s); no se pierde el estado.
                self.logger.warning(
                    "No se pudo enviar estado al XDC %s; se reintentará: %s",
                    msg_id,
                    exc,
                )
                self._reintento[instclave] = time.time() + 5

    def tick_periodico(self) -> None:
        """Corre cada ~5 s: liquida el tiempo y empuja el progreso al XDC.

        Patrón del proyecto de referencia: aunque el cliente no envíe nada,
        el servidor detecta colas terminadas, notifica y actualiza la UI.
        Así «la progresión funciona» también con XDC antiguos o clientes
        que no piden estado.
        """
        ahora = time.time()
        for kc in self.store.listar_chats():
            jugador = self.store.get_jugador(kc)
            if not jugador:
                continue
            estado = jugador["estado"]
            self._asegurar_planeta(estado)
            avisos_antes = len(estado.get("avisos") or [])
            game.settle(estado)
            self._resolver_misiones(kc, estado)
            nuevos = len(estado.get("avisos") or []) > avisos_antes
            instancia = self.store.get_ultima_instancia(kc)
            activo = bool(
                estado.get("cola_edificio")
                or estado.get("cola_investigacion")
                or estado.get("cola_naves")
                or estado.get("flotas")
            )
            ultimo = self._ultimo_push.get(kc, 0.0)
            # empujar si: hubo completados · hay cola activa y pasaron ≥10 s
            # · o simplemente pasa un minuto (latido para ver producción)
            empujar = (
                nuevos
                or (activo and ahora - ultimo >= 10.0)
                or (ahora - ultimo >= 60.0)
            )
            if not empujar:
                if nuevos:
                    self.store.guardar_estado(kc, estado)
                continue
            if instancia:
                instclave = int(instancia["msg_id"])
                try:
                    self._push_estado(
                        instclave >> 32, instclave & 0xFFFFFFFF, estado
                    )
                    self._ultimo_push[kc] = ahora
                except Exception:  # noqa: BLE001
                    self.logger.exception(
                        "No se pudo empujar estado al chat %s", kc
                    )
            # estado_para_ui consumió los avisos: persistimos limpio
            self.store.guardar_estado(kc, estado)

    # ------------------------------------------------------------------
    # Bienvenida / primer contacto
    # ------------------------------------------------------------------

    def enviar_bienvenida(self, accid: int, chat_id: int, addr: str, nombre: str) -> None:
        """Saludo automático + reglas (exactamente una vez por chat)."""
        k = self._clave(accid, chat_id)
        if self.store.ya_dio_bienvenida(k):
            return
        texto = C.texto_bienvenida(nombre)
        try:
            self.rpc.send_msg(accid, chat_id, MessageData(text=texto))
            self.store.marcar_bienvenida(k)
            self.logger.info("Bienvenida enviada al chat %s (%s)", chat_id, addr)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("No se pudo enviar la bienvenida: %s", exc)

    def on_securejoin(self, accid: int, contact_id: int) -> None:
        """El usuario verificó el cifrado (escaneó el QR del bot)."""
        try:
            chat_id = self.rpc.create_chat_by_contact_id(accid, contact_id)
            contact = self.rpc.get_contact(accid, contact_id)
            addr = getattr(contact, "address", "")
            nombre = getattr(contact, "name", "") or addr
            self.enviar_bienvenida(accid, int(chat_id), addr, nombre)
        except Exception:  # noqa: BLE001
            self.logger.exception("Error en securejoin")

    # ------------------------------------------------------------------
    # Comandos de texto
    # ------------------------------------------------------------------

    def on_mensaje(self, accid: int, msg: Any) -> None:
        """Mensaje sin comando reconocido: saludo + pista."""
        chat_id = self._chat_id(msg)
        addr, nombre = self._quien(msg)
        self.enviar_bienvenida(accid, chat_id, addr, nombre)
        texto = (msg.text or "").strip()
        if texto.startswith("/"):
            respuesta = (
                f"❓ Comando no reconocido: {texto.split()[0]}\n"
                "Envía /help para ver la lista de comandos."
            )
        else:
            respuesta = (
                "👋 ¡Hola! Estoy aquí para gestionar tu imperio XNova.\n"
                "Envía /start para crear tu imperio y recibir el XDC del juego."
            )
        self.rpc.send_msg(accid, chat_id, MessageData(text=respuesta))

    def cmd_start(self, accid: int, msg: Any) -> None:
        chat_id = self._chat_id(msg)
        k = self._clave(accid, chat_id)
        addr, nombre = self._quien(msg)
        self.enviar_bienvenida(accid, chat_id, addr, nombre)

        jugador = self.store.get_jugador(k)
        instancia = self.store.get_ultima_instancia(k)
        if jugador and instancia:
            # Ya existe: le recordamos dónde está su XDC y le empujamos estado
            estado = jugador["estado"]
            game.settle(estado)
            self.store.guardar_estado(k, estado)
            try:
                self._push_estado(accid, int(instancia["msg_id"]), estado)
            except Exception:  # noqa: BLE001
                self.logger.exception("No se pudo enviar estado a instancia previa")
            texto = (
                "♻️ Tu imperio ya existe, comandante.\n"
                "He actualizado tu XDC con el estado actual. Si no lo ves, "
                "envía /restore para recibir una copia nueva."
            )
            self.rpc.send_msg(accid, chat_id, MessageData(text=texto))
            return

        if not jugador:
            estado = game.nuevo_estado(nombre)
            estado["planeta"] = self._asignar_planeta(nombre)
            self.store.crear_jugador(k, addr, nombre, estado)
        else:
            estado = jugador["estado"]

        # Enviamos el XDC junto al mensaje de bienvenida del juego
        msg_id = self.rpc.send_msg(
            accid,
            chat_id,
            MessageData(
                file=self.xdc_path,
                filename="xnova.xdc",
                text=C.TEXTO_BIENVENIDA_XDC,
                viewtype=Viewtype.WEBXDC,
            ),
        )
        self.store.vincular_instancia(self._clave(accid, int(msg_id)), k)
        game.settle(estado)
        self.store.guardar_estado(k, estado)
        try:
            self._push_estado(accid, int(msg_id), estado)
        except Exception:  # noqa: BLE001
            self.logger.exception("No se pudo enviar el estado inicial al XDC")
        self.logger.info(
            "XDC enviado al chat %s (msg_id=%s) para %s", chat_id, msg_id, addr
        )

    def cmd_restore(self, accid: int, msg: Any) -> None:
        """Reenvía el XDC conservando el imperio."""
        chat_id = self._chat_id(msg)
        k = self._clave(accid, chat_id)
        jugador = self.store.get_jugador(k)
        if not jugador:
            self.rpc.send_msg(
                accid,
                chat_id,
                MessageData(text="Aún no tienes imperio. Envía /start para crearlo. 🚀"),
            )
            return
        estado = jugador["estado"]
        msg_id = self.rpc.send_msg(
            accid,
            chat_id,
            MessageData(
                file=self.xdc_path,
                filename="xnova.xdc",
                text="♻️ Aquí tienes tu XDC restaurado, con todo tu imperio intacto.",
                viewtype=Viewtype.WEBXDC,
            ),
        )
        self.store.vincular_instancia(self._clave(accid, int(msg_id)), k)
        game.settle(estado)
        self.store.guardar_estado(k, estado)
        try:
            self._push_estado(accid, int(msg_id), estado)
        except Exception:  # noqa: BLE001
            self.logger.exception("No se pudo enviar estado tras /restore")
        self.logger.info("XDC restaurado en el chat %s (msg_id=%s)", chat_id, msg_id)

    def cmd_status(self, accid: int, msg: Any) -> None:
        chat_id = self._chat_id(msg)
        k = self._clave(accid, chat_id)
        jugador = self.store.get_jugador(k)
        if not jugador:
            self.rpc.send_msg(
                accid,
                chat_id,
                MessageData(text="Todavía no tienes imperio. Envía /start. 🚀"),
            )
            return
        estado = jugador["estado"]
        texto = game.resumen_texto(estado)
        self.store.guardar_estado(k, estado)
        self.rpc.send_msg(accid, chat_id, MessageData(text=texto))

    def cmd_reglas(self, accid: int, msg: Any) -> None:
        self.rpc.send_msg(
            accid, self._chat_id(msg), MessageData(text=C.texto_reglas())
        )

    def cmd_ayuda(self, accid: int, msg: Any) -> None:
        self.rpc.send_msg(
            accid, self._chat_id(msg), MessageData(text=C.texto_ayuda())
        )

    def cmd_invite(self, accid: int, msg: Any) -> None:
        try:
            enlace = self.rpc.get_chat_securejoin_qr_code(accid, None)
        except Exception:  # noqa: BLE001
            enlace = ""
        texto = (
            "🔗 Comparte este enlace para que otros se unan al bot y creen "
            f"su propio imperio:\n{enlace}\n\n"
            "Ábrelo en Delta Chat o ArcaneChat para iniciar el chat conmigo."
        )
        self.rpc.send_msg(accid, self._chat_id(msg), MessageData(text=texto))

    def cmd_ping(self, accid: int, msg: Any) -> None:
        self.rpc.send_msg(
            accid,
            self._chat_id(msg),
            MessageData(text="🏓 ¡Pong! El bot funciona correctamente."),
        )

    def cmd_top(self, accid: int, msg: Any) -> None:
        """Ranking de imperios por puntos (/top · /ranking)."""
        mio = self._clave(accid, self._chat_id(msg))
        filas: list[tuple[int, str, bool]] = []
        for j in self.store.listar_jugadores():
            try:
                estado = j["estado"]
                if isinstance(estado, str):
                    estado = json.loads(estado)
                puntos = game.puntos(estado)
            except Exception:  # noqa: BLE001
                continue
            nombre = j.get("nombre") or "Comandante"
            filas.append((puntos, nombre, int(j["chat_id"]) == mio))
        filas.sort(key=lambda f: (-f[0], f[1].lower()))
        if not filas:
            texto = "🏆 Aún no hay imperios en el ranking."
        else:
            lineas = ["🏆 Ranking de imperios (por puntos):"]
            for i, (puntos, nombre, soy_yo) in enumerate(filas[:10], 1):
                marca = " ← tú" if soy_yo else ""
                lineas.append(f"{i}. {nombre} — ⭐ {puntos}{marca}")
            if len(filas) > 10:
                lineas.append(f"(+{len(filas) - 10} imperios más)")
            texto = "\n".join(lineas)
        self.rpc.send_msg(accid, self._chat_id(msg), MessageData(text=texto))

    # ------------------------------------------------------------------
    # Acciones que llegan desde el XDC
    # ------------------------------------------------------------------

    def on_webxdc_update(self, accid: int, msg_id: int) -> None:
        try:
            msg = self.rpc.get_message(accid, msg_id)
        except Exception:  # noqa: BLE001
            self.logger.exception("No se pudo leer el mensaje XDC %s", msg_id)
            return
        chat_id = int(msg.chat_id)
        km = self._clave(accid, msg_id)   # clave de instancia
        kc = self._clave(accid, chat_id)  # clave de jugador

        instancia = self.store.get_instancia(km)
        if instancia is None:
            # Instancia antigua o nueva: la vinculamos a su chat
            self.store.vincular_instancia(km, kc, serial=0)
            instancia = {"msg_id": km, "chat_id": kc, "ultimo_serial": 0}
        elif int(instancia["chat_id"]) != kc:
            self.logger.warning(
                "Instancia %s pertenece a otro chat (%s != %s)",
                msg_id,
                instancia["chat_id"],
                kc,
            )
            return

        jugador = self.store.get_jugador(kc)
        if jugador is None:
            return  # sin imperio todavía: no hacemos nada (evita spam)

        ultimo = int(instancia.get("ultimo_serial", 0))
        try:
            crudo = self.rpc.get_webxdc_status_updates(accid, msg_id, ultimo)
            datos = json.loads(crudo)
            # El servidor devuelve la lista de updates directamente (aunque
            # también se acepta el envoltorio {"updates": [...]}).
            updates = datos.get("updates", []) if isinstance(datos, dict) else list(datos)
        except Exception:  # noqa: BLE001
            self.logger.exception("No se pudieron leer updates del XDC %s", msg_id)
            return

        estado = jugador["estado"]
        # Aplicamos el tiempo al CARGAR: así la persistencia posterior guarda
        # el estado ya liquidado (producción devengada y cola completada).
        # Si no, cada evento recargaría una instantánea vieja y el juego
        # parecería "congelado" (bug: el progreso no se guardaba nunca).
        self._asegurar_planeta(estado)
        game.settle(estado)
        self._resolver_misiones(kc, estado)
        max_serial = ultimo
        respuesta = False
        for u in updates:
            serial = int(u.get("serial", 0))
            max_serial = max(max_serial, serial)
            payload = u.get("payload")
            if not isinstance(payload, dict) or "accion" not in payload:
                continue  # nuestros propios estados u otros payloads
            ok, texto = self._ejecutar_accion(estado, payload)
            self.logger.info(
                "Acción XDC chat=%s accion=%s ok=%s -> %s",
                chat_id,
                payload.get("accion"),
                ok,
                texto,
            )
            # Aviso como toast también en éxitos (el XDC lo pinta al instante);
            # pedir_estado es sincronización pura: no debe generar toasts.
            if not ok or payload.get("accion") != "pedir_estado":
                game.avisar(estado, texto)
            respuesta = True

        # Primero el empuje (encola; estado_para_ui consume los avisos) y
        # después persistimos: así la BD no conserva avisos ya entregados.
        if respuesta:
            try:
                self._push_estado(accid, msg_id, estado)
            except Exception:  # noqa: BLE001
                self.logger.exception("No se pudo enviar estado al XDC %s", msg_id)
        if respuesta or max_serial > ultimo:
            self.store.guardar_estado(kc, estado)
            self.store.guardar_serial(km, max_serial)

    def _ejecutar_accion(self, estado: dict[str, Any], payload: dict[str, Any]) -> tuple[bool, str]:
        accion = payload.get("accion")
        if accion == "construir":
            return game.accion_construir(estado, str(payload.get("edificio_id", "")))
        if accion == "investigar":
            return game.accion_investigar(estado, str(payload.get("tech_id", "")))
        if accion == "nave":
            return game.accion_nave(
                estado, str(payload.get("nave_id", "")), payload.get("cantidad", 1)
            )
        if accion == "expedicion":
            return game.accion_expedicion(estado, payload.get("naves") or {})
        if accion == "atacar":
            coords = str(payload.get("objetivo") or "")
            kc_def, _ = self._jugador_por_coords(coords)
            if kc_def is None:
                return False, "No existe ningún planeta en esas coordenadas"
            return game.accion_atacar(
                estado, coords, payload.get("naves") or {}
            )
        if accion == "espionar":
            coords = str(payload.get("objetivo") or "")
            kc_def, _ = self._jugador_por_coords(coords)
            if kc_def is None:
                return False, "No existe ningún planeta en esas coordenadas"
            return game.accion_espionar(
                estado, coords, payload.get("naves") or {}
            )
        if accion == "cancelar":
            return game.accion_cancelar(estado, str(payload.get("cola", "")))
        if accion == "comerciar":
            return game.accion_comerciar(
                estado,
                str(payload.get("origen", "")),
                str(payload.get("destino", "")),
                payload.get("cantidad", 0),
            )
        if accion == "acelerar":
            return game.accion_acelerar(estado, str(payload.get("cola", "")))
        if accion == "pedir_estado":
            return True, "Estado actualizado"
        if accion == "renombrar":
            nombre = str(payload.get("nombre", "")).strip()[:30]
            if not nombre:
                return False, "Nombre no válido"
            estado["nombre"] = nombre
            return True, f"Tu imperio se llama ahora {nombre}"
        return False, f"Acción desconocida: {accion}"
