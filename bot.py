#!/usr/bin/env python3
"""XNova Revive — bot de Delta Chat / ArcaneChat con mini-app XDC.

Punto de entrada. Uso::

    python bot.py serve          # arranca el bot (lo que hace Deplexo/Wispbyte)
    python bot.py link           # imprime el enlace de invitación
    python bot.py --help         # ayuda completa del CLI

La cuenta se crea sola la primera vez contra ``https://arcanechat.me/new``
(o usa DC_ADDR/DC_PASSWORD si ya tienes credenciales). El enlace de
invitación y las credenciales se imprimen en los logs al arrancar.
"""

from __future__ import annotations

import logging
import os
import socket
import ssl
import sys
import threading
import time

# ---------------------------------------------------------------------------
# 0) Entorno: .env, PATH del RPC y directorio de datos
# ---------------------------------------------------------------------------

from xnova import config as C

C.cargar_env()

# Asegura que deltachat-rpc-server (instalado por pip) esté en PATH aunque
# el intérprete se lance sin activar el virtualenv (Docker, Deplexo, etc.).
_bin = os.path.dirname(os.path.abspath(sys.executable))
if _bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "")

# El CLI usa --config-dir/-c; lo inyectamos por defecto aquí para que todo
# (cuenta, BD y XDC) viva en el mismo volumen persistente.
HOME = C.resolver_home()

from deltabot_cli import BotCli  # noqa: E402
from deltachat2 import (  # noqa: E402
    EnteredLoginParam,
    EventTypeInfo,
    EventTypeWarning,
    EventTypeError,
    EventTypeConfigureProgress,
    MessageData,
    events,
)
from deltachat2.types import (  # noqa: E402
    EventTypeSecurejoinInviterProgress,
    EventTypeWebxdcStatusUpdate,
    Socket,
)

from xnova.handlers import GameBot  # noqa: E402
from xnova.rpc import asegurar_en_path  # noqa: E402
from xnova.store import Store  # noqa: E402
from xnova.xdc import build_xdc  # noqa: E402

cli = BotCli("xnova-revive")
GAME: GameBot | None = None
CUENTA_RECIENTE: dict[str, str] = {}


# ---------------------------------------------------------------------------
# 1) Aprovisionamiento de la cuenta (sin CLI: todo automático)
# ---------------------------------------------------------------------------

def _esperar_configuracion(bot, accid: int, ejecutar) -> bool:
    """Ejecuta ``ejecutar`` (bloqueante) consumiendo eventos de configuración.

    Devuelve True si la cuenta quedó configurada. Es el mismo patrón que usa
    deltabot-cli para su subcomando ``init``.
    """
    rpc = bot.rpc
    terminal = threading.Event()
    resultado = {"progreso": -1}

    def consumir() -> None:
        while not terminal.is_set():
            try:
                raw = rpc.get_next_event()
            except Exception:  # noqa: BLE001
                break
            evento = getattr(raw, "event", None)
            if isinstance(evento, EventTypeConfigureProgress):
                p = int(evento.progress)
                if p == 0:
                    resultado["progreso"] = -1
                    if evento.comment:
                        bot.logger.error("Configuración: %s", evento.comment)
                    break
                resultado["progreso"] = p
                if p >= 1000:
                    break
            elif isinstance(evento, (EventTypeInfo, EventTypeWarning, EventTypeError)):
                bot._on_event(raw, events.RawEvent)  # reenvía al resto de hooks

    hilo = threading.Thread(target=consumir, name="configure-events", daemon=True)
    hilo.start()
    fallo = None
    try:
        ejecutar()
    except Exception as exc:  # noqa: BLE001
        fallo = exc
    # El evento terminal llega justo al finalizar la llamada bloqueante
    hilo.join(timeout=60)
    terminal.set()
    if fallo:
        bot.logger.error("Error de configuración: %s", fallo)
        return False
    return rpc.is_configured(accid)


def _asegurar_cuenta(bot, args) -> int | None:
    """Crea/configura la cuenta del bot si hace falta. Devuelve su ID."""
    rpc = bot.rpc
    cmd = getattr(args, "cmd", None)
    if cmd is None:
        return None  # sin subcomando (p. ej. --help): no tocamos nada
    if getattr(cmd, "__name__", "") not in ("_serve_cmd", "_link_cmd"):
        return None  # subcomandos de gestión (init/import/…): no interferimos

    cuentas = rpc.get_all_account_ids()
    for accid in cuentas:
        if rpc.is_configured(accid):
            return accid

    accid = cuentas[0] if cuentas else rpc.add_account()
    bot.logger.info("Cuenta #%s sin configurar; iniciando alta automática…", accid)
    rpc.set_config(accid, "bot", "1")
    rpc.set_config(accid, "displayname", C.BOT_NOMBRE)
    rpc.set_config(accid, "selfstatus", C.BOT_ESTADO)
    avatar = C.ASSETS_DIR / "bot-avatar.png"
    if avatar.is_file():
        rpc.set_config(accid, "selfavatar", str(avatar))

    addr_env = os.environ.get("DC_ADDR", "").strip()
    pw_env = os.environ.get("DC_PASSWORD", "").strip()

    def configurar() -> None:
        if addr_env and pw_env:
            bot.logger.info("Configurando cuenta %s (credenciales de entorno)…", addr_env)
            param = EnteredLoginParam(addr=addr_env, password=pw_env)
            # Servidores propios opcionales (correo local, chatmail propio, tests):
            #   DC_IMAP_SERVER/DC_IMAP_PORT/DC_IMAP_SECURITY
            #   DC_SMTP_SERVER/DC_SMTP_PORT/DC_SMTP_SECURITY
            # Si no se indican, el núcleo autoconfigura desde el dominio.
            imap_srv = os.environ.get("DC_IMAP_SERVER", "").strip()
            smtp_srv = os.environ.get("DC_SMTP_SERVER", "").strip()
            if imap_srv:
                param.imap_server = imap_srv
                puerto = os.environ.get("DC_IMAP_PORT", "").strip()
                param.imap_port = int(puerto) if puerto else None
                seg = os.environ.get("DC_IMAP_SECURITY", "").strip()
                if seg:
                    param.imap_security = Socket(seg)
            if smtp_srv:
                param.smtp_server = smtp_srv
                puerto = os.environ.get("DC_SMTP_PORT", "").strip()
                param.smtp_port = int(puerto) if puerto else None
                seg = os.environ.get("DC_SMTP_SECURITY", "").strip()
                if seg:
                    param.smtp_security = Socket(seg)
            rpc.add_or_update_transport(accid, param)
        else:
            qr = C.CUENTA_NUEVA_QR
            bot.logger.info("Creando cuenta nueva en el servidor: %s", qr)
            rpc.add_transport_from_qr(accid, qr)

    intentos = 3
    for i in range(1, intentos + 1):
        if _esperar_configuracion(bot, accid, configurar):
            break
        if i == intentos:
            bot.logger.error(
                "No se pudo configurar la cuenta tras %d intentos.", intentos
            )
            sys.exit(1)
        bot.logger.warning("Reintentando configuración (%d/%d) en 5s…", i + 1, intentos)
        time.sleep(5)

    # Recuperamos y publicamos las credenciales (única vía de obtenerlas)
    try:
        addr_final = rpc.get_config(accid, "addr") or addr_env
        pw_final = rpc.get_config(accid, "mail_pw") or pw_env
    except Exception:  # noqa: BLE001
        addr_final, pw_final = addr_env, pw_env
    CUENTA_RECIENTE.update({"addr": addr_final, "password": pw_final})
    _guardar_credenciales(addr_final, pw_final)
    bot.logger.info("Cuenta configurada: %s", addr_final)
    if not (addr_env and pw_env):
        # Si la creamos nosotros, estas son LAS credenciales: imprímelas
        bot.logger.info("📧 CREDENCIALES DE LA CUENTA → correo: %s", addr_final)
        bot.logger.info("🔑 CONTRASEÑA DE LA CUENTA → %s", pw_final)
    else:
        bot.logger.info(
            "🔑 La contraseña está en la variable DC_PASSWORD "
            "(también guardada en credenciales.txt)"
        )
    return accid


def _guardar_credenciales(addr: str, password: str) -> None:
    try:
        ruta = os.path.join(HOME, "credenciales.txt")
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(f"USUARIO/CORREO: {addr}\nCONTRASEÑA: {password}\n")
        os.chmod(ruta, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 2) Ciclo de vida del bot
# ---------------------------------------------------------------------------

@cli.on_init
def on_init(bot, args) -> None:
    global GAME
    store = Store(os.path.join(HOME, "xnova.db"))
    xdc_path = build_xdc(HOME, logger=bot.logger)
    GAME = GameBot(bot.rpc, bot.logger, store, xdc_path)
    _asegurar_cuenta(bot, args)


def _diagnosticar_red(bot, addr: str) -> None:
    """Comprueba desde el propio contenedor si es alcanzable el correo del bot.

    Si el contenedor no puede conectarse a IMAP/SMTP del dominio, el proceso
    sigue vivo pero nunca recibe mensajes: los clientes se quedan en
    «Estableciendo cifrado de extremo a extremo garantizado, por favor,
    espere…» porque la respuesta del bot jamás llega.
    """
    dominio = addr.split("@")[-1].strip().lower() if "@" in addr else ""
    if not dominio:
        return
    # (nombre, puerto, ¿exige handshake TLS?)
    pruebas = (
        ("IMAP 993 (TLS)", 993, True),
        ("SMTP 465 (TLS)", 465, True),
        ("SMTP 587 (STARTTLS)", 587, False),
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # solo nos importa si responde, no el cert
    fallos = 0
    for nombre, puerto, tls in pruebas:
        try:
            with socket.create_connection((dominio, puerto), timeout=8) as sock:
                if tls:
                    with ctx.wrap_socket(sock, server_hostname=dominio):
                        pass
            bot.logger.info("📡 Diagnóstico de red: %s → %s:%s OK",
                            nombre, dominio, puerto)
        except OSError as exc:
            fallos += 1
            bot.logger.error(
                "📡 Diagnóstico de red: %s → %s:%s NO ALCANZABLE (%s)",
                nombre, dominio, puerto, exc,
            )
    if fallos:
        bot.logger.error(
            "⚠️ Este servidor NO alcanza el correo de %s: el bot no podrá "
            "recibir mensajes (los clientes se quedan en «Estableciendo "
            "cifrado…»). Prueba a reiniciar; si persiste, despliega en "
            "otra plataforma (p. ej. Deplexo) o revisa la conectividad "
            "de red del panel.",
            dominio,
        )


_TICKER: dict[str, threading.Thread | None] = {"hilo": None}


def _ticker_loop(bot) -> None:
    """Latido del servidor: cada 5 s liquida el tiempo y empuja el progreso.

    Sin este latido, el estado solo se actualizaba cuando el cliente enviaba
    algo: si un empuje se perdía o el XDC era antiguo, «no se veía la
    progresión» aunque el motor avanzara. (Patrón del proyecto de
    referencia arcane15248-lang/prest1243.)
    """
    while True:
        time.sleep(5)
        try:
            if GAME:
                GAME.tick_periodico()
        except Exception:  # noqa: BLE001
            bot.logger.exception("Error en el ticker de progresión")


@cli.on_start
def on_start(bot, _args) -> None:
    """Imprime en los logs el enlace de invitación (visible en Deplexo)."""
    if _TICKER["hilo"] is None:
        _TICKER["hilo"] = threading.Thread(
            target=_ticker_loop, args=(bot,), name="xnova-ticker", daemon=True
        )
        _TICKER["hilo"].start()
    rpc = bot.rpc
    for accid in rpc.get_all_account_ids():
        if not rpc.is_configured(accid):
            continue
        try:
            enlace = rpc.get_chat_securejoin_qr_code(accid, None)
        except Exception:  # noqa: BLE001
            enlace = "(no disponible aún)"
        addr = rpc.get_config(accid, "addr") or "?"
        bot.logger.info("=" * 58)
        bot.logger.info("🚀 XNova Revive está en línea (24/7)")
        bot.logger.info("📧 Cuenta del bot: %s", addr)
        bot.logger.info("🔗 ENLACE DE INVITACIÓN DEL BOT: %s", enlace)
        bot.logger.info("💬 Ábrelo en Delta Chat / ArcaneChat para chatear")
        bot.logger.info("📂 Datos persistentes en: %s", HOME)
        bot.logger.info(
            "ℹ️ Si tu cliente se queda en «Estableciendo cifrado…»: revisa "
            "que escaneaste EL ENLACE ACTUAL de ESTA consola (los enlaces "
            "de ejecuciones anteriores ya no sirven) y vuelve a enviar "
            "/start"
        )
        bot.logger.info("=" * 58)
        threading.Thread(
            target=_diagnosticar_red,
            args=(bot, addr),
            name="diag-red",
            daemon=True,
        ).start()


# ---------------------------------------------------------------------------
# 3) Eventos
# ---------------------------------------------------------------------------

def _solo_evento(tipo):
    """Filtro RawEvent que acepta únicamente el tipo de evento indicado.

    Nota: ``RawEvent(types=...)`` no funciona con dataclasses de evento en
    deltachat2 2.58 (la unión ``EventType`` incluye ``Literal[...]``), así
    que usamos un predicado ``func``.
    """
    return events.RawEvent(func=lambda e, _t=tipo: isinstance(e, _t))


@cli.on(_solo_evento(EventTypeSecurejoinInviterProgress))
def on_securejoin(bot, accid, event) -> None:
    # progress >= 1000 ⇒ el usuario verificó el cifrado con el bot
    if int(event.progress) >= 1000 and GAME:
        GAME.on_securejoin(accid, int(event.contact_id))


@cli.on(_solo_evento(EventTypeWebxdcStatusUpdate))
def on_webxdc_update(bot, accid, event) -> None:
    if GAME:
        GAME.on_webxdc_update(accid, int(event.msg_id))


def _requiere_juego(func):
    """Envuelve un manejador para que falle con un mensaje amable si falta GAME."""

    def wrapper(bot, accid, event):
        if GAME is None:
            bot.logger.warning("GAME no inicializado; ignoro evento")
            return
        func(bot, accid, event)

    return wrapper


@cli.on(events.NewMessage(command="/start"))
@_requiere_juego
def cmd_start(bot, accid, event) -> None:
    GAME.cmd_start(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/restore"))
@cli.on(events.NewMessage(command="/xdc"))
@_requiere_juego
def cmd_restore(bot, accid, event) -> None:
    GAME.cmd_restore(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/status"))
@cli.on(events.NewMessage(command="/estado"))
@_requiere_juego
def cmd_status(bot, accid, event) -> None:
    GAME.cmd_status(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/rules"))
@cli.on(events.NewMessage(command="/reglas"))
@_requiere_juego
def cmd_reglas(bot, accid, event) -> None:
    GAME.cmd_reglas(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/help"))
@cli.on(events.NewMessage(command="/ayuda"))
@_requiere_juego
def cmd_ayuda(bot, accid, event) -> None:
    GAME.cmd_ayuda(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/invite"))
@cli.on(events.NewMessage(command="/enlace"))
@_requiere_juego
def cmd_invite(bot, accid, event) -> None:
    GAME.cmd_invite(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/ping"))
@_requiere_juego
def cmd_ping(bot, accid, event) -> None:
    GAME.cmd_ping(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/top"))
@cli.on(events.NewMessage(command="/ranking"))
@_requiere_juego
def cmd_top(bot, accid, event) -> None:
    GAME.cmd_top(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(command="/alianza"))
@_requiere_juego
def cmd_alianza(bot, accid, event) -> None:
    GAME.cmd_alianza(accid, event.msg)  # type: ignore[union-attr]


@cli.on(events.NewMessage(is_info=False))
@_requiere_juego
def on_texto(bot, accid, event) -> None:
    if bot.has_command(event.command):
        return  # lo atiende un manejador específico
    GAME.on_mensaje(accid, event.msg)  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 4) Arranque
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Directorio de datos por defecto (se respeta si el usuario pasa -c) y
    # subcomando por defecto `serve` — paneles como Wispbyte lanzan
    # `python bot.py` sin argumentos y deltabot-cli imprimiría su `usage:`
    # y saldría con código 0 (el panel lo marcaría como crash).
    from xnova.arranque import preparar_argv

    preparar_argv(sys.argv, HOME)
    # Paneles como Wispbyte instalan con `pip --prefix .local`: el binario
    # deltachat-rpc-server queda fuera del PATH y Popen fallaría con
    # FileNotFoundError. Lo localizamos y lo añadimos al PATH si hace falta.
    _rpc = asegurar_en_path()
    if _rpc:
        logging.getLogger("xnova").debug("deltachat-rpc-server en %s", _rpc)
    try:
        cli.start()
    except KeyboardInterrupt:
        logging.getLogger("xnova").info("Bot detenido por el usuario")
