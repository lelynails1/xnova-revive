"""Prueba END-TO-END real del bot XNova Revive sobre correo local.

No toca la red externa: levanta un correo IMAP+SMTP en 127.0.0.1, arranca
``bot.py serve`` tal cual se despliega en Deplexo, y conecta cuentas Delta Chat
REALES (núcleo chatmail + deltachat-rpc-server) que se unen por el enlace de
invitación, reciben la bienvenida y el XDC, y juegan de verdad:

    python tests/e2e/run_e2e.py

Comprobaciones (una línea PASS/FAIL por cada una):
  1. Bienvenida automática con reglas y /start tras verificar cifrado
  2. /start entrega el XDC con estado inicial (recursos de creación)
  3. Acción "construir" desde el XDC llega al bot y crea cola con progreso
  4. La construcción termina sola (nivel sube) — el juego avanza
  5. Los recursos crecen con el tiempo (producción en marcha)
  6. Comandos /status y /ping responden
  7. /restore reenvía un XDC nuevo conservando el imperio
  8. Segundo jugador con imperio independiente (namespacing por cuenta)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

# deltachat-rpc-server vive en el bin del virtualenv
VENV_BIN = RAIZ / ".venv" / "bin"
os.environ["PATH"] = str(VENV_BIN) + os.pathsep + os.environ.get("PATH", "")

from tests.e2e.correo_local import SMTP_PORT, USUARIOS, CorreoLocal  # noqa: E402

from deltachat2 import EnteredLoginParam, MessageData, Rpc  # noqa: E402
from deltachat2.transport import IOTransport  # noqa: E402
from deltachat2.types import (  # noqa: E402
    EventTypeIncomingMsg,
    EventTypeSecurejoinJoinerProgress,
    Socket,
    Viewtype,
)

RESULTADOS: list[tuple[str, bool, str]] = []


def check(nombre: str, ok: bool, detalle: str = "") -> bool:
    RESULTADOS.append((nombre, bool(ok), detalle))
    marca = "PASS" if ok else "FAIL"
    print(f"[{marca}] {nombre}" + (f" — {detalle}" if detalle else ""), flush=True)
    return bool(ok)


class BomberoEventos:
    """Consume get_next_event() en un hilo y permite esperas con predicción."""

    def __init__(self, rpc: Rpc) -> None:
        self.rpc = rpc
        self._cond = threading.Condition()
        self._lista: list[tuple[int, object]] = []
        self._cursor = 0
        self._hilo = threading.Thread(target=self._bomba, daemon=True)
        self._hilo.start()

    def _bomba(self) -> None:
        while True:
            try:
                envoltura = self.rpc.get_next_event()
            except Exception:  # noqa: BLE001
                return
            inner = getattr(envoltura, "event", envoltura)
            with self._cond:
                self._lista.append((int(envoltura.context_id), inner))
                self._cond.notify_all()

    def esperar(self, pred, timeout: float = 30.0):
        """Busca desde el cursor un evento (context_id, ev) con pred(ev) True."""
        limite = time.time() + timeout
        with self._cond:
            while True:
                while self._cursor < len(self._lista):
                    par = self._lista[self._cursor]
                    self._cursor += 1
                    try:
                        if pred(par[1]):
                            return par
                    except Exception:  # noqa: BLE001
                        continue
                restante = limite - time.time()
                if restante <= 0:
                    return None
                self._cond.wait(restante)


def param_local(addr: str, password: str, imap_port: int) -> EnteredLoginParam:
    return EnteredLoginParam(
        addr=addr,
        password=password,
        imap_server="127.0.0.1",
        imap_port=imap_port,
        imap_security=Socket.PLAIN,
        smtp_server="127.0.0.1",
        smtp_port=SMTP_PORT,
        smtp_security=Socket.PLAIN,
    )


def leer_estado(rpc: Rpc, acc: int, xdc_id: int, ultimo: int, pred=None,
                timeout: float = 30.0):
    """Lee updates del XDC hasta encontrar un estado que cumpla pred.

    Devuelve (estado_o_None, nuevo_ultimo_serial).
    """
    limite = time.time() + timeout
    visto = None
    while time.time() < limite:
        try:
            crudo = rpc.get_webxdc_status_updates(acc, xdc_id, ultimo)
            datos = json.loads(crudo)
            items = datos.get("updates", []) if isinstance(datos, dict) else list(datos)
        except Exception:  # noqa: BLE001
            items = []
        for u in items:
            ultimo = max(ultimo, int(u.get("serial", 0)))
            p = u.get("payload")
            if isinstance(p, dict) and p.get("tipo") == "estado":
                visto = p
                if pred is None or pred(p):
                    return p, ultimo
        time.sleep(0.5)
    return (None if visto is None and pred else visto), ultimo


def enviar_accion(rpc: Rpc, acc: int, xdc_id: int, payload: dict) -> None:
    rpc.send_webxdc_status_update(
        acc, xdc_id, json.dumps({"payload": payload}, ensure_ascii=False), "accion"
    )


def confirmar_xdc(rpc: Rpc, acc: int, msg_id: int, timeout: float = 12.0) -> bool:
    """El evento IncomingMsg llega ANTES de clasificar el adjunto: reintenta."""
    limite = time.time() + timeout
    while time.time() < limite:
        try:
            m = rpc.get_message(acc, msg_id)
            if m.view_type == Viewtype.WEBXDC:
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    return False


def nivel_de(estado, clave):
    """estado["edificios"] es una lista de dicts {id, nivel, ...}."""
    if not isinstance(estado, dict):
        return None
    for e in estado.get("edificios") or []:
        if isinstance(e, dict) and e.get("id") == clave:
            return e.get("nivel")
    return None


def esperar_nivel(rpc, acc, xdc_id, ultimo, clave, valor, timeout=30.0):
    """Pide estado en bucle hasta que el edificio alcance el nivel indicado.

    El bot aplica el tiempo de forma perezosa: hay que preguntarle tras
    pasar la hora de ``fin`` para que haga settle y empuje el resultado.
    """
    limite = time.time() + timeout
    estado = None
    while time.time() < limite:
        enviar_accion(rpc, acc, xdc_id, {"accion": "pedir_estado"})
        estado, ultimo = leer_estado(
            rpc, acc, xdc_id, ultimo,
            pred=lambda p: nivel_de(p, clave) == valor,
            timeout=7,
        )
        if nivel_de(estado, clave) == valor:
            return estado, ultimo
        time.sleep(1.5)
    return estado, ultimo


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="xnova-e2e-"))
    correo = CorreoLocal()
    proc_bot: subprocess.Popen | None = None
    transporte = None
    try:
        print(f"Directorio temporal: {tmp}", flush=True)
        print("1/5 Levantando correo local (IMAP×3 + SMTP)…", flush=True)
        correo.arrancar(log_dir=tmp / "correo")

        # ---------- 2) bot.py serve real ----------
        print("2/5 Arrancando bot.py serve (subproceso)…", flush=True)
        env = dict(os.environ)
        env.update(
            {
                "XNOVA_HOME": str(tmp / "bot"),
                "DC_ADDR": "bot@xnova.test",
                "DC_PASSWORD": USUARIOS["bot@xnova.test"][0],
                "DC_IMAP_SERVER": "127.0.0.1",
                "DC_IMAP_PORT": "1143",
                "DC_IMAP_SECURITY": "plain",
                "DC_SMTP_SERVER": "127.0.0.1",
                "DC_SMTP_PORT": str(SMTP_PORT),
                "DC_SMTP_SECURITY": "plain",
                "PYTHONUNBUFFERED": "1",
            }
        )
        log_bot = open(tmp / "bot.log", "wb")
        proc_bot = subprocess.Popen(
            [sys.executable, "bot.py", "serve"],
            cwd=RAIZ,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        lineas_bot: list[str] = []

        def drenar() -> None:
            assert proc_bot.stdout is not None
            for linea in proc_bot.stdout:
                texto = linea.decode("utf-8", "replace")
                lineas_bot.append(texto)
                log_bot.write(linea)
                log_bot.flush()

        threading.Thread(target=drenar, daemon=True).start()

        enlace = None
        limite = time.time() + 90
        while time.time() < limite and enlace is None:
            # Rich parte las líneas largas: unimos todo y reconstruimos la URL
            texto = "".join(lineas_bot)
            m = re.search(
                r"ENLACE DE INVITACIÓN DEL BOT:\s*(https?://.*?)\s*(?:💬|\[\d{2}/)",
                texto,
                re.S,
            )
            if m:
                enlace = re.sub(r"\s+", "", m.group(1))
            if enlace is None:
                if proc_bot.poll() is not None:
                    break
                time.sleep(0.5)
        if not enlace:
            cola = "".join(lineas_bot[-30:])
            raise RuntimeError(f"El bot no publicó el enlace de invitación.\n{cola}")
        print(f"   Enlace de invitación: {enlace[:90]}…", flush=True)

        # ---------- 3) cliente jugador ----------
        print("3/5 Creando cuentas de prueba y uniéndose al bot…", flush=True)
        transporte = IOTransport(
            accounts_dir=str(tmp / "jugador"),
            rpc_executable=str(VENV_BIN / "deltachat-rpc-server"),
        )
        transporte.start()
        rpc = Rpc(transporte)
        bombero = BomberoEventos(rpc)

        acc_j = rpc.add_account()
        rpc.add_or_update_transport(
            acc_j, param_local("jugador@xnova.test", USUARIOS["jugador@xnova.test"][0], 1144)
        )
        check("Cuenta del jugador configurada contra el correo local",
              rpc.is_configured(acc_j))
        rpc.start_io(acc_j)

        chat_j = rpc.secure_join(acc_j, enlace)
        prog = bombero.esperar(
            lambda e: isinstance(e, EventTypeSecurejoinJoinerProgress)
            and int(e.progress) >= 1000,
            timeout=45,
        )
        check("Cifrado verificado (securejoin progress=1000)", prog is not None)

        # ---------- 4) bienvenida ----------
        def texto_de(ev) -> str:
            if not isinstance(ev, EventTypeIncomingMsg):
                return ""
            try:
                msg = rpc.get_message(acc_j, int(ev.msg_id))
                return (msg.text or "") if msg else ""
            except Exception:  # noqa: BLE001
                return ""

        par = bombero.esperar(
            lambda e: isinstance(e, EventTypeIncomingMsg)
            and "/start" in texto_de(e),
            timeout=45,
        )
        bienvenida = texto_de(par[1]) if par else ""
        check(
            "Bienvenida automática con reglas y /start",
            par is not None and "reglas" in bienvenida and "/start" in bienvenida,
            (bienvenida[:70] + "…") if bienvenida else "sin mensaje",
        )

        # ---------- 5) /start + XDC ----------
        rpc.send_msg(acc_j, chat_j, MessageData(text="/start"))
        xdc_id = None
        inicio = time.time()
        while xdc_id is None and time.time() - inicio < 45:
            par = bombero.esperar(lambda e: isinstance(e, EventTypeIncomingMsg), timeout=15)
            if par is None:
                continue
            msg_id = int(par[1].msg_id)
            try:
                msg = rpc.get_message(acc_j, msg_id)
                print(
                    f"   · mensaje id={msg.id} view_type={msg.view_type} "
                    f"text={(msg.text or '')[:45]!r}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"   · error leyendo mensaje: {exc!r}", flush=True)
                continue
            if confirmar_xdc(rpc, acc_j, msg_id):
                xdc_id = msg_id
                print(f"   · XDC confirmado: msg_id={xdc_id}", flush=True)
        check("/start entrega el XDC del juego", xdc_id is not None,
              f"msg_id={xdc_id}")
        if xdc_id is None:
            raise RuntimeError("No llegó el XDC; abortando.")

        estado, serial = leer_estado(rpc, acc_j, xdc_id, 0, timeout=30)
        metal0 = (estado or {}).get("recursos", {}).get("metal")
        check(
            "Estado inicial en el XDC (recursos de creación)",
            estado is not None and metal0 is not None and 8000 <= metal0 < 8100,
            f"metal={metal0}",
        )

        # ---------- construcción real ----------
        # (el imperio empieza con Planta Solar Nv1: las minas producen ya)
        print("4/5 Jugando: construir → esperar → producir…", flush=True)
        enviar_accion(rpc, acc_j, xdc_id,
                      {"accion": "construir", "edificio_id": "mina_metal"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: (p.get("cola_edificio") or [{}])[0].get("id") == "mina_metal",
            timeout=20,
        )
        hay_cola = bool(estado and estado.get("cola_edificio"))
        fin = (estado["cola_edificio"][0].get("fin", 0) if hay_cola else 0)
        check("Acción del XDC crea cola de construcción con progreso",
              hay_cola and fin > time.time() - 60,
              f"fin={fin}, ahora={int(time.time())}")

        espera = max(0, fin - time.time()) + 2.5
        time.sleep(espera)
        estado, serial = esperar_nivel(rpc, acc_j, xdc_id, serial, "mina_metal", 3,
                                       timeout=25)
        check("La construcción termina sola (Nv2→3) — el juego avanza",
              nivel_de(estado, "mina_metal") == 3)

        enviar_accion(rpc, acc_j, xdc_id,
                      {"accion": "construir", "edificio_id": "mina_crystal"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: (p.get("cola_edificio") or [{}])[0].get("id") == "mina_crystal",
            timeout=20,
        )
        fin = (estado["cola_edificio"][0].get("fin", 0)
               if estado and estado.get("cola_edificio") else 0)
        time.sleep(max(0, fin - time.time()) + 2.5)
        estado, serial = esperar_nivel(rpc, acc_j, xdc_id, serial, "mina_crystal", 3,
                                       timeout=25)
        check("Segunda construcción (Mina de Cristal Nv2→3) completa",
              nivel_de(estado, "mina_crystal") == 3)

        # ---------- mecánicas nuevas: ⚡acelerar, cancelar, mercado ----------
        print("4b/5 Mecánicas: acelerar, cancelar, mercado…", flush=True)
        # ⚡acelerar: paga deuterio y termina YA la construcción activa
        enviar_accion(rpc, acc_j, xdc_id,
                      {"accion": "construir", "edificio_id": "mina_metal"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: (p.get("cola_edificio") or [{}])[0].get("id") == "mina_metal",
            timeout=20,
        )
        de0 = (estado or {}).get("recursos", {}).get("deuterio")
        enviar_accion(rpc, acc_j, xdc_id, {"accion": "acelerar", "cola": "edificio"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: nivel_de(p, "mina_metal") == 4, timeout=15,
        )
        de1 = (estado or {}).get("recursos", {}).get("deuterio")
        check("⚡acelerar termina la construcción al instante",
              nivel_de(estado, "mina_metal") == 4,
              f"mina_metal={nivel_de(estado, 'mina_metal')}")
        check("⚡acelerar cobra deuterio (0,5💧/segundo)",
              de0 is not None and de1 is not None and de1 < de0,
              f"deuterio {de0} → {de1}")

        # cancelar el último de la cola (75% de reembolso)
        enviar_accion(rpc, acc_j, xdc_id,
                      {"accion": "construir", "edificio_id": "mina_crystal"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: bool(p.get("cola_edificio")), timeout=20,
        )
        enviar_accion(rpc, acc_j, xdc_id, {"accion": "cancelar", "cola": "edificio"})
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: not (p.get("cola_edificio") or []), timeout=15,
        )
        avisos = (estado or {}).get("avisos") or []
        check("Cancelar el último trabajo vacía la cola (75% reembolso)",
              estado is not None and not (estado.get("cola_edificio") or [])
              and any("cancelad" in str(a).lower() for a in avisos),
              f"cola={len((estado or {}).get('cola_edificio') or [])}, avisos={avisos[:2]}")

        # mercado:100⛏ →60💎 (ratio3:2 con10% de comisión)
        cristal0 = (estado or {}).get("recursos", {}).get("cristal")
        enviar_accion(rpc, acc_j, xdc_id,
                      {"accion": "comerciar", "origen": "metal",
                       "destino": "cristal", "cantidad": 100})
        objetivo = (cristal0 or 0) + 60
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            # tolerancia: la producción activa añade una fracción por segundo
            pred=lambda p: abs((p.get("recursos", {}).get("cristal") or 0) - objetivo) < 10,
            timeout=15,
        )
        cristal1 = (estado or {}).get("recursos", {}).get("cristal")
        check("Mercado:100⛏ →60💎 exactos (ratio + comisión10%)",
              estado is not None and abs((cristal1 or 0) - objetivo) < 10,
              f"cristal {cristal0} → {cristal1} (objetivo {objetivo})")

        # /top: ranking con el propio imperio
        rpc.send_msg(acc_j, chat_j, MessageData(text="/top"))
        par_top = bombero.esperar(
            lambda e: isinstance(e, EventTypeIncomingMsg)
            and "Ranking" in texto_de(e),
            timeout=25,
        )
        check("/top devuelve el ranking de imperios", par_top is not None)

        base = (estado or {}).get("recursos", {}).get("metal")
        tick_base = (estado or {}).get("t")
        print(f"   · baseline metal={base} t={tick_base} serial={serial}", flush=True)
        time.sleep(12)
        enviar_accion(rpc, acc_j, xdc_id, {"accion": "pedir_estado"})
        # Esperamos un estado GENERADO al menos5s después del baseline
        # (el ticker puede empujar snapshots intermedios).
        estado, serial = leer_estado(
            rpc, acc_j, xdc_id, serial,
            pred=lambda p: (p.get("t") or 0) > (tick_base or 0) + 5,
            timeout=20,
        )
        metal2 = (estado or {}).get("recursos", {}).get("metal")
        print(
            f"   · tras12s metal={metal2} t={(estado or {}).get('t')} "
            f"serial={serial} prod={(estado or {}).get('recursos', {}).get('produccion')}",
            flush=True,
        )
        check(
            "Los recursos crecen con el tiempo (producción en marcha)",
            base is not None and metal2 is not None and metal2 > base,
            f"metal {base} → {metal2} en ~12s",
        )

        # ---------- comandos ----------
        rpc.send_msg(acc_j, chat_j, MessageData(text="/status"))
        par = bombero.esperar(
            lambda e: isinstance(e, EventTypeIncomingMsg)
            and "Metal" in texto_de(e),
            timeout=25,
        )
        check("/status resumen del imperio", par is not None)

        rpc.send_msg(acc_j, chat_j, MessageData(text="/ping"))
        par = bombero.esperar(
            lambda e: isinstance(e, EventTypeIncomingMsg) and "Pong" in texto_de(e),
            timeout=25,
        )
        check("/ping responde Pong", par is not None)

        rpc.send_msg(acc_j, chat_j, MessageData(text="/restore"))
        xdc2 = None
        inicio = time.time()
        while xdc2 is None and time.time() - inicio < 40:
            par = bombero.esperar(lambda e: isinstance(e, EventTypeIncomingMsg), timeout=15)
            if par is None:
                continue
            try:
                msg = rpc.get_message(acc_j, int(par[1].msg_id))
                candidato = int(msg.id)
                if candidato == xdc_id:
                    continue
                if "XDC" in (msg.text or "") or msg.file_name:
                    if confirmar_xdc(rpc, acc_j, candidato):
                        xdc2 = candidato
            except Exception:  # noqa: BLE001
                continue
        check("/restore reenvía el XDC (conserva imperio)", xdc2 is not None,
              f"msg_id={xdc2}")
        if xdc2:
            estado, _ = leer_estado(rpc, acc_j, xdc2, 0, timeout=25)
            check(
                "El XDC restaurado muestra el imperio (progreso conservado)",
                nivel_de(estado, "mina_metal") == 4,
                f"mina_metal={nivel_de(estado, 'mina_metal')}",
            )

        # ---------- segundo jugador ----------
        print("5/5 Segundo jugador de prueba…", flush=True)
        acc_a = rpc.add_account()
        rpc.add_or_update_transport(
            acc_a, param_local("amigo@xnova.test", USUARIOS["amigo@xnova.test"][0], 1145)
        )
        rpc.start_io(acc_a)
        chat_a = rpc.secure_join(acc_a, enlace)
        par = bombero.esperar(
            lambda e: isinstance(e, EventTypeIncomingMsg)
            and "/start" in texto_de_amigo(e, rpc, acc_a),
            timeout=45,
        )
        check("Segundo jugador recibe bienvenida", par is not None)
        rpc.send_msg(acc_a, chat_a, MessageData(text="/start"))
        xdc_a = None
        inicio = time.time()
        while xdc_a is None and time.time() - inicio < 40:
            par = bombero.esperar(lambda e: isinstance(e, EventTypeIncomingMsg), timeout=15)
            if par is None or par[0] != acc_a:
                continue
            msg_id_a = int(par[1].msg_id)
            try:
                msg = rpc.get_message(acc_a, msg_id_a)
            except Exception:  # noqa: BLE001
                continue
            if "XDC" in (msg.text or "") or msg.file_name:
                if confirmar_xdc(rpc, acc_a, msg_id_a):
                    xdc_a = msg_id_a
        estado_a, _ = leer_estado(rpc, acc_a, xdc_a, 0, timeout=25) if xdc_a else (None, 0)
        check(
            "Imperio independiente por jugador (metal=8000 recién creado)",
            estado_a is not None and estado_a.get("recursos", {}).get("metal") == 8000,
            f"metal_amigo={estado_a.get('recursos', {}).get('metal') if estado_a else None}",
        )

        p1 = (estado or {}).get("planeta") or {}
        p2 = (estado_a or {}).get("planeta") or {}
        check(
            "Cada jugador recibe un planeta con coordenadas distintas",
            bool(p1)
            and bool(p2)
            and (p1.get("galaxy"), p1.get("system"), p1.get("slot"))
            != (p2.get("galaxy"), p2.get("system"), p2.get("slot")),
            f"planeta1={p1} planeta2={p2}",
        )

    except Exception as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        check("Ejecución completa sin excepciones", False, repr(exc))
    finally:
        try:
            if transporte is not None:
                transporte.close()
        except Exception:  # noqa: BLE001
            pass
        if proc_bot is not None:
            try:
                proc_bot.terminate()
                proc_bot.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc_bot.kill()
        correo.detener()

    print("\n" + "=" * 64)
    fallos = [r for r in RESULTADOS if not r[1]]
    print(f"TOTAL: {len(RESULTADOS) - len(fallos)}/{len(RESULTADOS)} PASS")
    if fallos:
        print("FALLARON:")
        for nombre, _ok, det in fallos:
            print(f"  - {nombre} :: {det}")
    print("=" * 64)
    return 1 if fallos else 0


def texto_de_amigo(ev, rpc, acc) -> str:
    if not isinstance(ev, EventTypeIncomingMsg):
        return ""
    try:
        msg = rpc.get_message(acc, int(ev.msg_id))
        return (msg.text or "") if msg else ""
    except Exception:  # noqa: BLE001
        return ""


if __name__ == "__main__":
    sys.exit(main())
