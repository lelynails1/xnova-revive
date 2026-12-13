"""Configuración, rutas y textos del bot XNova Revive."""

from __future__ import annotations

import os
from pathlib import Path

# Raíz del repositorio (donde vive bot.py)
RAIZ = Path(__file__).resolve().parent.parent
WEBXDC_DIR = RAIZ / "webxdc"
ASSETS_DIR = RAIZ / "assets"


def cargar_env(ruta: str | None = None) -> None:
    """Carga un archivo .env (sintaxis KEY=VALUE) sin sobreescribir el entorno."""
    ruta = ruta or str(RAIZ / ".env")
    try:
        with open(ruta, encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                clave, _, valor = linea.partition("=")
                clave = clave.strip()
                valor = valor.strip().strip('"').strip("'")
                if clave and clave not in os.environ:
                    os.environ[clave] = valor
    except FileNotFoundError:
        pass


# El .env local se carga ANTES de leer las variables de configuración
cargar_env()

# Servidor chatmail de ArcaneChat: creación anónima de cuentas vía GET /new
CUENTA_NUEVA_QR = os.environ.get("DC_ACCOUNT_QR", "DCACCOUNT:https://arcanechat.me/new")
SERVIDOR = "arcanechat.me"

BOT_NOMBRE = os.environ.get("XNOVA_BOT_NAME", "XNova Revive 🚀")
BOT_ESTADO = os.environ.get(
    "XNOVA_BOT_STATUS",
    "Bot oficial de XNova Revive: construye tu imperio desde el chat. Envía /start",
)


def resolver_home() -> str:
    """Directorio de datos del bot (cuenta, base de datos, XDC compilado).

    Prioridad:
    1. ``XNOVA_HOME`` (variable de entorno)
    2. ``/data`` si existe y es escribible (Deplexo monta aquí el volumen)
    3. ``./data`` junto al código (Wispbyte, Docker, local)
    """
    env = os.environ.get("XNOVA_HOME")
    if env:
        try:
            os.makedirs(env, exist_ok=True)
            if os.access(env, os.W_OK):
                return env
        except OSError:
            pass  # p. ej. XNOVA_HOME=/data en un contenedor sin ese volumen
    if os.path.isdir("/data") and os.access("/data", os.W_OK):
        return "/data"
    local = RAIZ / "data"
    os.makedirs(local, exist_ok=True)
    return str(local)


def texto_bienvenida(nombre: str = "") -> str:
    quien = f", {nombre}" if nombre else ""
    return (
        f"🚀 ¡Bienvenido a XNova Revive{quien}!\n"
        "\n"
        "Eres el comandante de un planeta en el espacio. Estas son las reglas:\n"
        "\n"
        "1️⃣ Construye minas y plantas para producir recursos.\n"
        "2️⃣ Mejora el Centro de Investigación y desbloquea tecnologías.\n"
        "3️⃣ Construye naves en el Astillero y lanza expediciones.\n"
        "4️⃣ Respeta a los demás jugadores: sin ataques ni spam.\n"
        "5️⃣ Usa los comandos del bot; el juego se juega desde el XDC.\n"
        "\n"
        "Para iniciar tu imperio y recibir el XDC del juego envía:\n"
        "▶️ /start"
    )


def texto_ayuda() -> str:
    return (
        "🤖 Comandos de XNova Revive:\n"
        "\n"
        "/start — Crea tu imperio y te envía el XDC del juego\n"
        "/restore — Restaura el XDC si lo perdiste (/xdc)\n"
        "/status — Resumen de tu imperio en texto (/estado)\n"
        "/rules — Reglas del juego (/reglas)\n"
        "/invite — Enlace de invitación para invitar a amigos (/enlace)\n"
        "/top — Ranking de imperios (/ranking)\n"
        "/alianza [crear|unirse|salir] <nombre> — Gestión de alianzas\n"
        "/ping — Comprueba que el bot está vivo\n"
        "/help — Esta ayuda\n"
        "\n"
        "💡 Todo lo demás (construir, investigar, naves, flotas, colonias, "
        "ataques, espionaje, misiles, restos y luna) se hace tocando los "
        "botones del XDC dentro de este chat."
    )


def texto_reglas() -> str:
    return (
        "📜 Reglas de XNova Revive:\n"
        "\n"
        "1️⃣ Un imperio por jugador; prohibido el uso compartido de cuentas.\n"
        "2️⃣ Prohibido el spam, el abuso de errores y el ataque a otros jugadores.\n"
        "3️⃣ Los recursos se producen solos mientras el bot esté en línea.\n"
        "4️⃣ Si pierdes el XDC usa /restore para recuperarlo (tu imperio se conserva).\n"
        "5️⃣ Los administradores pueden suspender cuentas que rompan las reglas.\n"
        "\n"
        "¿Listo? Envía /start y conviértete en leyenda interestelar. 🌌"
    )


TEXTO_BIENVENIDA_XDC = (
    "🎮 ¡Tu imperio te espera! Aquí tienes el XDC de XNova Revive.\n"
    "Toca el archivo para abrir el juego: construye, investiga y lanza "
    "expediciones sin salir del chat.\n"
    "Si algún día lo pierdes, usa /restore para recuperarlo. ¡Buena suerte, "
    "comandante! 🚀"
)
