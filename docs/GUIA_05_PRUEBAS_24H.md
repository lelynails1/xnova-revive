# 🧪 Guía 05 — Pruebas de chat y de funcionamiento 24 horas

Esta guía recoge **qué se ha verificado automáticamente** y el **checklist
manual** (navegador + app) para dejar el bot listo en producción.

---

## ✅ Lo que ya está verificado por pruebas automáticas

Ejecuta `python -m unittest discover -s tests` → **60 pruebas, todas OK**:

Y el **E2E real** `python tests/e2e/run_e2e.py` → **15/15 PASS**: correo local
IMAP+SMTP + `bot.py serve` real + cuentas Delta Chat reales (unión por el
enlace, bienvenida, XDC, construcción con progreso, producción en marcha,
comandos y segundo jugador) — verificado sin tocar arcanechat.me.

| Área | Qué comprueba |
|---|---|
| Motor del juego | Producción por tiempo real, límites de almacén, eficiencia energética, curvas de coste, requisitos, colas (edificio/investigación/naves), cancelaciones con reembolso, expediciones con botín acotado y pérdidas |
| Persistencia | Guardar/cargar imperios, serial de instancia, saludos, **supervivencia a reinicios** |
| Flujo del bot (RPC simulado) | **Bienvenida automática tras verificar cifrado** (con reglas y `/start`), envío del XDC en `/start`, doble `/start` sin duplicar, acciones `construir` válidas e inválidas con aviso, **no reprocesar acciones tras reiniciar**, `/restore` conservando el imperio, `/status`, `/rules`, `/help`, `/invite`, `/ping`, desconocidos, instancia huérfana que se vincula sola |
| Conversación completa | Simulación integral: llegada → cifrado → `/start` → jugar → `/status` → `/restore` → bienvenida única |
| Formato XDC | `index.html` + `manifest.toml` + icono, tamaño < 640 KB (real: ~215 KB), referencias de imágenes existentes, **sintaxis JS con `node --check`**, API `webxdc` correcta (`setUpdateListener`, `sendUpdate`) |

---

## 📱 Checklist manual de chat (2 cuentas reales)

> Este paso **no puede ejecutarse desde el repositorio solo**: necesita las
> apps de mensajería reales. Son5 minutos desde el navegador y el móvil.

1. **Crea las cuentas** (guía 01): abre `https://arcanechat.me/new` dos veces
   y guarda dos pares correo/contraseña (una para ti, otra por si quieres una
   segunda cuenta de prueba).
2. **Despliega** el bot (guía 02 o03) y copia de los logs el
   `🔗 ENLACE DE INVITACIÓN DEL BOT`.
3. **Cuenta A (jugador principal)** — en tu móvil:
   - instala Delta Chat o ArcaneChat → crea/abre tu perfil;
   - abre el enlace de invitación → chatea con el bot;
   - espera la verificación de cifrado → debe llegar **el saludo con reglas y
     `/start`** (automático, sin que envíes nada);
   - envía `/start` → llega el **XDC** → ábrelo → construye una mina;
   - espera a que termine (mirando la cuenta atrás) → `/status` refleja el
     nivel 1;
   - borra el XDC → `/restore` → el nuevo XDC abre con el imperio intacto.
4. **Cuenta B (segunda cuenta)** — desde otro móvil o con la cuenta de prueba:
   - repite los pasos de contacto con el bot → confirmar que **recibe su
     propio** saludo e imperio **independiente** (los imperios son por chat);
   - intercambia mensajes de texto con la cuenta A para verificar que el
     tráfico entre cuentas funciona (recibido/leído).
5. **Prueba de comandos**: `/help`, `/rules`, `/invite` (devuelve el enlace),
   `/ping`, `/foo` (debe contestar «comando no reconocido»).

**Criterios de aceptación:**
- [ ] El saludo llega una sola vez y solo tras verificar cifrado/primer contacto.
- [ ] El XDC abre y los botones responden (el estado se actualiza <2 s).
- [ ] Los recursos crecen solos entre dos consultas.
- [ ] `/restore` recupera el XDC con el mismo imperio.
- [ ] Cada cuenta ve su propio juego, sin mezclarse.

---

## ⏳ Checklist24 horas (producción)

1. Deja el bot desplegado y **no lo toques** durante24 h.
2. Al día siguiente, revisa en el panel:
   - [ ] **Logs**: sin excepciones repetidas (`Traceback` puntuales se
     auto-recuperan; un patrón continuo indica problema);
   - [ ] sigue apareciendo `en línea (24/7)` en el último arranque;
   - [ ] el contenedor **no se ha reiniciado solo** (histórico de deploys).
3. En el chat con el bot:
   - [ ] `/ping` → 🏓 al momento;
   - [ ] `/top` → ranking con tu imperio marcado «← tú»;
   - [ ] `/status` → los recursos han **crecido** (la producción devenga
     tiempo real aunque nadie juegue);
   - [ ] una cola iniciada ayer **terminó sola**;
   - [ ] una expedición enviada ayer **regresó** con botín.
4. Vuelve a pasar el checklist de la cuenta B (mensajes cruzados).

**Señales de alarma:** reinicios en bucle (mira RAM: plan gratuito =128 MB),
`There are no configured accounts to serve` (cuenta borrada: usa `DC_ADDR`/
`DC_PASSWORD` de nuevo) o silencio total del bot (revisa conectividad en
logs: `connectivity_changed`).

---

## 📌 Resumen de credenciales y enlaces (tu ficha)

| Dato | Valor | Dónde está |
|---|---|---|
| Correo del bot | `_______@arcanechat.me` | `https://arcanechat.me/new` o logs |
| Contraseña | `_______` | ídem / logs / `credenciales.txt` |
| Enlace de invitación | `https://…` | logs de arranque, `/invite` |
| Panel Deplexo | `https://deplexo.com/dashboard` | tu cuenta |
| Panel Wispbyte | `https://wispbyte.com/client` | tu cuenta |
