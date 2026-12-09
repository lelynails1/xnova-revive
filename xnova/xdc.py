"""Compilación del mini-app XDC a partir de la carpeta ``webxdc/``.

El formato .xdc es un ZIP que debe contener al menos ``index.html`` y
``manifest.toml`` (según el núcleo de Delta Chat/ArcaneChat). Este módulo
empaqueta la carpeta en ``<home>/xnova.xdc`` cada vez que arranca el bot,
así que cualquier cambio en ``webxdc/`` se refleja sin pasos extra.
"""

from __future__ import annotations

import logging
import os
import zipfile
from pathlib import Path

from .config import WEBXDC_DIR

# Límite recomendado de Delta Chat para un .xdc (640 KiB)
LIMITE_XDC = 655360


def build_xdc(home: str, logger: logging.Logger | None = None, force: bool = True) -> str:
    """Genera ``<home>/xnova.xdc`` y devuelve su ruta absoluta."""
    origen = Path(WEBXDC_DIR)
    if not (origen / "index.html").is_file():
        raise FileNotFoundError(f"Falta index.html en {origen}")
    destino = Path(home) / "xnova.xdc"
    destino.parent.mkdir(parents=True, exist_ok=True)

    if not force and destino.is_file():
        return str(destino)

    tmp = destino.with_suffix(".xdc.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for ruta in sorted(origen.rglob("*")):
            if ruta.is_file() and not ruta.name.startswith("."):
                zf.write(ruta, ruta.relative_to(origen).as_posix())
    os.replace(tmp, destino)

    tam = destino.stat().st_size
    if logger:
        logger.info("XDC generado: %s (%d bytes)", destino, tam)
    if tam >= LIMITE_XDC:
        if logger:
            logger.warning(
                "El XDC supera el tamaño recomendado (%d >= %d)", tam, LIMITE_XDC
            )
    validar_xdc(str(destino))
    return str(destino)


def validar_xdc(ruta: str) -> None:
    """Comprueba que el XDC cumple el formato mínimo."""
    with zipfile.ZipFile(ruta) as zf:
        nombres = set(zf.namelist())
        if "index.html" not in nombres:
            raise ValueError("El XDC no contiene index.html")
        if "manifest.toml" not in nombres:
            raise ValueError("El XDC no contiene manifest.toml")
        malo = zf.testzip()
        if malo:
            raise ValueError(f"Entrada corrupta en el XDC: {malo}")
        manifest = zf.read("manifest.toml").decode("utf-8", "replace")
        if "name" not in manifest:
            raise ValueError("manifest.toml sin campo name")
