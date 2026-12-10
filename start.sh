#!/usr/bin/env bash
# XNova Revive — arranque autoinstalador (Wispbyte, VPS, Docker, etc.)
#
# Instala requirements.txt solo si falta o cambió, y arranca el bot.
# Úsalo como "Startup command" en paneles web:   bash start.sh
set -e
cd "$(dirname "$0")"

if [ ! -f .deps-ok ] || [ requirements.txt -nt .deps-ok ]; then
  echo "[start] Instalando dependencias (primera vez o requirements.txt actualizado)…"
  python -m pip install --no-cache-dir -r requirements.txt
  touch .deps-ok
fi

echo "[start] Arrancando XNova Revive…"
exec python bot.py serve
