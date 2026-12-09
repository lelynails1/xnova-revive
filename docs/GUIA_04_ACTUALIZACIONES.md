# 🔄 Guía 04 — Actualizar el bot (después de cada cambio en GitHub)

Todo desde el navegador. El flujo es siempre: **GitHub → plataforma**.

---

## Cómo llegan los cambios aquí

1. Los cambios de código se **pushean a la rama** del proyecto en GitHub
   (`arena/f3085b9d-xnova-revive` o `main`).
2. Si trabajas con Pull Requests: en GitHub → **Pull requests** → abrir →
   **Merge pull request** (botón en el navegador).
3. La plataforma recibe el webhook y redespliega sola.

---

## En Deplexo

1. Deplexo ya tiene conectado el repo: **cada push dispara un build
   automático** (*Git webhooks trigger automatic redeploy on push*).
2. Pestaña **Logs**: verás `Build` → `Deploying` → `Healthy`.
3. Al arrancar de nuevo aparece otra vez el bloque con el
   `🔗 ENLACE DE INVITACIÓN DEL BOT`.
4. Si el build falla, el panel ofrece **rollback** a la versión anterior
   desde el historial de despliegues.
5. Manual (si el webhook no dispara): botón **Redeploy** en el dashboard.

> Los datos no se tocan: `/data` (cuenta + imperios) se conserva entre
> versiones. Solo se reemplaza el código del contenedor.

---

## En Wispbyte

**Opción A (GitHub Integration):**
1. Pestaña **GitHub Integration** → **Pull** de nuevo → el código se actualiza.
2. **Console** → **Stop** → **Start**.

**Opción B (ZIP):**
1. Genera el ZIP nuevo (`dist/xnova-revive-deplexo.zip`).
2. **Files** → súbelo y reemplaza (borra primero las carpetas antiguas
   `xnova/`, `webxdc/`, `bot.py`… para evitar mezclas de versiones).
3. **Console** → reinicia.
4. `data/` **no se toca** (ahí vive el juego).

---

## Después de actualizar — checklist rápida

- [ ] Los logs muestran `XDC generado` y `en línea (24/7)`.
- [ ] `/ping` responde 🏓 en el chat.
- [ ] `/restore` entrega un XDC que abre con el imperio anterior.
- [ ] Una construcción en curso continúa donde estaba.

---

## Versionado recomendado

- Cambios pequeños: push directo a la rama principal del despliegue.
- Cambios grandes: PR → revisar en GitHub → merge (todo en el navegador).
- Antes de merges importantes: ejecuta las pruebas
  (`python -m unittest discover -s tests`) en local o en Actions de GitHub.
