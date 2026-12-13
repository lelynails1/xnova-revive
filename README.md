<p align="center">
  <img src="assets/icon.png" width="120" alt="XNova Revive">
</p>

<h1 align="center">🚀 XNova Revive</h1>

<p align="center">
  Bot de <b>Delta Chat / ArcaneChat</b> con el juego <b>xNova</b> completo<br>
  jugable desde una mini-app <b>XDC</b> dentro del propio chat.
</p>

<p align="center">
  <img src="assets/banner.png" alt="XNova Revive" width="560">
</p>

---

## ✨ Qué es

**XNova Revive** es un port del clásico juego de estrategia espacial **xNova**
(OGame-like) implementado como **bot de mensajería cifrada**:

- El bot vive en **arcanechat.me** (compatible con Delta Chat) y responde a
  comandos de texto (`/start`, `/restore`, `/status`…).
- El estado del juego (recursos, edificios, investigación, naves, flotas) se
  envía al jugador como un **payload JSON** dentro de una mini-app **XDC**.
- El jugador toca botones en el XDC → el bot valida la acción contra el estado
  real → actualiza su base de datos → devuelve el nuevo estado.
- **Todo el juego es jugable sin salir del chat**, cifrado de extremo a extremo.

<p align="center">
  <img src="webxdc/img/banner.png" width="520" alt="Vista del XDC">
</p>

## 🎮 Características del juego

| Área | Contenido |
|---|---|
| 🏗 Edificios | 18 edificios (minas, planta solar, laboratorio, fábrica de robots, astillero, almacenes, puerto espacial, laboratorio avanzado, **observatorio** +5% botín, **taller de componentes** −5% coste naves, + **4 defensas planetarias** ⚡ Batería Láser, Torre Láser, Cañón Gauss, Misil Defensivo con poder de defensa por nivel) con niveles, costes exponenciales y **cola de hasta10 trabajos** (cancelar con75% de reembolso) |
| 🔬 Ciencia | 9 tecnologías con efectos reales (energía, combustión, impulso, láser, blindaje, plasma, materiales, **navegación** −6% duración de expediciones, **ingeniería** −8% tiempo de edificios) |
| 🚀 Astillero | **29 tipos de naves** en6 tiers (drones, transportes, cazas, escoltas, destructores, portaaviones, Titán, Leviatán, Estación de Guerra…) con bonus de botín/escudo por modelo y precios iniciales ajustados para arrancar rápido |
| 🛰 Flota | Expediciones · **⚔ Ataque PvP** (poder de flota + defensas, ±15% de azar, botín hasta25% con tope de carga) · **🔭 Espionaje** con informe · **📦 Despliegue** de naves/recursos a tus colonias · **🚀 Misiles balísticos** (destruyen1 nivel de defensa; los interceptores abaten1:1) · **🧹 Recolección** de restos de batalla con remolcadores |
| 🌌 Planetario | **Cada imperio nace en un planeta con coordenadas únicas** `[g:s:k]` (galaxia1-9 · sistema1-500 · slot1-15), vista **Galaxia** con todos los planetas, botones de misión, **🧹 campos de restos** (50% de lo destruido, se recogen con remolcadores), poder ⚔ por nave y 🛡 defensa visible en Flota |
| 🌱 Colonias | **Hasta3 colonias** con la Nave Colonizadora en slots libres: economía propia (minas, colas, almacenes), guarnición de naves por despliegue y defensas propias |
| 🌙 Luna | Se forma con **10% de probabilidad tras una batalla**; mejora hasta Nv10 desde Galaxia (**+5% de producción por nivel**) |
| 🤝 Alianzas | `/alianza crear|unirse|salir` o botones en Galaxia: **los aliados no pueden atacarse ni espiarse**, etiqueta en el ranking y roster con puntos |
| ⚡ Economía | Producción por tiempo real **×30 más rápida que el clásico** (ritmo pausado: minas iniciales Nv2 ≈ +0,6/s de metal), límites de almacén y eficiencia energética |
| 💰 Mercado | Intercambio de recursos con ratios de valor y10% de comisión |
| ⚡ Colas | Acelera construcciones e investigaciones pagando deuterio (0,5💧/segundo) |
| 🖼 Iconos | **58 ilustraciones** con estilo coherente (naves29, edificios18, tecnologías9 + UI): generadas por IA, optimizadas a80×80 PNG (~6,4KB) para respetar el límite del XDC |
| 🎨 Interfaz | **Estilo xNova original**: barra superior de recursos en cajas monoespaciadas con planeta y coordenadas, **menú lateral izquierdo** por secciones (Construcción · Ciencia · Flota · Imperio), títulos ámbar, botones verdes de acción y fondo espacial |
| 💬 Chat | `/start`, `/restore` (recupera el XDC), `/status`, `/rules`, `/help`, `/invite`, `/ping`, `/top` (ranking), `/alianza` |

## 📖 Guías (todo desde el navegador, sin CLI)

| Guía | Qué resuelve |
|---|---|
| [docs/GUIA_01_CUENTA_ARCANECHAT.md](docs/GUIA_01_CUENTA_ARCANECHAT.md) | Crear la cuenta del bot, credenciales y **enlace de invitación** |
| [docs/GUIA_02_DESPLIEGUE_DEPLEXO.md](docs/GUIA_02_DESPLIEGUE_DEPLEXO.md) | Desplegar en **deplexo.com/dashboard** desde GitHub y ver los logs |
| [docs/GUIA_03_DESPLIEGUE_WISPBYTE.md](docs/GUIA_03_DESPLIEGUE_WISPBYTE.md) | Desplegar en **wispbyte.com** 24/7 |
| [docs/GUIA_04_ACTUALIZACIONES.md](docs/GUIA_04_ACTUALIZACIONES.md) | Cómo **actualizar** el bot tras cada cambio en GitHub |
| [docs/GUIA_05_PRUEBAS_24H.md](docs/GUIA_05_PRUEBAS_24H.md) | Checklist de **pruebas de chat** y de funcionamiento 24 horas |
| [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md) | Flujo de comunicación bot ⇄ XDC y estructura del código |

## 🌐 Despliegue en un clic (navegador, sin CLI)

| Plataforma | Cómo | Guía |
|---|---|---|
| **deplexo.com** | Conecta el repo en el panel → despliega → lee el enlace de invitación en los logs | [GUIA_02](docs/GUIA_02_DESPLIEGUE_DEPLEXO.md) |
| **wispbyte.com** | Crea servidor Free (imagen Python) → **GitHub → Clone** o sube el ZIP → Startup: `bash start.sh` → **Console → Start** | [GUIA_03](docs/GUIA_03_DESPLIEGUE_WISPBYTE.md) |

En ambas plataformas el bot arranca solo (`start.sh` instala lo necesario),
crea la cuenta la primera vez e imprime en los logs el
`🔗 ENLACE DE INVITACIÓN DEL BOT`.

## 🚀 Arranque rápido (local, opcional)

```bash
pip install -r requirements.txt
python bot.py serve
```

La primera vez el bot **crea su cuenta solo** en `arcanechat.me` e imprime en
los logs el **correo, la contraseña y el enlace de invitación**. En Deplexo
esos logs se leen desde el panel (paso a paso en la guía 02).

Variables útiles (ver `.env.example`):

| Variable | Descripción |
|---|---|
| `DC_ADDR` / `DC_PASSWORD` | Credenciales existentes (opcional; si se omiten se crean solas) |
| `DC_ACCOUNT_QR` | QR de alta (por defecto `DCACCOUNT:https://arcanechat.me/new`) |
| `XNOVA_HOME` | Carpeta de datos (por defecto `/data` si existe, si no `./data`) |
| `XNOVA_BOT_NAME` / `XNOVA_BOT_STATUS` | Perfil visible del bot |

## 🧪 Pruebas

```bash
python -m unittest discover -s tests   # 137 pruebas unitarias
python tests/e2e/run_e2e.py            # E2E real:21 comprobaciones
```

**137 pruebas unitarias** cubren: motor de juego (producción, costes, colas,
flotas, **colonias, misiles, restos, luna y alianzas**), persistencia,
flujo completo del bot con RPC simulado (bienvenida →
`/start` → acciones del XDC → `/restore`, sin reprocesos tras reinicio,
**progreso liquidado y persistido con el tiempo**), y formato del `.xdc`
(estructura, tamaño, referencias y sintaxis JS).

**E2E real** (`tests/e2e/`): levanta un correo local IMAP+SMTP en
`127.0.0.1`, arranca `bot.py serve` y conecta **cuentas Delta Chat reales**
que se unen por el enlace de invitación, reciben la bienvenida y el XDC,
construyen, esperan a que termine, verifican que los recursos crecen con el
tiempo, prueban `/status`, `/ping`, `/restore` y un segundo jugador con
imperio independiente **y planetas de coordenadas distintas** — todo sin tocar
la red externa.

## 📁 Estructura

```
bot.py                 → punto de entrada (CLI deltabot-cli + eventos)
xnova/game.py          → motor de juego puro (estado + acciones + tiempo)
xnova/handlers.py      → bienvenida, comandos y acciones del XDC
xnova/store.py         → persistencia SQLite (jugadores + serial de instancia)
xnova/xdc.py           → empaquetado y validación del .xdc
xnova/config.py        → rutas, entorno y textos
webxdc/                → mini-app (index.html + manifest + iconos + banner)
assets/                → icono del proyecto y avatar del bot
tools/                 → generador de iconos e imágenes
tests/                 → suite de pruebas
docs/                  → guías de cuenta, despliegue y pruebas
deplexo.yaml           → definición de despliegue para Deplexo
Dockerfile             → imagen autocontenida (opcional)
```

## 🔐 Cifrado y privacidad

El bot usa el protocolo de **Delta Chat** (Autocrypt/PGP sobre correo):
cada chat con un jugador está cifrado de extremo a extremo, no hay servidor
central de juego y la cuenta del bot es anónima (alta vía chatmail).

## Licencia

Código original de este repositorio. Los créditos del juego original xNova
corresponden a sus autores; este port es un homenaje jugable.
