# Normalización de argv para paneles que lanzan el bot sin subcomando.
#
# Wispbyte (y otros) ejecutan tal cual `python bot.py` mediante su variable
# PY_FILE. deltabot-cli exige un subcomando (`serve`, `link`, …) y si falta
# imprime el `usage:` y sale con código 0 → el panel lo marca como crash.
# Aquí se añade `-c <HOME>` (si el usuario no indicó carpeta de datos) y se
# asume `serve` como subcomando por defecto.

from __future__ import annotations

SUBCOMANDOS = (
    "init",
    "config",
    "import",
    "export",
    "serve",
    "link",
    "admin",
    "list",
    "remove",
)


def preparar_argv(argv: list[str], home: str) -> list[str]:
    """Devuelve `argv` (mutándolo en sitio) lista para `cli.start()`.

    - Inserta `-c <home>` al inicio de los argumentos si no hay
      `--config-dir` / `-c`.
    - Añade `serve` al final si no aparece ningún subcomando.
    """
    if not any(
        a in ("-c", "--config-dir") or a.startswith("--config-dir=")
        for a in argv[1:]
    ):
        argv[1:1] = ["-c", home]
    if not any(a in SUBCOMANDOS for a in argv[1:]):
        argv.append("serve")
    return argv


__all__ = ["SUBCOMANDOS", "preparar_argv"]
