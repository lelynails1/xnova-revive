# ☁️ Guía 02 — Desplegar en Deplexo (deplexo.com/dashboard)

Despliegue **desde GitHub,100 % desde el navegador**, sin CLI ni terminal.
El bot queda corriendo **24/7** (el plan gratuito de Deplexo nunca duerme).

---

## Paso 1 — Sube el proyecto a GitHub

1. Abre <https://github.com/lelynails1/xnova-revive> e inicia sesión.
2. Este repositorio ya contiene todo el proyecto. Si trabajas en una rama,
   merging a `main` desde el navegador:
   - pulsa **Compare & pull request** → **Create pull request** → **Merge pull request** → **Confirm merge**.

---

## Paso 2 — Conecta Deplexo con GitHub

1. Abre <https://deplexo.com/dashboard> → **Sign in with GitHub** (OAuth).
2. Autoriza el acceso (solo pide permiso a los repos que elijas).
3. **New app / Connect repository** → elige `lelynails1/xnova-revive`.
4. Si el panel ofrece elegir rama, selecciona la que contenga el proyecto
   (p. ej. `main` tras el merge, o `arena/f3085b9d-xnova-revive`).
5. Deplexo detecta Python por `requirements.txt` y usa `deplexo.yaml`:
   - *build*: `pip install -r requirements.txt`
   - *run*: `python bot.py serve`
   - Tipo: `worker` (es un bot: no sirve páginas, no lleva `run.port`;
     Deplexo valida que el puerto solo exista en apps `web`).

---

## Paso 3 — Variables de entorno (opcional pero recomendado)

En **Settings → Environment variables**:

| Variable | Valor | Obligatoria |
|---|---|---|
| `DC_ADDR` | `xxxxx@arcanechat.me` (Método A de la guía 01) | No* |
| `DC_PASSWORD` | la contraseña de esa cuenta | No* |

\* Si las **dejas vacías**, el bot crea la cuenta solo en el primer arranque
y imprime correo + contraseña en los logs.

No hace falta configurar `XNOVA_HOME`: el bot detecta solo el volumen `/data`
de Deplexo para guardar cuenta, base de datos y XDC.

---

## Paso 4 — Despliega y lee los logs

1. **Deploy**. En la pestaña **Logs** verás en directo el build y luego la
   arrancada. Busca este bloque (es tu **señal de éxito**):

   ```
   ✓ XDC generado: /data/xnova.xdc (215313 bytes)
   Cuenta configurada: xxxxx@arcanechat.me
   ==========================================================
   🚀 XNova Revive está en línea (24/7)
   📧 Cuenta del bot: xxxxx@arcanechat.me
   🔗 ENLACE DE INVITACIÓN DEL BOT: https://…
   💬 Ábrelo en Delta Chat / ArcaneChat para chatear
   📂 Datos persistentes en: /data
   ==========================================================
   ```

2. **Copia el enlace de invitación** de ahí mismo.
   - Si creaste la cuenta con credenciales de entorno, también verás la
     contraseña en el primer arranque (`🔑 CONTRASEÑA…` solo se imprime
     cuando la crea el bot; si la pusiste tú en `DC_PASSWORD`, ya la tienes).
3. Si algo falla, el reintento automático aparece como
   `Reintentando configuración (2/3)…`; si sigue fallando, pulsa
   **Redeploy/Restart** desde el panel.

---

## Paso 5 — Prueba el chat desde tu móvil (navegador + app)

1. Abre el **enlace de invitación** en Delta Chat o ArcaneChat.
2. Espera a que se verifique el cifrado → llega el **saludo con las reglas**.
3. Escribe `/start` → llega el **XDC** con el mensaje de bienvenida.
4. Toca el XDC → construye una mina → verás los recursos moverse.
5. Borra el XDC del chat y escribe `/restore` → vuelve con tu imperio intacto.

---

## Datos persistentes y24/7

- **Volumen `/data`**: cuenta (`/data/accounts`), imperios
  (`/data/xnova.db`), XDC compilado y `credenciales.txt`. **Sobrevive** a
  redeploys y reinicios.
- **Nunca duerme**: el plan gratuito de Deplexo no tiene cold starts → el bot
  permanece conectado (importante: Delta Chat necesita la sesión SMTP/IMAP
  viva).
- **Recursos**:128 MB de RAM en el plan gratuito. El bot (Python + núcleo
  Rust) ronda ~80-110 MB; si el log muestra `MemoryError` o reinicios, sube
  al plan Starter (512 MB).
- El bot se **auto-reinicia** ante errores transitorios (bucle con espera de
  5 s incluido en el CLI).

---

## Problemas típicos

| Síntoma | Solución |
|---|---|
| `No se pudo configurar la cuenta tras3 intentos` | Revisa `DC_ADDR`/`DC_PASSWORD` o la red; pulsa Restart |
| Los logs no muestran el enlace | Busca `ENLACE DE INVITACIÓN` (aparece en cada arranque) o `Listening at:` |
| El XDC no abre | Asegúrate de que el mensaje llega con el archivo `xnova.xdc`; usa `/restore` |
| «Ya hay un edificio en construcción» | Es el juego: una cola a la vez; cancela con ✕ dentro del XDC |
| El contenedor se queda en `Starting` | Mira el build: suele ser `requirements.txt` mal detectado; revisa `deplexo.yaml` |

Siguiente paso → [Guía 03: Wispbyte](GUIA_03_DESPLIEGUE_WISPBYTE.md) ·
Volver a [Guía 01: cuenta](GUIA_01_CUENTA_ARCANECHAT.md)
