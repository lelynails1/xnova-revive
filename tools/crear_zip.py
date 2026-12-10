#!/usr/bin/env python3
"""Genera el ZIP completo del proyecto para subirlo a plataformas con upload.

Salida: dist/xnova-revive-deplexo.zip

Incluye todo el código, la mini-app XDC, imágenes, guías y despliegues;
excluye .git, virtualenvs, datos del bot, imágenes crudas y .env.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "dist" / "xnova-revive-deplexo.zip"

EXCLUIR_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "data",
    "dist",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
}
EXCLUIR_PREFIJOS = ("assets/_gen_",)
EXCLUIR_ARCHIVOS = {".env", ".DS_Store", "credenciales.txt"}


def excluir(ruta: Path) -> bool:
    partes = ruta.relative_to(RAIZ).parts
    if any(p in EXCLUIR_DIRS for p in partes):
        return True
    rel = ruta.relative_to(RAIZ).as_posix()
    if any(rel.startswith(p) for p in EXCLUIR_PREFIJOS):
        return True
    if ruta.name in EXCLUIR_ARCHIVOS:
        return True
    if ruta.suffix in {".pyc", ".pyo"}:
        return True
    return False


def main() -> None:
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    if SALIDA.exists():
        SALIDA.unlink()
    incluidos = 0
    with zipfile.ZipFile(SALIDA, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for ruta in sorted(RAIZ.rglob("*")):
            if ruta.is_file() and not excluir(ruta):
                zf.write(ruta, ruta.relative_to(RAIZ).as_posix())
                incluidos += 1
    tam = SALIDA.stat().st_size
    print(f"✓ {SALIDA.relative_to(RAIZ)} — {incluidos} archivos, {tam} bytes")
    # comprobación de sanidad
    with zipfile.ZipFile(SALIDA) as zf:
        nombres = set(zf.namelist())
        for obligatorio in (
            "bot.py",
            "requirements.txt",
            "deplexo.yaml",
            "Dockerfile",
            "start.sh",
            "webxdc/index.html",
            "webxdc/manifest.toml",
            "xnova/game.py",
            "docs/GUIA_02_DESPLIEGUE_DEPLEXO.md",
            "docs/GUIA_03_DESPLIEGUE_WISPBYTE.md",
        ):
            assert obligatorio in nombres, f"falta {obligatorio} en el ZIP"
        assert zf.testzip() is None
    print("Contenido verificado ✔")


if __name__ == "__main__":
    main()
