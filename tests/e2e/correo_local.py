"""Servidor de correo LOCAL para la prueba E2E (sin red externa).

Compone:

- N instancias de IMAP con ``pymap`` (una por cuenta, backend dict en
  memoria), cada una con su propio usuario y buzón INBOX.
- Un servidor SMTP con ``aiosmtpd`` (AUTH PLAIN) que enruta cada mensaje
  recibido al IMAP del destinatario mediante APPEND (imaplib).

Así dos cuentas Delta Chat reales (el bot y el jugador de prueba) intercambian
mensajes de verdad sobre 127.0.0.1, sin tocar arcanechat.me.
"""

from __future__ import annotations

import asyncio
import imaplib
import subprocess
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PYMAP = RAIZ / ".venv" / "bin" / "pymap"

# correo -> (contraseña, puerto IMAP local)
USUARIOS: dict[str, tuple[str, int]] = {
    "bot@xnova.test": ("bot-e2e-pass", 1143),
    "jugador@xnova.test": ("jugador-e2e-pass", 1144),
    "amigo@xnova.test": ("amigo-e2e-pass", 1145),
}
SMTP_PORT = 2587


def _entregar(imap_port: int, datos: bytes) -> None:
    """APPEND sincrónico al INBOX del usuario dueño de ese puerto."""
    usuario = next(u for u, (_pw, pu) in USUARIOS.items() if pu == imap_port)
    im = imaplib.IMAP4("127.0.0.1", imap_port)
    try:
        im.login(usuario, USUARIOS[usuario][0])
        im.append("INBOX", None, None, datos)
    finally:
        im.logout()


class Puente:
    """Handler de aiosmtpd: valida remitentes locales y enruta por destinatario."""

    async def handle_RCPT(self, server, session, envelope, address, options):  # noqa: N802
        if address.lower() in USUARIOS:
            envelope.rcpt_tos.append(address)
            return "250 OK"
        return "550 destinatario desconocido"

    async def handle_DATA(self, server, session, envelope):  # noqa: N802
        datos = bytes(envelope.content)
        bucle = asyncio.get_running_loop()
        errores: list[str] = []
        for rcpt in list(envelope.rcpt_tos):
            puerto = USUARIOS[rcpt.lower()][1]
            try:
                await bucle.run_in_executor(None, _entregar, puerto, datos)
            except Exception as exc:  # noqa: BLE001
                errores.append(f"{rcpt}: {exc}")
        if errores:
            return "451 " + "; ".join(errores)
        return "250 Mensaje entregado"


def _auth_cb(mechanism, login, password):
    """Callback síncrono de aiosmtpd: AUTH PLAIN recibe (mechanism, login, password)."""
    try:
        if isinstance(login, bytes):
            login = login.decode()
        if isinstance(password, bytes):
            password = password.decode()
    except Exception:  # noqa: BLE001
        return None
    esperada = USUARIOS.get(login)
    if esperada and esperada[0] == password:
        return login
    return None


class CorreoLocal:
    """Levanta IMAP (pymap ×N) + SMTP (aiosmtpd) en localhost."""

    def __init__(self) -> None:
        self._pymaps: list[subprocess.Popen] = []
        self._smtp = None

    def arrancar(self, log_dir: Path | None = None) -> None:
        from aiosmtpd.controller import Controller

        log_dir = log_dir or Path("/tmp/xnova-e2e")
        log_dir.mkdir(parents=True, exist_ok=True)

        for addr, (pw, puerto) in USUARIOS.items():
            log = open(log_dir / f"pymap-{puerto}.log", "ab")
            proc = subprocess.Popen(
                [
                    str(PYMAP),
                    "--port",
                    str(puerto),
                    "dict",
                    "--demo-user",
                    addr,
                    "--demo-password",
                    pw,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            self._pymaps.append(proc)

        # Esperar a que todos los IMAP respondan
        limite = time.time() + 20
        pendientes = dict(USUARIOS)
        while pendientes and time.time() < limite:
            for addr in list(pendientes):
                puerto = USUARIOS[addr][1]
                try:
                    im = imaplib.IMAP4("127.0.0.1", puerto, timeout=2)
                    im.login(addr, USUARIOS[addr][0])
                    im.select("INBOX")
                    im.logout()
                    del pendientes[addr]
                except Exception:  # noqa: BLE001
                    time.sleep(0.3)
        if pendientes:
            raise RuntimeError(f"IMAP no arrancó: {list(pendientes)}")

        self._smtp = Controller(
            Puente(),
            hostname="127.0.0.1",
            port=SMTP_PORT,
            auth_require_tls=False,
            auth_callback=_auth_cb,
        )
        self._smtp.start()

    def detener(self) -> None:
        if self._smtp is not None:
            try:
                self._smtp.stop()
            except Exception:  # noqa: BLE001
                pass
        for proc in self._pymaps:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        for proc in self._pymaps:
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                proc.kill()
