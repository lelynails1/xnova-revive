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
import random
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
    ) -> tuple[int | None, dict[str, Any] | None, dict[str, Any] | None]:
        """(clave, estado del jugador, planeta objetivo) por coordenadas.

        El planeta objetivo es el propio estado (planeta madre) o la colonia
        que ocupe esas coordenadas — ahí se resuelven batallas, misiles, etc.
        """
        coords = game.parsear_coords(texto)
        if coords is None:
            return None, None, None
        for j in self.store.listar_jugadores():
            est = self._parsear_estado(j.get("estado"))
            if game.planeta_de(est) == coords:
                return int(j["chat_id"]), est, est
            col = game.encontrar_colonia(est, coords)
            if col is not None:
                return int(j["chat_id"]), est, col
        return None, None, None

    def _coords_libres(self, coords: tuple[int, int, int]) -> bool:
        """¿Ningún imperio (madre o colonia) ocupa ya estas coordenadas?"""
        for j in self.store.listar_jugadores():
            est = self._parsear_estado(j.get("estado"))
            if game.planeta_de(est) == coords:
                return False
            if game.encontrar_colonia(est, coords) is not None:
                return False
        return True

    def _galaxia(self) -> list[dict[str, Any]]:
        """Planetas conocidos (madre + colonias) para la vista Galaxia."""
        mapa_restos = self.store.mapa_restos()
        out: list[dict[str, Any]] = []
        for j in self.store.listar_jugadores():
            est = self._parsear_estado(j.get("estado"))
            dueno = est.get("nombre") or j.get("nombre") or "Comandante"
            alianza = (est.get("alianza") or {}).get("nombre")
            g, s_, k = game.planeta_de(est)
            fila = {
                "galaxy": g,
                "system": s_,
                "slot": k,
                "nombre": dueno,
                "dueno": dueno,
                "puntos": game.puntos(est),
                "alianza": alianza,
                "luna": (est.get("luna") or {}).get("nivel"),
                "mio": True,  # lo ajusta el cliente comparando coordenadas
                "restos": mapa_restos.get(f"{g}:{s_}:{k}"),
            }
            out.append(fila)
            for col in est.get("colonias") or []:
                pl = col.get("planeta") or {}
                cg, cs, ck = (
                    int(pl.get("galaxy", 1)),
                    int(pl.get("system", 1)),
                    int(pl.get("slot", 1)),
                )
                out.append(
                    {
                        "galaxy": cg,
                        "system": cs,
                        "slot": ck,
                        "nombre": col.get("nombre", "Colonia"),
                        "dueno": dueno,
                        "puntos": 0,
                        "alianza": alianza,
                        "luna": (col.get("luna") or {}).get("nivel"),
                        "colonia": True,
                        "restos": mapa_restos.get(f"{cg}:{cs}:{ck}"),
                    }
                )
        out.sort(key=lambda pl: (pl["galaxy"], pl["system"], pl["slot"]))
        return out

    def _resolver_misiones(self, kc: int, estado: dict[str, Any]) -> None:
        """Liquida todas las misiones que ya llegaron a su destino.

        Batallas, misiles, colonización, despliegue y recolección necesitan
        la base de datos (planeta objetivo, restos…), así que se resuelven
        aquí, en el tick o al procesar una acción del XDC.
        """
        ahora = int(time.time())
        pendientes = [
            f
            for f in estado.get("flotas") or []
            if ahora >= int(f.get("fin") or 0)
            and f.get("mision")
            in (
                "ataque",
                "espionaje",
                "colonizacion",
                "despliegue",
                "misiles",
                "recoleccion",
            )
        ]
        if not pendientes:
            return
        resueltos: set[int] = set()

        def devolver(fl: dict[str, Any], motivo: str) -> None:
            for k, c in (fl.get("naves") or {}).items():
                estado["naves"][k] = estado["naves"].get(k, 0) + int(c)
            for r, v in (fl.get("recursos") or {}).items():
                estado["recursos"][r] = estado["recursos"].get(r, 0) + float(v)
            game.avisar(estado, motivo)
            resueltos.add(int(fl.get("id") or 0))

        for f in pendientes:
            coords = f.get("objetivo")
            tupla = (
                (int(coords[0]), int(coords[1]), int(coords[2]))
                if isinstance(coords, (list, tuple)) and len(coords) == 3
                else None
            )
            texto_coords = ":".join(str(x) for x in coords) if coords else ""
            mision = f.get("mision")

            if mision == "despliegue":
                col = (
                    game.encontrar_colonia(estado, tupla) if tupla else None
                )
                if col is None:
                    devolver(
                        f,
                        f"Despliegue cancelado: ya no tienes colonia en "
                        f"[{texto_coords}].",
                    )
                    continue
                for k, c in (f.get("naves") or {}).items():
                    col["naves"][k] = col["naves"].get(k, 0) + int(c)
                for r, v in (f.get("recursos") or {}).items():
                    col["recursos"][r] = col["recursos"].get(r, 0) + float(v)
                game.avisar(
                    estado,
                    f"📦 Despliegue recibido en [{texto_coords}]: "
                    f"{game._resumen_naves(f.get('naves') or {})}"
                    + (
                        ", ".join(
                            f" +{int(v)} {r}"
                            for r, v in (f.get("recursos") or {}).items()
                        )
                        if f.get("recursos")
                        else ""
                    ),
                )
                resueltos.add(int(f.get("id") or 0))
                continue

            if mision == "colonizacion":
                if tupla is None or not self._coords_libres(tupla):
                    devolver(
                        f,
                        f"Colonización fallida: [{texto_coords}] ya está "
                        f"ocupada. La nave vuelve a casa.",
                    )
                    continue
                game.crear_colonia(estado, tupla, ahora)
                game.avisar(
                    estado,
                    f"🌱 ¡Colonia fundada en [{texto_coords}]! Ya puedes "
                    f"construir allí y desplegar flotas (máx. "
                    f"{game.MAX_COLONIAS}).",
                )
                resueltos.add(int(f.get("id") or 0))
                continue

            if mision == "recoleccion":
                restos = self.store.leer_restos(texto_coords)
                total = restos["metal"] + restos["cristal"]
                if total <= 0:
                    game.avisar(
                        estado,
                        f"🧹 [{texto_coords}]: no quedan restos que recoger.",
                    )
                    resueltos.add(int(f.get("id") or 0))
                    continue
                cap = sum(
                    game.NAVES[k]["capacidad"] * int(c)
                    for k, c in (f.get("naves") or {}).items()
                    if k in game.NAVES
                )
                tomar = min(cap, total)
                frac = tomar / total
                mtomar = restos["metal"] * frac
                ctomar = restos["cristal"] * frac
                # tope por almacenes de la capital: lo que no cabe se queda
                almacenes = {
                    "metal": estado["edificios"].get("almacen_metal", 0),
                    "cristal": estado["edificios"].get("almacen_cristal", 0),
                }
                libre_m = max(
                    0.0,
                    game.capacidad("metal", almacenes["metal"])
                    - estado["recursos"].get("metal", 0),
                )
                libre_c = max(
                    0.0,
                    game.capacidad("cristal", almacenes["cristal"])
                    - estado["recursos"].get("cristal", 0),
                )
                mtomar = min(mtomar, libre_m)
                ctomar = min(ctomar, libre_c)
                estado["recursos"]["metal"] = (
                    estado["recursos"].get("metal", 0) + mtomar
                )
                estado["recursos"]["cristal"] = (
                    estado["recursos"].get("cristal", 0) + ctomar
                )
                self.store.restar_restos(texto_coords, mtomar, ctomar)
                game.avisar(
                    estado,
                    f"🧹 Recolección en [{texto_coords}]: "
                    f"+{int(mtomar)} ⛏ +{int(ctomar)} 💎 "
                    f"(capacidad {cap}, campo {int(total)}).",
                )
                resueltos.add(int(f.get("id") or 0))
                continue

            # --- misiones contra otro imperio ---
            kc_def, estado_def, planeta_def = self._jugador_por_coords(
                texto_coords
            )
            if estado_def is None:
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
            if game.son_aliados(estado, estado_def):
                devolver(
                    f,
                    f"Misión #{f.get('id')} cancelada: {texto_coords} es de "
                    f"un aliado — no se permite atacar/espiar aliados.",
                )
                continue

            if mision == "ataque":
                t_ata, t_def, restos = game.resolver_ataque(
                    estado, planeta_def, f, ahora
                )
                game.avisar(estado, t_ata)
                game.avisar(estado_def, t_def)
                if restos["metal"] or restos["cristal"]:
                    self.store.sumar_restos(
                        texto_coords, restos["metal"], restos["cristal"]
                    )
                # Luna:10% de probabilidad de formarse donde hubo batalla
                if not planeta_def.get("luna") and random.random() < 0.10:
                    planeta_def["luna"] = {"nivel": 1}
                    game.avisar(
                        estado_def,
                        f"🌙 ¡Una luna se ha formado en [{texto_coords}] "
                        f"tras la batalla! Mejórala desde la pestaña Galaxia "
                        f"(+5% de producción por nivel).",
                    )
                self.store.guardar_estado(kc_def, estado_def)
                resueltos.add(int(f.get("id") or 0))
            elif mision == "misiles":
                cant = int((f.get("naves") or {}).get("misil_balistico", 0))
                t_def, t_ata, _dest = game.resolver_misiles(
                    planeta_def, cant, ahora
                )
                game.avisar(
                    estado,
                    f"🚀 Salva a [{texto_coords}]: {t_ata}",
                )
                game.avisar(estado_def, f"🛡 [{texto_coords}]: {t_def}")
                self.store.guardar_estado(kc_def, estado_def)
                resueltos.add(int(f.get("id") or 0))
            elif mision == "espionaje":
                game.avisar(
                    estado,
                    game.resolver_espionaje(estado, planeta_def, f, ahora),
                )
                self.store.guardar_estado(kc_def, estado_def)
                resueltos.add(int(f.get("id") or 0))
            else:
                # misión desconocida: se queda para el próximo tick
                continue

        if resueltos:
            estado["flotas"] = [
                fl
                for fl in estado.get("flotas") or []
                if int(fl.get("id") or 0) not in resueltos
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
        filas: list[tuple[int, str, str, bool]] = []
        for j in self.store.listar_jugadores():
            try:
                estado = j["estado"]
                if isinstance(estado, str):
                    estado = json.loads(estado)
                puntos = game.puntos(estado)
                alianza = (estado.get("alianza") or {}).get("nombre") or ""
            except Exception:  # noqa: BLE001
                continue
            nombre = j.get("nombre") or "Comandante"
            filas.append((puntos, nombre, alianza, int(j["chat_id"]) == mio))
        filas.sort(key=lambda f: (-f[0], f[1].lower()))
        if not filas:
            texto = "🏆 Aún no hay imperios en el ranking."
        else:
            lineas = ["🏆 Ranking de imperios (por puntos):"]
            for i, (puntos, nombre, alianza, soy_yo) in enumerate(filas[:10], 1):
                marca = " ← tú" if soy_yo else ""
                tag = f" [{alianza}]" if alianza else ""
                lineas.append(f"{i}. {nombre}{tag} — ⭐ {puntos}{marca}")
            if len(filas) > 10:
                lineas.append(f"(+{len(filas) - 10} imperios más)")
            texto = "\n".join(lineas)
        self.rpc.send_msg(accid, self._chat_id(msg), MessageData(text=texto))

    def _alianza_existe(self, nombre: str, menos_clave: int | None = None) -> bool:
        objetivo = nombre.casefold()
        for j in self.store.listar_jugadores():
            if menos_clave is not None and int(j["chat_id"]) == menos_clave:
                continue
            est = self._parsear_estado(j.get("estado"))
            al = (est.get("alianza") or {}).get("nombre") or ""
            if al.casefold() == objetivo:
                return True
        return False

    def cmd_alianza(self, accid: int, msg: Any) -> None:
        """Gestión de alianzas: /alianza [crear|unirse|salir|info] [nombre]."""
        chat_id = self._chat_id(msg)
        k = self._clave(accid, chat_id)
        jugador = self.store.get_jugador(k)
        if not jugador:
            self.rpc.send_msg(
                accid, chat_id, MessageData(text="Primero crea tu imperio con /start. 🚀")
            )
            return
        estado = jugador["estado"]
        partes = (msg.text or "").split()
        sub = (partes[1].lower() if len(partes) > 1 else "info")
        nombre = " ".join(partes[2:])
        cambiado = False

        if sub in ("crear", "create"):
            ok, texto = game.accion_crear_alianza(estado, nombre)
            cambiado = ok
        elif sub in ("unirse", "join"):
            limpio = game.nombre_alianza_valido(nombre)
            if not limpio:
                texto = "Uso: /alianza unirse <nombre> (3-20 caracteres)"
            elif not self._alianza_existe(limpio, menos_clave=k):
                texto = (
                    f"No existe ninguna alianza llamada {limpio}. "
                    f"Si quieres fundarla: /alianza crear {limpio}"
                )
            else:
                ok, texto = game.accion_unirse_alianza(estado, limpio)
                cambiado = ok
        elif sub in ("salir", "leave"):
            ok, texto = game.accion_salir_alianza(estado)
            cambiado = ok
        else:
            alianza = (estado.get("alianza") or {}).get("nombre")
            if not alianza:
                texto = (
                    "🤝 Alianzas: crea una con /alianza crear <nombre>, "
                    "únete a otra con /alianza unirse <nombre>, y consulta "
                    "con /alianza. Los aliados no pueden atacarse."
                )
            else:
                objetivo = alianza.casefold()
                miembros: list[tuple[int, str]] = []
                for j in self.store.listar_jugadores():
                    est = self._parsear_estado(j.get("estado"))
                    al = (est.get("alianza") or {}).get("nombre") or ""
                    if al.casefold() == objetivo:
                        miembros.append(
                            (
                                game.puntos(est),
                                est.get("nombre") or j.get("nombre") or "Comandante",
                            )
                        )
                miembros.sort(key=lambda m: (-m[0], m[1].lower()))
                lineas = [f"🤝 Alianza {alianza} — {len(miembros)} miembro(s):"]
                for i, (puntos, nom) in enumerate(miembros[:15], 1):
                    lineas.append(f"{i}. {nom} — ⭐ {puntos}")
                lineas.append(
                    "Comandos: /alianza crear|unirse|salir · los aliados no "
                    "pueden atacarse ni espiarse."
                )
                texto = "\n".join(lineas)

        if cambiado:
            self.store.guardar_estado(k, estado)
        self.rpc.send_msg(accid, chat_id, MessageData(text=texto))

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
            _kc, estado_def, _pl = self._jugador_por_coords(coords)
            if estado_def is None:
                return False, "No existe ningún planeta en esas coordenadas"
            if game.son_aliados(estado, estado_def):
                return False, "No puedes atacar a un aliado"
            return game.accion_atacar(
                estado, coords, payload.get("naves") or {}
            )
        if accion == "espionar":
            coords = str(payload.get("objetivo") or "")
            _kc, estado_def, _pl = self._jugador_por_coords(coords)
            if estado_def is None:
                return False, "No existe ningún planeta en esas coordenadas"
            if game.son_aliados(estado, estado_def):
                return False, "No puedes espiar a un aliado"
            return game.accion_espionar(
                estado, coords, payload.get("naves") or {}
            )
        if accion == "colonizar":
            coords_txt = str(payload.get("objetivo") or "")
            coords = game.parsear_coords(coords_txt)
            if coords is None:
                return False, "Coordenadas no válidas (formato g:s:k)"
            if not self._coords_libres(coords):
                return False, "Ese slot ya está ocupado por otro imperio"
            return game.accion_colonizar(
                estado, coords_txt, payload.get("naves") or {}
            )
        if accion == "desplegar":
            return game.accion_desplegar(
                estado,
                str(payload.get("objetivo") or ""),
                payload.get("naves") or {},
                payload.get("recursos"),
            )
        if accion == "misiles":
            return game.accion_misiles(
                estado,
                str(payload.get("objetivo") or ""),
                payload.get("naves") or {},
            )
        if accion == "recolectar":
            return game.accion_recolectar(
                estado,
                str(payload.get("objetivo") or ""),
                payload.get("naves") or {},
            )
        if accion == "mejorar_luna":
            return game.accion_mejorar_luna(estado)
        if accion == "alianza_crear":
            return game.accion_crear_alianza(estado, payload.get("nombre"))
        if accion == "alianza_unirse":
            limpio = game.nombre_alianza_valido(payload.get("nombre"))
            if not limpio:
                return False, "Nombre no válido:3-20 caracteres alfanuméricos"
            if not self._alianza_existe(limpio):
                return (
                    False,
                    f"No existe ninguna alianza {limpio}; créala con el botón Crear",
                )
            return game.accion_unirse_alianza(estado, limpio)
        if accion == "alianza_salir":
            return game.accion_salir_alianza(estado)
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
