"""Persistencia del bot: SQLite sencillo y robusto.

- ``jugadores``: un registro por chat (cada chat con el bot es un imperio).
- ``instancias``: mensajes XDC vinculados a un chat, con el último ``serial``
  procesado para no repetir acciones tras un reinicio.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS jugadores (
    chat_id     INTEGER PRIMARY KEY,
    addr        TEXT,
    nombre      TEXT,
    bienvenida  INTEGER NOT NULL DEFAULT 0,
    estado      TEXT    NOT NULL,
    creado      REAL    NOT NULL,
    actualizado REAL    NOT NULL
);
CREATE TABLE IF NOT EXISTS instancias (
    msg_id       INTEGER PRIMARY KEY,
    chat_id      INTEGER NOT NULL,
    ultimo_serial INTEGER NOT NULL DEFAULT 0,
    creado       REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_instancias_chat ON instancias(chat_id);
CREATE TABLE IF NOT EXISTS saludos (
    chat_id INTEGER PRIMARY KEY,
    ts      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS actualizaciones (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    instclave INTEGER NOT NULL,
    payload   TEXT NOT NULL,
    creado    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_actualizaciones_inst
    ON actualizaciones(instclave, id);
CREATE TABLE IF NOT EXISTS restos (
    coords  TEXT PRIMARY KEY,
    metal   REAL NOT NULL DEFAULT 0,
    cristal REAL NOT NULL DEFAULT 0
);
"""


class Store:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.executescript(SCHEMA)

    # -- jugadores ---------------------------------------------------------

    def get_jugador(self, chat_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM jugadores WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        if not row:
            return None
        return {
            "chat_id": row["chat_id"],
            "addr": row["addr"],
            "nombre": row["nombre"],
            "bienvenida": bool(row["bienvenida"]),
            "estado": json.loads(row["estado"]),
            "creado": row["creado"],
            "actualizado": row["actualizado"],
        }

    def crear_jugador(
        self, chat_id: int, addr: str, nombre: str, estado: dict[str, Any]
    ) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO jugadores "
                "(chat_id, addr, nombre, bienvenida, estado, creado, actualizado) "
                "VALUES (?, ?, ?, 0, ?, ?, ?)",
                (chat_id, addr, nombre, json.dumps(estado), now, now),
            )
        return self.get_jugador(chat_id)  # type: ignore[return-value]

    def guardar_estado(self, chat_id: int, estado: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE jugadores SET estado = ?, actualizado = ? WHERE chat_id = ?",
                (json.dumps(estado), time.time(), chat_id),
            )

    def ya_dio_bienvenida(self, chat_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM saludos WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return row is not None

    def marcar_bienvenida(self, chat_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO saludos (chat_id, ts) VALUES (?, ?)",
                (chat_id, time.time()),
            )

    def chat_tiene_jugador(self, chat_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM jugadores WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return row is not None

    def listar_chats(self) -> list[int]:
        with self._lock:
            rows = self._conn.execute("SELECT chat_id FROM jugadores").fetchall()
        return [r["chat_id"] for r in rows]

    def listar_jugadores(self) -> list[dict[str, Any]]:
        """Todos los imperios (para el ranking /top)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT chat_id, addr, nombre, estado FROM jugadores"
            ).fetchall()
        return [dict(r) for r in rows]

    # -- instancias XDC ----------------------------------------------------

    def vincular_instancia(self, msg_id: int, chat_id: int, serial: int = 0) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO instancias (msg_id, chat_id, ultimo_serial, creado) "
                "VALUES (?, ?, ?, ?)",
                (msg_id, chat_id, serial, time.time()),
            )

    def get_instancia(self, msg_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM instancias WHERE msg_id = ?", (msg_id,)
            ).fetchone()
        if not row:
            return None
        return dict(row)

    def get_ultima_instancia(self, chat_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM instancias WHERE chat_id = ? ORDER BY creado DESC LIMIT 1",
                (chat_id,),
            ).fetchone()
        return dict(row) if row else None

    def guardar_serial(self, msg_id: int, serial: int) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE instancias SET ultimo_serial = ? WHERE msg_id = ?",
                (serial, msg_id),
            )

    # -- outbox de actualizaciones XDC -------------------------------------
    #
    # Las actualizaciones de estado se encolan en SQLite y se envían con
    # reintentos (patrón del proyecto de referencia): si el envío falla
    # (límite de la cuenta, red, etc.) la UI se actualiza igualmente en el
    # siguiente flush en lugar de perder el estado.

    def encolar_actualizacion(self, instclave: int, payload: str) -> None:
        """Encola el estado más reciente de una instancia (reemplaza al anterior)."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM actualizaciones WHERE instclave = ?", (instclave,)
            )
            self._conn.execute(
                "INSERT INTO actualizaciones (instclave, payload, creado) "
                "VALUES (?, ?, ?)",
                (instclave, payload, time.time()),
            )

    def pendientes_actualizaciones(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM actualizaciones ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def marcar_actualizacion_enviada(self, update_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM actualizaciones WHERE id = ?", (update_id,)
            )

    # -- restos de batalla -------------------------------------------------

    @staticmethod
    def _coords_txt(coords: Any) -> str:
        if isinstance(coords, (list, tuple)):
            return f"{coords[0]}:{coords[1]}:{coords[2]}"
        return str(coords)

    def sumar_restos(self, coords: Any, metal: float, cristal: float) -> None:
        """Acumula un campo de restos en las coordenadas de una batalla."""
        k = self._coords_txt(coords)
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO restos (coords, metal, cristal) VALUES (?, ?, ?)
                   ON CONFLICT(coords) DO UPDATE SET
                     metal = metal + excluded.metal,
                     cristal = cristal + excluded.cristal""",
                (k, float(metal), float(cristal)),
            )

    def leer_restos(self, coords: Any) -> dict[str, float]:
        k = self._coords_txt(coords)
        with self._lock:
            row = self._conn.execute(
                "SELECT metal, cristal FROM restos WHERE coords = ?", (k,)
            ).fetchone()
        if not row:
            return {"metal": 0.0, "cristal": 0.0}
        return {"metal": float(row["metal"]), "cristal": float(row["cristal"])}

    def restar_restos(self, coords: Any, metal: float, cristal: float) -> None:
        k = self._coords_txt(coords)
        with self._lock, self._conn:
            self._conn.execute(
                """UPDATE restos SET metal = metal - ?, cristal = cristal - ?
                   WHERE coords = ?""",
                (float(metal), float(cristal), k),
            )
            self._conn.execute(
                "DELETE FROM restos WHERE metal <= 0 AND cristal <= 0", ()
            )

    def mapa_restos(self) -> dict[str, dict[str, float]]:
        """Todos los campos de restos, para la vista Galaxia."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT coords, metal, cristal FROM restos"
            ).fetchall()
        return {
            r["coords"]: {"metal": float(r["metal"]), "cristal": float(r["cristal"])}
            for r in rows
            if float(r["metal"]) > 0 or float(r["cristal"]) > 0
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
