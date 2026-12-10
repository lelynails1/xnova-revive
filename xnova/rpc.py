# Localización del binario `deltachat-rpc-server` en cualquier entorno.
#
# Algunos paneles de hospedaje (p. ej. Wispbyte) instalan requirements con
# `pip install --prefix .local`, lo que deja el binario en
# `<prefix>/bin/deltachat-rpc-server` FUERA del PATH. En ese caso
# `IOTransport` de deltachat2 lanza:
#   FileNotFoundError: [Errno 2] No such file or directory: 'deltachat-rpc-server'
# Este módulo lo encuentra (env → PATH → junto a los site-packages) y, si
# estaba fuera del PATH, lo añade antes de arrancar el CLI.

from __future__ import annotations

import os
import shutil
import sys

NOMBRE = "deltachat-rpc-server"
VAR_ENTORNO = ("XNOVA_RPC_SERVER", "DCHAT_RPC_SERVER")


def encontrar_rpc_server() -> str | None:
    """Devuelve la ruta del binario o None si no está en ningún sitio."""
    for var in VAR_ENTORNO:
        valor = os.environ.get(var)
        if valor and os.path.isfile(valor):
            return valor
    en_path = shutil.which(NOMBRE)
    if en_path:
        return en_path
    # Junto a los site-packages usados por Python: subimos desde
    # <prefix>/lib/pythonX.Y/site-packages hasta <prefix> y probamos
    # <ancestro>/bin/deltachat-rpc-server (vale para --prefix .local, venvs
    # y instalaciones de sistema).
    candidatos = []
    for ruta in sys.path:
        if not ruta:
            continue
        limpia = ruta.rstrip(os.sep)
        if not limpia.endswith("site-packages"):
            continue
        ancestro = os.path.dirname(limpia)
        while ancestro and ancestro != os.path.dirname(ancestro):
            candidatos.append(os.path.join(ancestro, "bin", NOMBRE))
            ancestro = os.path.dirname(ancestro)
    # Junto al intérprete en uso (venvs: <venv>/bin/python → <venv>/bin/…)
    candidatos.append(os.path.join(os.path.dirname(sys.executable), NOMBRE))
    for c in candidatos:
        if os.path.isfile(c):
            return c
    return None


def asegurar_en_path() -> str | None:
    """Asegura que `deltachat-rpc-server` sea invocable por subprocess (PATH).

    Devuelve la ruta encontrada (o None); si el binario estaba fuera del
    PATH, su directorio se prepende a `os.environ['PATH']`.
    """
    exe = encontrar_rpc_server()
    if not exe:
        return None
    dir_bin = os.path.dirname(os.path.abspath(exe))
    path = os.environ.get("PATH", "")
    if dir_bin not in path.split(os.pathsep):
        os.environ["PATH"] = dir_bin + (os.pathsep + path if path else "")
    return exe
