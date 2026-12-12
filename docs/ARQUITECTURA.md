# 🏗 Arquitectura — Flujo de comunicación Bot ⇄ XDC

Este documento describe cómo funciona **XNova Revive** por dentro: el ciclo
bidireccional ligero entre el bot (servidor del juego) y la mini-app XDC
(interfaz del jugador) dentro del chat.

## Ciclo de comunicación

```text
┌─────────────────────────── CHAT CIFRADO (Delta Chat / ArcaneChat) ───────────────────────────┐
│                                                                                              │
│  1. EL BOT ENVÍA EL ESTADO                                                                  │
│     game.estado_para_ui() calcula recursos, edificios, colas, flotas, planetas y poderes      │
│     → JSON compacto (~5-8 KB)                                                                │
│     → rpc.send_webxdc_status_update(msg_id, {"payload": <estado>, "summary": "⛏1.2k 💎800"}) │
│                                                                                              │
│  2. EL WEBXDC SE RENDERIZA                                                                   │
│     window.webxdc.setUpdateListener(cb, 0) recibe el JSON                                    │
│     → barras de recursos, lista de edificios, colas con cuenta atrás…                        │
│                                                                                              │
│  3. EL JUGADOR ACTÚA                                                                        │
│     pulsa «Construir Mina de Metal»                                                          │
│     → window.webxdc.sendUpdate({payload:{accion:"construir",                                │
│                                        edificio_id:"mina_metal",                             │
│                                        planeta_id:1}}, "")                                   │
│     (sin HTML, solo una acción semántica en JSON)                                            │
│                                                                                              │
│  4. EL BOT PROCESA Y RESPONDE                                                               │
│     EventTypeWebxdcStatusUpdate → get_webxdc_status_updates(serial)                          │
│     → game.accion_construir(): valida requisitos, cola libre y recursos                     │
│     → descuenta recursos, programa la cola en SQLite (timestamps)                            │
│     → vuelve al paso 1 con el nuevo estado (o el aviso de error)                             │
│                                                                                              │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

El ciclo se repite con cada acción; la comunicación es **ligera y bidireccional**
(ya que el XDC no transporta estado propio: el estado canónico siempre vive en
el bot).

## Decisiones de diseño

| Problema | Solución |
|---|---|
| ¿Quién calcula la producción? | El bot, de forma **perezosa**: `settle(state, now)` devenga recursos por diferencia de timestamps cada vez que alguien pide estado o actúa. No hay hilos ni cron. |
| ¿Qué pasa si el bot se reinicia? | La cola, recursos y flotas viven en **SQLite** (`/data/xnova.db`) con marcas de tiempo; al arrancar se recalcula lo que haya transcurrido. |
| ¿Cómo evito repetir acciones tras un reinicio? | Cada instancia XDC guarda su **`ultimo_serial`** en la tabla `instancias`; solo se procesan actualizaciones con `serial` superior. |
| ¿Y si el jugador pierde el XDC? | `/restore` envía una **nueva instancia** apuntando al mismo imperio. Las instancias antiguas también siguen funcionando (se vinculan solas al primer toque). |
| ¿Cuánto pesa el estado? | ~5-8 KB por actualización (límite del protocolo: 100 KB). Las definiciones del juego viajan dentro del estado, así el XDC nunca se desincroniza. |
| ¿Y sin conexión del jugador? | El XDC reconstruye el estado al abrirse: `setUpdateListener(cb, 0)` hace **replay** de todas las actualizaciones conocidas. |

## Componentes

```text
bot.py ────────────── CLI (deltabot-cli): init/serve/link, logs, alta de cuenta
   │
   ├─ eventos ──────── securejoin (bienvenida tras verificar cifrado)
   │                   NewMessage (comandos /start, /restore, …)
   │                   WebxdcStatusUpdate (acciones del XDC)
   │
   └─ xnova.handlers ─ GameBot: orquesta bienvenida + comandos + acciones
         │
         ├─ xnova.game ── motor puro: estados, validación, colas, flotas, combate PvP, planetario
         ├─ xnova.store ─ SQLite: jugadores, instancias, seriales, saludos
         └─ xnova.xdc ─── empaqueta webxdc/ → <home>/xnova.xdc

webxdc/index.html ──── UI: recursos, edificios, ciencia, astillero, flota, galaxia, ayuda
```

## Seguridad del bucle

- Solo se procesan payloads con clave `accion` (los estados que envía el propio
  bot se ignoran) → **no hay bucles infinitos**.
- Cada acción se valida contra el estado real (recursos, requisitos, colas) →
  imposible construir «de balde».
- Los errores se devuelven como `avisos[]` dentro del estado → el XDC los
  muestra como toast, sin spamear el chat.
- Los mensajes de otros bots y los mensajes de sistema se ignoran
  (`NewMessage(is_bot=False, is_info=False)`).
