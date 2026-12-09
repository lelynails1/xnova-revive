# 🌐 Guía 03 — Desplegar en Wispbyte (24/7 gratis)

Wispbyte ofrece servidores **24/7 gratis** con panel web. Todo el proceso es
desde el navegador.

> ⚠️ **Regla de Wispbyte**: en el plan gratuito debes iniciar sesión en el
> panel **cada 2 semanas**; si no, el servidor se detiene (a los 30 días pasa
> a almacenamiento, pero **nunca se borra** y puedes restaurarlo).

---

## Paso 1 — Cuenta

1. Abre <https://wispbyte.com/client>.
2. **Sign Up** con Discord, Google o GitHub + verifica tu email.
3. Completa tu perfil en *Account Settings*.

---

## Paso 2 — Crear el servidor

1. **Create Server** → nombre: `xnova-bot` → descripción opcional.
2. Plan: **Free** (sin tarjeta).
3. **Docker image**: elige **Python** (3.11/3.12).
4. Crea el servidor y ábrelo desde el dashboard.

---

## Paso 3 — Subir el proyecto

### Opción A — Integración con GitHub (recomendada)

1. En el servidor, pestaña **GitHub Integration**.
2. Conecta tu cuenta de GitHub (OAuth desde el navegador).
3. Selecciona `lelynails1/xnova-revive` y la rama con el proyecto
   (`main` o `arena/f3085b9d-xnova-revive`) → **Pull/Clone**.
4. Cada actualización en GitHub se baja de nuevo con el mismo botón
   (ver [Guía 04](GUIA_04_ACTUALIZACIONES.md)).

### Opción B — Subir el ZIP

1. Descarga `xnova-revive-deplexo.zip` (carpeta `dist/` del proyecto).
2. En **Files** → **Upload** → sube el ZIP.
3. Si tu panel tiene botón **Extract/Descomprimir**, extráelo en la raíz del
   servidor (deben verse `bot.py`, `requirements.txt`, `xnova/`…).
   > Si el panel no extrae ZIP, usa la **Opción A**.

---

## Paso 4 — Arranque y dependencias

1. Pestaña **Startup**:
   - **Startup command**: `python bot.py serve`
   - **Additional Python Packages** (por si no lee `requirements.txt`):
     `deltabot-cli`
2. **Environment variables** (mismas que en Deplexo, opcionales):
   - `DC_ADDR` = tu correo `…@arcanechat.me`
   - `DC_PASSWORD` = tu contraseña
   - *(vacías = el bot crea la cuenta y las imprime en consola)*
3. Pestaña **Console** → **Start**.
4. En la **consola** verás el bloque de arranque con
   `🔗 ENLACE DE INVITACIÓN DEL BOT: https://…` (y las credenciales si el bot
   creó la cuenta).

---

## Paso 5 — Datos persistentes

- El bot detecta que no existe `/data` y usa `./data` dentro de los archivos
  del servidor: `data/xnova.db` (imperios), `data/xnova.xdc`,
  `data/credenciales.txt`.
- Esos archivos **persisten** en el servidor (sobreviven a reinicios).
- Para respaldar: descarga `data/xnova.db` desde **Files** cuando quieras.

---

## Problemas típicos

| Síntoma | Solución |
|---|---|
| Server detenido tras 2 semanas sin entrar | Entra al panel y pulsa **Start** |
| `deltachat-rpc-server: not found` | Revisa que `deltabot-cli` esté en *Additional Python Packages* y reinicia |
| No arranca por versión de Python | Imagen Python 3.11+ (el código requiere ≥3.10) |
| Se detiene por inactividad | Entra cada 2 semanas (plan gratuito) |

Siguiente → [Guía 04: actualizaciones](GUIA_04_ACTUALIZACIONES.md)
