# 👤 Guía 01 — Cuenta en arcanechat.me, credenciales y enlace de invitación

Todo desde el **navegador** y desde la app de mensajería. Sin línea de comandos.

---

## Método A — Crear las credenciales abriendo una página (recomendado)

1. Abre en el navegador esta dirección oficial del servidor de ArcaneChat:

   ```
   https://arcanechat.me/new
   ```

2. El servidor responderá con un JSON similar a este (es el endpoint oficial de
   alta de cuentas *chatmail*, incluido en el código del servidor de
   arcanechat.me):

   ```json
   {"email": "abc123xyz@arcanechat.me", "password": "Pe7#loK…", "dclogin_url": "dclogin:…"}
   ```

3. **Guarda** en un sitio seguro:
   - `USUARIO/CORREO` → el valor de `email`
   - `CONTRASEÑA` → el valor de `password`

   > ⚠️ Cada carga crea una cuenta **nueva**; si recargas la página pierdes
   > esas credenciales. Guárdalas antes de continuar.

---

## Método B — Que el bot cree la cuenta solo (también sin CLI)

Si prefieres no tocar nada ahora: en la guía de Deplexo deja **vacías** las
variables `DC_ADDR` y `DC_PASSWORD`. En el **primer arranque** el bot llamará
a `https://arcanechat.me/new`, configurará la cuenta e imprimirá en **logs**:

```
📧 CREDENCIALES DE LA CUENTA → correo: xxxxx@arcanechat.me
🔑 CONTRASEÑA DE LA CUENTA → <contraseña>
🔗 ENLACE DE INVITACIÓN DEL BOT: https://…
```

Copia ambos valores desde la pestaña *Logs* del panel (también se guardan en
`/data/credenciales.txt` dentro del volumen).

---

## Método C — Cuenta desde la app ArcaneChat (opcional)

1. Instala **ArcaneChat** desde <https://arcanechat.me> (Android / F-Droid).
2. Crea un perfil anónimo nuevo (sin número de teléfono).
3. Este método no muestra la contraseña fácilmente, por eso se recomienda el
   **Método A** para el bot.

---

## 🔗 El enlace de invitación del bot (contacto para Delta Chat)

El enlace **no se inventa a mano**: lo genera el propio bot cada vez que
arranca y sale en los logs:

```
🔗 ENLACE DE INVITACIÓN DEL BOT: https://…
```

También puedes obtenerlo en cualquier momento con el comando de consola
`python bot.py link` (opcional; los logs son la vía sin CLI).

**Cómo se usa (tú y tus jugadores):**

1. Copia el enlace de los logs.
2. Ábrelo en **Delta Chat** (Android, iOS, escritorio) o en **ArcaneChat**:
   - en Android basta con abrir el enlace desde el navegador → te lleva al chat;
   - en escritorio: *Perfil → Añadir contacto → Pegar enlace* (o abrir la URL).
3. Se establece el chat **cifrado** con el bot.
4. Cuando el cifrado está verificado, el bot manda **solo** el saludo con las
   reglas y el comando `/start`.
5. El jugador escribe `/start` → recibe el **XDC del juego** y ya puede jugar.

> 💡 Con `/invite` (desde cualquier chat con el bot) el propio bot te
> devuelve el enlace para compartirlo con amigos.

---

## Credenciales — Resumen rápido

| Dato | Dónde obtenerlo |
|---|---|
| Usuario/correo del bot | `https://arcanechat.me/new` (Método A) o logs (Método B) |
| Contraseña del bot | ídem |
| Enlace de invitación | Logs al arrancar, o comando `link`, o `/invite` en el chat |
| Dirección del bot | Siempre visible en los logs (`📧 Cuenta del bot:`) |

Siguiente paso → [Guía 02: desplegar en Deplexo](GUIA_02_DESPLIEGUE_DEPLEXO.md)
