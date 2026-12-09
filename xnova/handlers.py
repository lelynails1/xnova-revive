"""Lógica del bot: bienvenida, comandos y acciones del XDC.

Las funciones de esta capa hablan con una interfaz mínima ``rpc`` (la del
núcleo Delta Chat vía JSON-RPC), por lo que pueden probarse con un doble
falso sin necesidad de red ni de cuentas reales.

Las claves de la base de datos se namespaced por cuenta (``accid << 32 |
id``) para que dos cuentas atendidas por el mismo proceso nunca colisionen.
"""

from __future__ import annotations

import json
import logging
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

    def _push_estado(self, accid: int, msg_id: int, state: dict[str, Any]) -> None:
        payload = game.estado_para_ui(state)
        resumen = (
            f"⛏{int(payload['recursos']['metal'])} "
            f"💎{int(payload['recursos']['cristal'])} "
            f"🧪{int(payload['recursos']['deuterio'])} "
            f"⭐{payload['jugador']['puntos']}"
        )
        self.rpc.send_webxdc_status_update(
            accid,
            msg_id,
            json.dumps({"payload": payload, "summary": resumen[:49]}, ensure_ascii=False),
            "estado del juego",
        )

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
        game.settle(estado)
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
            if not ok:
                game.avisar(estado, texto)
            respuesta = True

        if respuesta or max_serial > ultimo:
            self.store.guardar_estado(kc, estado)
            self.store.guardar_serial(km, max_serial)
        if respuesta:
            try:
                self._push_estado(accid, msg_id, estado)
            except Exception:  # noqa: BLE001
                self.logger.exception("No se pudo enviar estado al XDC %s", msg_id)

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
        if accion == "cancelar":
            return game.accion_cancelar(estado, str(payload.get("cola", "")))
        if accion == "pedir_estado":
            return True, "Estado actualizado"
        if accion == "renombrar":
            nombre = str(payload.get("nombre", "")).strip()[:30]
            if not nombre:
                return False, "Nombre no válido"
            estado["nombre"] = nombre
            return True, f"Tu imperio se llama ahora {nombre}"
        return False, f"Acción desconocida: {accion}"
