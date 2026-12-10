# 🌐 Guía 03 — Desplegar en Wispbyte (24/7 gratis)

Wispbyte ofrece servidores **24/7 gratis** con panel web (512 MB RAM,1 GB
de disco). Todo el proceso es **desde el navegador**: sin CLI.

> ⚠️ **Regla de Wispbyte**: en el plan gratuito debes iniciar sesión en el
> panel **cada2 semanas**; si no, el servidor se detiene (a los30 días pasa
> a almacenamiento, pero **nunca se borra** y puedes restaurarlo).

---

## Paso1 — Cuenta

1. Abre <https://wispbyte.com/client> (o *Register* si aún no tienes cuenta).
2. **Sign Up** con email, Discord, Google o GitHub + verifica tu email.
3. Completa tu perfil en *Account Settings* (recomendado: activa2FA).

---

## Paso2 — Crear el servidor

1. Abre <https://wispbyte.com/client/create> (**Create Server**).
2. Nombre: `xnova-bot` → descripción opcional.
3. Plan: **Free Plan** (sin tarjeta).
4. **Docker image**: elige **Python** (3.11/3.12).
5. Submit y espera a que aparezca en el dashboard → ábrelo.

---

## Paso3 — Subir el proyecto

### Opción A — GitHub Integration (recomendada)

1. En el servidor, sidebar → **GitHub** (sección *General*) →
   **GitHub Integration**.
   > Si el panel dice *GitHub Unavailable*, tu tipo de servidor no lo
   > soporta: usa la Opción B.
2. **Repository Settings**:
   - **Repository**: `https://github.com/lelynails1/xnova-revive`
   - **Branch**: `main` (o `arena/f3085b9d-xnova-revive`)
   - **Options**: activa **Auto-update on startup** para bajarte los
     cambios solo al reiniciar (o pulsa **Pull** cuando quieras).
3. Pulsa **Clone** (arriba) → el código queda en la raíz del servidor
   (deben verse `bot.py`, `start.sh`, `requirements.txt`, `xnova/`…).

### Opción B — Subir el ZIP

1. Descarga `xnova-revive-deplexo.zip` (carpeta `dist/` del proyecto).
2. En **Files** → **Upload** → sube el ZIP.
3. Si tu panel tiene botón **Extract/Descomprimir**, extráelo en la raíz del
   servidor.
   > Si el panel no extrae ZIP, usa la **Opción A**.

---

## Paso4 — Arranque y dependencias

1. Pestaña **Startup**:
   - **Startup command**: `bash start.sh`
     *(el script instala `requirements.txt` solo la primera vez y arranca
     `python bot.py serve`; no necesitas tocar nada más)*
   - Alternativa manual: comando `python bot.py serve` +
     **Additional Python Packages**: `deltabot-cli`
   - **Docker Image**: debe seguir siendo Python.
2. **Server Configuration / Environment variables** (opcionales):
   - `DC_ADDR` = tu correo `…@arcanechat.me`
   - `DC_PASSWORD` = tu contraseña
   - *(vacías = el bot crea la cuenta y las imprime en consola)*
3. Pestaña **Console** → **Start**.
   > Si la consola ejecuta un script por defecto que termina en
   > `python /home/container/${PY_FILE}` (y sale el error de `main.py`),
   > significa que **no se cambió el Startup command**: vuelve a **Startup**
   > y pon `bash start.sh`.
4. En la **consola** verás el bloque de arranque con
   `🔗 ENLACE DE INVITACIÓN DEL BOT: https://…` (y las credenciales si el bot
   creó la cuenta). También queda en **Logs**.

---

## Paso5 — Datos persistentes

- El bot detecta que no existe `/data` y usa `./data` dentro de los archivos
  del servidor: `data/xnova.db` (imperios), `data/xnova.xdc`,
  `data/credenciales.txt`.
- Esos archivos **persisten** en el servidor (sobreviven a reinicios).
- Para respaldar: descarga `data/xnova.db` desde **Files** cuando quieras.

---

## Problemas típicos

| Síntoma | Solución |
|---|---|
| `can't open file '…/main.py'` | El **Startup command** sigue siendo el del egg: en la pestaña **Startup** pon `bash start.sh` y reinicia |
| La consola imprime `usage: xnova-revive …` y se detiene | Faltaba el subcomando `serve`; el bot ya lo asume solo si lanzan `python bot.py` — haz **Pull** (o sube el ZIP nuevo) y **Restart** |
| `FileNotFoundError: 'deltachat-rpc-server'` | El binario quedó fuera del PATH (Wispbyte instala con `--prefix .local`). **El bot ya lo autodetecta**: pulsa **Restart**. Si persiste, pon el Startup command `bash start.sh` |
| Server detenido tras2 semanas sin entrar | Entra al panel y pulsa **Start** |
| `GitHub Unavailable` | Usa la Opción B (subir ZIP) |
| No arranca por versión de Python | Imagen Python3.11+ (el código requiere ≥3.10) |
| Se detiene por inactividad | Entra cada2 semanas (plan gratuito) |
| Faltan archivos tras el Pull | Comprueba la rama en **Repository Settings** y vuelve a pulsar **Clone** |

Siguiente → [Guía04: actualizaciones](GUIA_04_ACTUALIZACIONES.md)
