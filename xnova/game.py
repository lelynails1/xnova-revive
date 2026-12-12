"""Motor de juego XNova (port al chat).

Diseño pensado para un bot de Delta Chat / ArcaneChat:

- Todo el estado vive en un ``dict`` serializable a JSON.
- No hay hilos ni temporizadores: el tiempo se aplica de forma perezosa con
  ``settle(state, now)`` cada vez que alguien pide estado o realiza una acción.
- La producción se devenga por diferencia de timestamps, las colas se
  completan al superar su ``fin`` y las expediciones devuelven botín al
  llegar.

Todas las cadenas van en español para que el bot y la mini-app XDC hablen
el mismo idioma que los jugadores.
"""

from __future__ import annotations

import math
import random
import time
from typing import Any

# ---------------------------------------------------------------------------
# Definiciones estáticas del juego
# ---------------------------------------------------------------------------

RECURSOS = ("metal", "cristal", "deuterio")

# Coste base (nivel 1) y curvas. El coste del nivel L+1 es base * 1.5**L.
EDIFICIOS: dict[str, dict[str, Any]] = {
    "mina_metal": {
        "nombre": "Mina de Metal",
        "icono": "img/ed_mina_metal.png",
        "desc": "Extrae metal del subsuelo planetario.",
        "coste": {"metal": 60, "cristal": 15, "deuterio": 0},
        "requisitos": {},
        "max": 30,
    },
    "mina_crystal": {
        "nombre": "Mina de Cristal",
        "icono": "img/ed_mina_crystal.png",
        "desc": "Fund cristal para circuitos y tecnología.",
        "coste": {"metal": 48, "cristal": 24, "deuterio": 0},
        "requisitos": {},
        "max": 30,
    },
    "sintr_deuterio": {
        "nombre": "Sintetizador de Deuterio",
        "icono": "img/ed_sintr_deuterio.png",
        "desc": "Condensa deuterio a partir del océano.",
        "coste": {"metal": 225, "cristal": 75, "deuterio": 0},
        "requisitos": {"mina_crystal": 2},
        "max": 30,
    },
    "planta_solar": {
        "nombre": "Planta Solar",
        "icono": "img/ed_planta_solar.png",
        "desc": "Genera energía para las minas.",
        "coste": {"metal": 75, "cristal": 30, "deuterio": 0},
        "requisitos": {},
        "max": 30,
    },
    "centro_investigacion": {
        "nombre": "Centro de Investigación",
        "icono": "img/ed_centro_investigacion.png",
        "desc": "Permite investigar tecnologías.",
        "coste": {"metal": 200, "cristal": 400, "deuterio": 200},
        "requisitos": {},
        "max": 25,
    },
    "fabrica_roboticas": {
        "nombre": "Fábrica de Robots",
        "icono": "img/ed_fabrica_roboticas.png",
        "desc": "Acelera la construcción de edificios.",
        "coste": {"metal": 400, "cristal": 120, "deuterio": 200},
        "requisitos": {"mina_metal": 2},
        "max": 25,
    },
    "astillero": {
        "nombre": "Astillero",
        "icono": "img/ed_astillero.png",
        "desc": "Construye naves para tus expediciones.",
        "coste": {"metal": 400, "cristal": 200, "deuterio": 100},
        "requisitos": {"fabrica_roboticas": 2},
        "max": 25,
    },
    "almacen_metal": {
        "nombre": "Almacén de Metal",
        "icono": "img/ed_almacen_metal.png",
        "desc": "Amplía el límite de metal guardado.",
        "coste": {"metal": 150, "cristal": 50, "deuterio": 0},
        "requisitos": {},
        "max": 25,
    },
    "almacen_cristal": {
        "nombre": "Almacén de Cristal",
        "icono": "img/ed_almacen_cristal.png",
        "desc": "Amplía el límite de cristal guardado.",
        "coste": {"metal": 250, "cristal": 125, "deuterio": 0},
        "requisitos": {},
        "max": 25,
    },
    "almacen_deuterio": {
        "nombre": "Tanque de Deuterio",
        "icono": "img/ed_almacen_deuterio.png",
        "desc": "Amplía el límite de deuterio guardado.",
        "coste": {"metal": 500, "cristal": 250, "deuterio": 0},
        "requisitos": {"sintr_deuterio": 2},
        "max": 25,
    },
    "puerto_espacial": {
        "nombre": "Puerto Espacial",
        "icono": "img/ed_puerto_espacial.png",
        "desc": "Acelera la construcción de naves (como la Fábrica de Robots).",
        "coste": {"metal": 800, "cristal": 600, "deuterio": 300},
        "requisitos": {"astillero": 2},
        "max": 20,
    },
    "laboratorio_avanzado": {
        "nombre": "Laboratorio Avanzado",
        "icono": "img/ed_lab_avanzado.png",
        "desc": "Acelera las investigaciones del Centro de Investigación.",
        "coste": {"metal": 1000, "cristal": 800, "deuterio": 400},
        "requisitos": {"centro_investigacion": 3},
        "max": 20,
    },
    "observatorio": {
        "nombre": "Observatorio",
        "icono": "img/ed_observatorio.png",
        "desc": "+5% de botín en expediciones por nivel.",
        "coste": {"metal": 600, "cristal": 400, "deuterio": 200},
        "requisitos": {"centro_investigacion": 2},
        "max": 20,
    },
    "taller_componentes": {
        "nombre": "Taller de Componentes",
        "icono": "img/ed_taller_componentes.png",
        "desc": "-5% de coste de naves por nivel.",
        "coste": {"metal": 900, "cristal": 700, "deuterio": 350},
        "requisitos": {"astillero": 3},
        "max": 20,
    },
}

TECNOLOGIAS: dict[str, dict[str, Any]] = {
    "tecnologia_energia": {
        "nombre": "Tecnología de Energía",
        "icono": "img/tc_energia.png",
        "desc": "+8% de energía solar por nivel.",
        "coste": {"metal": 0, "cristal": 800, "deuterio": 400},
        "requisitos": {"centro_investigacion": 1},
        "max": 15,
    },
    "tecnologia_combustion": {
        "nombre": "Tecnología de Combustión",
        "icono": "img/tc_combustion.png",
        "desc": "-8% de duración de expediciones por nivel.",
        "coste": {"metal": 400, "cristal": 0, "deuterio": 600},
        "requisitos": {"centro_investigacion": 1},
        "max": 15,
    },
    "tecnologia_impulso": {
        "nombre": "Tecnología de Impulso",
        "icono": "img/tc_impulso.png",
        "desc": "+10% de botín en expediciones por nivel.",
        "coste": {"metal": 200, "cristal": 400, "deuterio": 600},
        "requisitos": {"centro_investigacion": 2, "tecnologia_combustion": 2},
        "max": 15,
    },
    "tecnologia_laser": {
        "nombre": "Tecnología Láser",
        "icono": "img/tc_laser.png",
        "desc": "+4% de producción minera por nivel.",
        "coste": {"metal": 200, "cristal": 100, "deuterio": 300},
        "requisitos": {"centro_investigacion": 3},
        "max": 15,
    },
    "tecnologia_blindaje": {
        "nombre": "Tecnología de Blindaje",
        "icono": "img/tc_blindaje.png",
        "desc": "-10% de pérdidas de naves en expediciones por nivel.",
        "coste": {"metal": 1000, "cristal": 500, "deuterio": 100},
        "requisitos": {"centro_investigacion": 4},
        "max": 15,
    },
    "tecnologia_plasma": {
        "nombre": "Propulsión de Plasma",
        "icono": "img/tc_plasma.png",
        "desc": "-10% de tiempo de construcción de naves por nivel.",
        "coste": {"metal": 600, "cristal": 900, "deuterio": 800},
        "requisitos": {"centro_investigacion": 3, "tecnologia_impulso": 2},
        "max": 15,
    },
    "tecnologia_materiales": {
        "nombre": "Materiales Compuestos",
        "icono": "img/tc_materiales.png",
        "desc": "-8% de coste de naves por nivel.",
        "coste": {"metal": 900, "cristal": 600, "deuterio": 500},
        "requisitos": {"centro_investigacion": 3, "tecnologia_laser": 2},
        "max": 15,
    },
    "tecnologia_navegacion": {
        "nombre": "Navegación Avanzada",
        "icono": "img/tc_navegacion.png",
        "desc": "-6% de duración de expediciones por nivel.",
        "coste": {"metal": 700, "cristal": 700, "deuterio": 900},
        "requisitos": {"centro_investigacion": 3, "tecnologia_combustion": 2},
        "max": 15,
    },
    "tecnologia_ingenieria": {
        "nombre": "Ingeniería de Sistemas",
        "icono": "img/tc_ingenieria.png",
        "desc": "-8% de tiempo de construcción de edificios por nivel.",
        "coste": {"metal": 800, "cristal": 1200, "deuterio": 600},
        "requisitos": {"centro_investigacion": 4, "tecnologia_laser": 2},
        "max": 15,
    },
}

NAVES: dict[str, dict[str, Any]] = {
    "carguero": {
        "nombre": "Carguero Pequeño",
        "icono": "img/nv_carguero.png",
        "desc": "Transporta 5.000 unidades de recursos.",
        "coste": {"metal": 700, "cristal": 500, "deuterio": 0},
        "capacidad": 5000,
        "requisitos": {"astillero": 1, "tecnologia_combustion": 1},
    },
    "carguero_grande": {
        "nombre": "Carguero Grande",
        "icono": "img/nv_carguero_grande.png",
        "desc": "Transporta 25.000 unidades de recursos.",
        "coste": {"metal": 3000, "cristal": 2500, "deuterio": 0},
        "capacidad": 25000,
        "requisitos": {"astillero": 3, "tecnologia_impulso": 1},
    },
    "luchador_ligero": {
        "nombre": "Luchador Ligero",
        "icono": "img/nv_luchador.png",
        "desc": "Nave de combate ligera para expediciones.",
        "coste": {"metal": 1200, "cristal": 500, "deuterio": 0},
        "capacidad": 500,
        "requisitos": {"astillero": 2, "tecnologia_combustion": 1},
    },
    "explorador": {
        "nombre": "Sonda de Exploración",
        "icono": "img/nv_explorador.png",
        "desc": "Rápida sonda: más botín en cada expedición.",
        "coste": {"metal": 0, "cristal": 400, "deuterio": 400},
        "capacidad": 5000,
        "requisitos": {"astillero": 1, "tecnologia_combustion": 2},
    },
    "crucero": {
        "nombre": "Crucero",
        "icono": "img/nv_crucero.png",
        "desc": "Buque de escolta: +8% de botín por crucero en la expedición.",
        "coste": {"metal": 3500, "cristal": 1500, "deuterio": 500},
        "capacidad": 8000,
        "requisitos": {"astillero": 3, "puerto_espacial": 1},
        "botin": 0.08,
    },
    "acorazado": {
        "nombre": "Acorazado",
        "icono": "img/nv_acorazado.png",
        "desc": "Blindaje móvil: -6% de pérdidas por acorazado en la flota.",
        "coste": {"metal": 8000, "cristal": 4000, "deuterio": 2000},
        "capacidad": 15000,
        "requisitos": {"astillero": 5, "puerto_espacial": 2, "tecnologia_blindaje": 2},
        "escudo": 0.06,
    },
    # ---------------- T1: arranque accesible ----------------
    "dron": {
        "nombre": "Dron Explorador",
        "icono": "img/nv_dron.png",
        "desc": "Barato y rápido: +5% de botín por dron en la expedición.",
        "coste": {"metal": 150, "cristal": 250, "deuterio": 0},
        "capacidad": 500,
        "requisitos": {"astillero": 1},
        "botin": 0.05,
    },
    "caza": {
        "nombre": "Caza",
        "icono": "img/nv_caza.png",
        "desc": "Caza económica: -2% de pérdidas por unidad.",
        "coste": {"metal": 600, "cristal": 400, "deuterio": 0},
        "capacidad": 300,
        "requisitos": {"astillero": 1, "tecnologia_combustion": 1},
        "escudo": 0.02,
    },
    "transportero_rapido": {
        "nombre": "Transportero Rápido",
        "icono": "img/nv_transportero_rapido.png",
        "desc": "8.000 de capacidad por muy poco metal.",
        "coste": {"metal": 250, "cristal": 300, "deuterio": 0},
        "capacidad": 8000,
        "requisitos": {"astillero": 1, "tecnologia_combustion": 1},
    },
    # ---------------- T2 ----------------
    "luchador_pesado": {
        "nombre": "Luchador Pesado",
        "icono": "img/nv_luchador_pesado.png",
        "desc": "Blindaje ligero: -4% de pérdidas por unidad.",
        "coste": {"metal": 2500, "cristal": 1200, "deuterio": 0},
        "capacidad": 800,
        "requisitos": {"astillero": 2, "tecnologia_combustion": 2},
        "escudo": 0.04,
    },
    "remolcador": {
        "nombre": "Remolcador",
        "icono": "img/nv_remolcador.png",
        "desc": "12.000 de capacidad para mover tu imperio.",
        "coste": {"metal": 1500, "cristal": 1500, "deuterio": 0},
        "capacidad": 12000,
        "requisitos": {"astillero": 2, "tecnologia_impulso": 1},
    },
    "interceptor": {
        "nombre": "Interceptor",
        "icono": "img/nv_interceptor.png",
        "desc": "Veloz: +3% de botín y -5% de pérdidas por unidad.",
        "coste": {"metal": 1800, "cristal": 900, "deuterio": 300},
        "capacidad": 600,
        "requisitos": {"astillero": 3, "tecnologia_impulso": 1},
        "botin": 0.03,
        "escudo": 0.05,
    },
    "lanzadera": {
        "nombre": "Lanzadera",
        "icono": "img/nv_lanzadera.png",
        "desc": "15.000 de capacidad a precio de transporte.",
        "coste": {"metal": 1000, "cristal": 800, "deuterio": 200},
        "capacidad": 15000,
        "requisitos": {"astillero": 3, "tecnologia_impulso": 2},
    },
    # ---------------- T3: Puerto Espacial ----------------
    "fragata": {
        "nombre": "Fragata",
        "icono": "img/nv_fragata.png",
        "desc": "Escolta polivalente: -5% de pérdidas por unidad.",
        "coste": {"metal": 2200, "cristal": 1400, "deuterio": 600},
        "capacidad": 4000,
        "requisitos": {"astillero": 3, "puerto_espacial": 1},
        "escudo": 0.05,
    },
    "satelite_espejo": {
        "nombre": "Satélite Espejo",
        "icono": "img/nv_satelite_espejo.png",
        "desc": "Refleja señales: +10% de botín por satélite.",
        "coste": {"metal": 0, "cristal": 600, "deuterio": 300},
        "capacidad": 1000,
        "requisitos": {"astillero": 3, "puerto_espacial": 1, "tecnologia_energia": 1},
        "botin": 0.10,
    },
    "explorador_profundo": {
        "nombre": "Explorador Profundo",
        "icono": "img/nv_explorador_profundo.png",
        "desc": "Mapea el vacío: +12% de botín por unidad.",
        "coste": {"metal": 800, "cristal": 1200, "deuterio": 1500},
        "capacidad": 7000,
        "requisitos": {"astillero": 3, "puerto_espacial": 1,
                       "tecnologia_combustion": 4, "observatorio": 1},
        "botin": 0.12,
    },
    "guardian": {
        "nombre": "Guardián",
        "icono": "img/nv_guardian.png",
        "desc": "Escudo de flota: -7% de pérdidas por unidad.",
        "coste": {"metal": 3000, "cristal": 2000, "deuterio": 1000},
        "capacidad": 3000,
        "requisitos": {"astillero": 3, "puerto_espacial": 1, "tecnologia_blindaje": 2},
        "escudo": 0.07,
    },
    # ---------------- T4 ----------------
    "bombardero": {
        "nombre": "Bombardero",
        "icono": "img/nv_bombardero.png",
        "desc": "Saquea ciudades: +5% de botín por unidad.",
        "coste": {"metal": 3800, "cristal": 2800, "deuterio": 800},
        "capacidad": 5000,
        "requisitos": {"astillero": 4, "puerto_espacial": 1, "tecnologia_laser": 2},
        "botin": 0.05,
    },
    "destructor": {
        "nombre": "Destructor",
        "icono": "img/nv_destructor.png",
        "desc": "Escolta pesada: -6% de pérdidas por unidad.",
        "coste": {"metal": 4500, "cristal": 2500, "deuterio": 1200},
        "capacidad": 6000,
        "requisitos": {"astillero": 4, "puerto_espacial": 2,
                       "tecnologia_plasma": 1, "taller_componentes": 1},
        "escudo": 0.06,
    },
    "carguero_blindado": {
        "nombre": "Carguero Blindado",
        "icono": "img/nv_carguero_blindado.png",
        "desc": "30.000 de capacidad con -4% de pérdidas por unidad.",
        "coste": {"metal": 4000, "cristal": 3500, "deuterio": 500},
        "capacidad": 30000,
        "requisitos": {"astillero": 4, "puerto_espacial": 1, "tecnologia_blindaje": 1},
        "escudo": 0.04,
    },
    "transportador_pesado": {
        "nombre": "Transportador Pesado",
        "icono": "img/nv_transportador_pesado.png",
        "desc": "40.000 de capacidad: el camión del espacio.",
        "coste": {"metal": 5000, "cristal": 3000, "deuterio": 0},
        "capacidad": 40000,
        "requisitos": {"astillero": 4, "puerto_espacial": 1, "tecnologia_impulso": 2},
    },
    "portaaviones": {
        "nombre": "Portaaviones",
        "icono": "img/nv_portaaviones.png",
        "desc": "Base de combate: -8% de pérdidas por unidad.",
        "coste": {"metal": 7000, "cristal": 5000, "deuterio": 2000},
        "capacidad": 12000,
        "requisitos": {"astillero": 4, "puerto_espacial": 2, "tecnologia_blindaje": 1},
        "escudo": 0.08,
    },
    # ---------------- T5: capitanes ----------------
    "crucero_pesado": {
        "nombre": "Crucero Pesado",
        "icono": "img/nv_crucero_pesado.png",
        "desc": "+6% de botín y -3% de pérdidas por unidad.",
        "coste": {"metal": 9000, "cristal": 6000, "deuterio": 2500},
        "capacidad": 18000,
        "requisitos": {"astillero": 5, "puerto_espacial": 2, "tecnologia_plasma": 2},
        "botin": 0.06,
        "escudo": 0.03,
    },
    "titan": {
        "nombre": "Titán",
        "icono": "img/nv_titan.png",
        "desc": "Coloso blindado: -10% de pérdidas por unidad.",
        "coste": {"metal": 15000, "cristal": 9000, "deuterio": 5000},
        "capacidad": 30000,
        "requisitos": {"astillero": 6, "puerto_espacial": 3, "tecnologia_blindaje": 3},
        "escudo": 0.10,
    },
    # ---------------- T6: finales ----------------
    "leviatan": {
        "nombre": "Leviatán",
        "icono": "img/nv_leviatan.png",
        "desc": "60.000 de capacidad: +4% de botín y -12% de pérdidas.",
        "coste": {"metal": 25000, "cristal": 18000, "deuterio": 9000},
        "capacidad": 60000,
        "requisitos": {"astillero": 7, "puerto_espacial": 4,
                       "tecnologia_plasma": 3, "tecnologia_materiales": 2},
        "botin": 0.04,
        "escudo": 0.12,
    },
    "estacion_guerra": {
        "nombre": "Estación de Guerra",
        "icono": "img/nv_estacion_guerra.png",
        "desc": "80.000 de capacidad y -15% de pérdidas por unidad.",
        "coste": {"metal": 30000, "cristal": 25000, "deuterio": 12000},
        "capacidad": 80000,
        "requisitos": {"astillero": 8, "puerto_espacial": 5, "tecnologia_blindaje": 4},
        "escudo": 0.15,
    },
}

# Producción por hora con nivel L: k * L * 1.1**L  (clásico xNova/OGame).
# ×60 respecto al clásico: los recursos suben visiblemente cada segundo.
_PROD_K = {"metal": 1800.0, "cristal": 1200.0, "deuterio": 600.0, "solar": 1200.0}
# Consumo energético por nivel: k * L * 1.1**L.
_CONSUMO_K = {"mina_metal": 10.0, "mina_crystal": 10.0, "sintr_deuterio": 20.0}
_PRODUCION_EDIFICIO = {"metal": "mina_metal", "cristal": "mina_crystal", "deuterio": "sintr_deuterio"}

COSTE_FACTOR = 1.5                # coste: base * FACTOR ** nivel_actual
DIVISOR_TIEMPO_EDIFICIO = 24.0    # segundos por unidad de coste total
DIVISOR_TIEMPO_NAVE = 20.0
EXPEDICION_BASE_S = 1800.0        # 30 minutos
EXPEDICION_MIN_S = 900.0          # tope inferior de duración
ALMACEN_BASE = 10000
ALMACEN_FACTOR = 2.5
CREACION_RECURSOS = {"metal": 8000, "cristal": 5000, "deuterio": 2500}

COLA_EDIFICIO = "edificio"
COLA_INVESTIGACION = "investigacion"
COLA_NAVES = "naves"
MAX_COLA_EDIFICIO = 10         # trabajos de construcción en cola a la vez
ENERGIA_FACTOR_MINIMO = 0.5    # sin energía la producción nunca baja del50%
# Mercado: ratios de valor (1 deuterio =2 cristal =3 metal) y comisión10%.
MERCADO_RATIOS = {"metal": 3, "cristal": 2, "deuterio": 1}
MERCADO_COMISION = 0.10
# Aceleración de colas: deuterio por segundo de trabajo que se salta.
ACELERACION_DEUT_POR_S = 0.5


# ---------------------------------------------------------------------------
# Utilidades de cálculo
# ---------------------------------------------------------------------------

def coste_edificio(edificio_id: str, nivel_actual: int) -> dict[str, int]:
    """Coste para subir de ``nivel_actual`` a ``nivel_actual + 1``."""
    base = EDIFICIOS[edificio_id]["coste"]
    f = COSTE_FACTOR ** nivel_actual
    return {k: int(math.ceil(v * f)) for k, v in base.items()}


def coste_tecnologia(tech_id: str, nivel_actual: int) -> dict[str, int]:
    base = TECNOLOGIAS[tech_id]["coste"]
    f = COSTE_FACTOR ** nivel_actual
    return {k: int(math.ceil(v * f)) for k, v in base.items()}


def tiempo_por_coste(coste: dict[str, int], divisor: float, aceleracion: float) -> int:
    """Duración en segundos de un trabajo (la F. de robots/astillero acelera)."""
    total = sum(coste.values())
    return max(5, int(round(total / (divisor * (1 + 0.25 * aceleracion)))))


def aceleracion_naves(state: dict[str, Any]) -> float:
    """Astillero + Puerto Espacial: cada nivel acelera las naves un25%."""
    ed = state["edificios"]
    return ed.get("astillero", 0) + ed.get("puerto_espacial", 0)


def factor_tiempo_nave(state: dict[str, Any]) -> float:
    """Propulsión de Plasma: -10% de tiempo de naves por nivel (mínimo30%)."""
    inv = state["investigaciones"]
    return max(0.3, 1 - 0.10 * inv.get("tecnologia_plasma", 0))


def factor_coste_nave(state: dict[str, Any]) -> float:
    """Materiales Compuestos -8%/nivel y Taller de Componentes -5%/nivel."""
    inv = state["investigaciones"]
    ed = state["edificios"]
    base = max(0.5, 1 - 0.08 * inv.get("tecnologia_materiales", 0))
    taller = 1 - 0.05 * ed.get("taller_componentes", 0)
    return max(0.35, base * taller)


def factor_tiempo_edificio(state: dict[str, Any]) -> float:
    """Ingeniería de Sistemas: -8% de tiempo de edificios por nivel."""
    return max(0.3, 1 - 0.08 * state["investigaciones"].get("tecnologia_ingenieria", 0))


def capacidad(recurso: str, almacen_level: int) -> int:
    return int(ALMACEN_BASE * (ALMACEN_FACTOR ** almacen_level))


def _produccion_base(nivel: int, k: float) -> float:
    if nivel <= 0:
        return 0.0
    return k * nivel * (1.1 ** nivel)


def _now() -> int:
    return int(time.time())


# ---------------------------------------------------------------------------
# Estado
# ---------------------------------------------------------------------------

def nuevo_estado(nombre: str = "Comandante") -> dict[str, Any]:
    now = _now()
    return {
        "nombre": nombre,
        "creado": now,
        "tick": now,
        "recursos": dict(CREACION_RECURSOS),
        # Imperio inicial con producción real desde el minuto0:
        # minas Nv2 + sintetizador Nv2 + planta solar Nv1.
        "edificios": {
            **{k: 0 for k in EDIFICIOS},
            "planta_solar": 1,
            "mina_metal": 2,
            "mina_crystal": 2,
            "sintr_deuterio": 2,
        },
        "investigaciones": {k: 0 for k in TECNOLOGIAS},
        "naves": {k: 0 for k in NAVES},
        "cola_edificio": [],
        "cola_investigacion": None,
        "cola_naves": [],
        "flotas": [],
        "ultimo_viaje": None,
        "viajes": 0,
        "next_fleet_id": 1,
        "avisos": [],
    }


def avisar(state: dict[str, Any], texto: str) -> None:
    """Añade un aviso que la mini-app mostrará como toast."""
    state.setdefault("avisos", []).append(str(texto))


# ---------------------------------------------------------------------------
# Settlement perezoso: producción + colas
# ---------------------------------------------------------------------------

def settle(state: dict[str, Any], now: int | None = None) -> list[str]:
    """Aplica el paso del tiempo. Devuelve eventos ocurridos (para el chat)."""
    now = _now() if now is None else now
    last = int(state.get("tick", now))
    if now < last:
        last = now  # reloj atrasado: no producimos, pero tampoco rompemos
    dt = now - last
    eventos: list[str] = []

    if dt > 0:
        _devengar_produccion(state, dt)
        state["tick"] = now

    # Cola de edificios (lista en cadena, hasta MAX_COLA_EDIFICIO).
    # Los estados antiguos guardaban un dict suelto: se normaliza aquí.
    cola = state.get("cola_edificio")
    if isinstance(cola, dict):
        cola = [cola]
        state["cola_edificio"] = cola
    cola = cola or []
    while cola and now >= cola[0]["fin"]:
        item = cola.pop(0)
        eid = item["id"]
        state["edificios"][eid] = max(
            state["edificios"].get(eid, 0), int(item["nivel"])
        )
        eventos.append(
            f"Edificio completado: {EDIFICIOS[eid]['nombre']} nivel {item['nivel']}"
        )
    state["cola_edificio"] = cola

    # Cola de investigación
    cola = state.get("cola_investigacion")
    if cola and now >= cola["fin"]:
        tid = cola["id"]
        state["investigaciones"][tid] = cola["nivel"]
        eventos.append(
            f"Investigación completada: {TECNOLOGIAS[tid]['nombre']} nivel {cola['nivel']}"
        )
        state["cola_investigacion"] = None

    # Cola de naves (secuencial)
    queue = state.get("cola_naves") or []
    while queue and now >= queue[0]["fin"]:
        item = queue.pop(0)
        sid = item["id"]
        n = int(item.get("cant", 1))
        state["naves"][sid] = state["naves"].get(sid, 0) + n
        eventos.append(f"{n}× {NAVES[sid]['nombre']} listo(s) en el astillero")
        if queue:
            _programar_siguiente_nave(state, queue, now)
    state["cola_naves"] = queue

    # Flotas: llegada a casa
    flotas = state.get("flotas") or []
    llegadas = [f for f in flotas if now >= f["fin"]]
    for fl in llegadas:
        _resolver_expedicion(state, fl, now, eventos)
    if llegadas:
        state["flotas"] = [f for f in flotas if now < f["fin"]]

    # Los eventos de completado se propagan como avisos: la mini-app los
    # muestra como toast en el próximo estado («Edificio completado…»).
    # Sin esto, el jugador nunca veía qué terminaba de construirse.
    for ev in eventos:
        avisar(state, ev)

    return eventos


def _devengar_produccion(state: dict[str, Any], dt: int) -> None:
    ed = state["edificios"]
    inv = state["investigaciones"]

    bonus_laser = 1 + 0.04 * inv.get("tecnologia_laser", 0)
    energia = energia_actual(state)

    tasas = {
        r: _produccion_base(ed.get(_PRODUCION_EDIFICIO[r], 0), _PROD_K[r])
        * bonus_laser
        * energia["factor"]
        for r in RECURSOS
    }
    almacenes = {
        "metal": ed.get("almacen_metal", 0),
        "cristal": ed.get("almacen_cristal", 0),
        "deuterio": ed.get("almacen_deuterio", 0),
    }
    rec = state["recursos"]
    for r in RECURSOS:
        nuevo = rec.get(r, 0) + tasas[r] * dt / 3600.0
        rec[r] = min(float(capacidad(r, almacenes[r])), nuevo)


def energia_actual(state: dict[str, Any]) -> dict[str, float]:
    ed = state["edificios"]
    inv = state["investigaciones"]
    solar = _produccion_base(ed.get("planta_solar", 0), _PROD_K["solar"]) * (
        1 + 0.08 * inv.get("tecnologia_energia", 0)
    )
    consumo = sum(_produccion_base(ed.get(k, 0), v) for k, v in _CONSUMO_K.items())
    # Piso de50%: aunque falte energía el imperio siempre produce algo
    # (antes el factor era0 y «no aumentaban los recursos» tras mejorar minas).
    factor = (
        1.0
        if consumo <= 0
        else max(ENERGIA_FACTOR_MINIMO, min(1.0, solar / consumo))
    )
    return {"producida": round(solar, 1), "usada": round(consumo, 1), "factor": factor}


def tasas_produccion(state: dict[str, Any]) -> dict[str, float]:
    ed = state["edificios"]
    inv = state["investigaciones"]
    bonus_laser = 1 + 0.04 * inv.get("tecnologia_laser", 0)
    ef = energia_actual(state)["factor"]
    return {
        r: _produccion_base(ed.get(_PRODUCION_EDIFICIO[r], 0), _PROD_K[r]) * bonus_laser * ef
        for r in RECURSOS
    }


# ---------------------------------------------------------------------------
# Requisitos y validación
# ---------------------------------------------------------------------------

def _cumple_requisitos(
    state: dict[str, Any],
    req: dict[str, int],
    ed_efectivo: dict[str, int] | None = None,
) -> tuple[bool, str]:
    """Comprueba requisitos. ``ed_efectivo`` incluye los niveles ya en cola.

    Así, si encolaste Mina Nv1, puedes encolar la Fábrica que la requiere
    Nv2: los trabajos en cola cuentan como nivel efectivo.
    """
    ed = ed_efectivo if ed_efectivo is not None else state["edificios"]
    inv = state["investigaciones"]
    for k, v in req.items():
        if k in TECNOLOGIAS:
            nivel = inv.get(k, 0)
            nombre = TECNOLOGIAS[k]["nombre"]
        else:
            nivel = ed.get(k, 0)
            nombre = EDIFICIOS.get(k, {"nombre": k})["nombre"]
        if nivel < v:
            return False, f"Requiere {nombre} nivel {v}"
    return True, ""


def _edificios_efectivos(state: dict[str, Any]) -> dict[str, int]:
    """Niveles actuales + trabajos en cola de construcción."""
    efectivos = dict(state["edificios"])
    cola = state.get("cola_edificio") or []
    if isinstance(cola, dict):
        cola = [cola]
    for item in cola:
        eid = item["id"]
        efectivos[eid] = efectivos.get(eid, 0) + 1
    return efectivos


def _puede_pagar(state: dict[str, Any], coste: dict[str, int]) -> tuple[bool, str]:
    rec = state["recursos"]
    for r in RECURSOS:
        if rec.get(r, 0) < coste.get(r, 0):
            faltan = coste.get(r, 0) - rec.get(r, 0)
            return False, f"Recursos insuficientes: faltan {int(faltan)} de {r}"
    return True, ""


def _pagar(state: dict[str, Any], coste: dict[str, int]) -> None:
    for r in RECURSOS:
        state["recursos"][r] = state["recursos"].get(r, 0) - coste.get(r, 0)


def _devolver(state: dict[str, Any], coste: dict[str, int], parte: float = 1.0) -> None:
    for r in RECURSOS:
        state["recursos"][r] = state["recursos"].get(r, 0) + coste.get(r, 0) * parte


# ---------------------------------------------------------------------------
# Acciones del jugador
# ---------------------------------------------------------------------------

def accion_construir(
    state: dict[str, Any], edificio_id: str, now: int | None = None
) -> tuple[bool, str]:
    now = _now() if now is None else now
    settle(state, now)
    if edificio_id not in EDIFICIOS:
        return False, "Edificio desconocido"
    cola = state.get("cola_edificio") or []
    if len(cola) >= MAX_COLA_EDIFICIO:
        return False, f"Cola de construcción llena ({MAX_COLA_EDIFICIO} máximo)"
    # Nivel efectivo = actual + lo ya encolado (misma cadena de trabajos).
    efectivos = _edificios_efectivos(state)
    nivel = efectivos.get(edificio_id, 0)
    definicion = EDIFICIOS[edificio_id]
    if nivel >= definicion["max"]:
        return False, "Nivel máximo alcanzado"
    ok, msg = _cumple_requisitos(state, definicion["requisitos"], ed_efectivo=efectivos)
    if not ok:
        return False, msg
    coste = coste_edificio(edificio_id, nivel)
    ok, msg = _puede_pagar(state, coste)
    if not ok:
        return False, msg
    dur = max(
        5,
        int(
            round(
                tiempo_por_coste(
                    coste, DIVISOR_TIEMPO_EDIFICIO, efectivos.get("fabrica_roboticas", 0)
                )
                * factor_tiempo_edificio(state)
            )
        ),
    )
    _pagar(state, coste)
    # Cadena: cada trabajo empieza cuando termina el anterior.
    inicio = cola[-1]["fin"] if cola else now
    cola.append(
        {
            "id": edificio_id,
            "nivel": nivel + 1,
            "inicio": inicio,
            "fin": inicio + dur,
            "dur": dur,
            "coste": coste,
        }
    )
    state["cola_edificio"] = cola
    return (
        True,
        f"Construyendo {definicion['nombre']} nivel {nivel + 1}"
        + (f" · cola {len(cola)}/{MAX_COLA_EDIFICIO}" if len(cola) > 1 else ""),
    )


def accion_investigar(
    state: dict[str, Any], tech_id: str, now: int | None = None
) -> tuple[bool, str]:
    now = _now() if now is None else now
    settle(state, now)
    if tech_id not in TECNOLOGIAS:
        return False, "Tecnología desconocida"
    if state.get("cola_investigacion"):
        return False, "Ya hay una investigación en curso"
    nivel = state["investigaciones"].get(tech_id, 0)
    definicion = TECNOLOGIAS[tech_id]
    if nivel >= definicion["max"]:
        return False, "Nivel máximo alcanzado"
    ok, msg = _cumple_requisitos(state, definicion["requisitos"])
    if not ok:
        return False, msg
    coste = coste_tecnologia(tech_id, nivel)
    ok, msg = _puede_pagar(state, coste)
    if not ok:
        return False, msg
    ed = state["edificios"]
    lab = ed.get("centro_investigacion", 0) + ed.get("laboratorio_avanzado", 0)
    dur = tiempo_por_coste(coste, DIVISOR_TIEMPO_EDIFICIO, lab)
    _pagar(state, coste)
    state["cola_investigacion"] = {
        "id": tech_id,
        "nivel": nivel + 1,
        "inicio": now,
        "fin": now + dur,
        "dur": dur,
        "coste": coste,
    }
    return True, f"Investigando {definicion['nombre']} nivel {nivel + 1}"


def accion_nave(
    state: dict[str, Any], nave_id: str, cantidad: int, now: int | None = None
) -> tuple[bool, str]:
    now = _now() if now is None else now
    settle(state, now)
    if nave_id not in NAVES:
        return False, "Nave desconocida"
    try:
        cantidad = int(cantidad)
    except (TypeError, ValueError):
        return False, "Cantidad no válida"
    if cantidad < 1 or cantidad > 500:
        return False, "Cantidad entre 1 y 500"
    definicion = NAVES[nave_id]
    ok, msg = _cumple_requisitos(state, definicion["requisitos"])
    if not ok:
        return False, msg
    f_coste = factor_coste_nave(state)
    coste = {
        k: int(math.ceil(v * cantidad * f_coste))
        for k, v in definicion["coste"].items()
    }
    ok, msg = _puede_pagar(state, coste)
    if not ok:
        return False, msg
    aceleracion = aceleracion_naves(state)
    dur_unit = tiempo_por_coste(
        definicion["coste"], DIVISOR_TIEMPO_NAVE, aceleracion
    )
    dur_unit = max(1, int(round(dur_unit * factor_tiempo_nave(state))))
    _pagar(state, coste)
    queue = state.setdefault("cola_naves", [])
    if queue:
        inicio = queue[-1]["fin"]
    else:
        inicio = now
    item = {
        "id": nave_id,
        "cant": cantidad,
        "inicio": inicio,
        "fin": inicio + dur_unit * cantidad,
        "dur": dur_unit * cantidad,
        "unit": dur_unit,
        "aceleracion": aceleracion,
        "coste": coste,
    }
    queue.append(item)
    return True, f"{cantidad}× {definicion['nombre']} en el astillero"


def _programar_siguiente_nave(state: dict[str, Any], queue: list, now: int) -> None:
    if not queue:
        return
    item = queue[0]
    if item["inicio"] < now:
        item["inicio"] = now
    unit = int(item.get("unit", 10))
    item["fin"] = item["inicio"] + unit * int(item.get("cant", 1))
    item["dur"] = item["fin"] - item["inicio"]


def accion_comerciar(
    state: dict[str, Any],
    origen: str,
    destino: str,
    cantidad: Any,
    now: int | None = None,
) -> tuple[bool, str]:
    """Intercambio de recursos en el mercado (ratio de valor −10% comisión)."""
    now = _now() if now is None else now
    settle(state, now)
    if origen not in RECURSOS or destino not in RECURSOS or origen == destino:
        return False, "Intercambio no válido (elige dos recursos distintos)"
    try:
        cantidad = int(cantidad)
    except (TypeError, ValueError):
        return False, "Cantidad no válida"
    if cantidad < 10:
        return False, "Cantidad mínima:10 unidades"
    if cantidad > 1_000_000:
        return False, "Cantidad máxima:1.000.000 unidades"
    if state["recursos"].get(origen, 0) < cantidad:
        faltan = cantidad - state["recursos"].get(origen, 0)
        return False, f"Recursos insuficientes: faltan {int(faltan)} de {origen}"
    bruto = cantidad * MERCADO_RATIOS[destino] / MERCADO_RATIOS[origen]
    recibido = int(math.floor(bruto * (1 - MERCADO_COMISION)))
    if recibido < 1:
        return False, "El cambio es demasiado pequeño"
    nivel_almacen = state["edificios"].get(f"almacen_{destino}", 0)
    cap = capacidad(destino, nivel_almacen)
    cabe = cap - state["recursos"].get(destino, 0)
    if cabe <= 0:
        return False, f"El almacén de {destino} está lleno: amplíalo antes de cambiar"
    recibido = min(recibido, int(cabe))
    state["recursos"][origen] -= cantidad
    state["recursos"][destino] = state["recursos"].get(destino, 0) + recibido
    return (
        True,
        f"Cambiado {cantidad} {origen} → {recibido} {destino} (comisión10%)",
    )


def accion_acelerar(
    state: dict[str, Any], cola: str, now: int | None = None
) -> tuple[bool, str]:
    """Paga deuterio para terminar YA la construcción/investigación activa."""
    now = _now() if now is None else now
    settle(state, now)
    if cola == COLA_EDIFICIO:
        queue = state.get("cola_edificio") or []
        if isinstance(queue, dict):  # migración de estados antiguos
            queue = [queue]
            state["cola_edificio"] = queue
        if not queue:
            return False, "No hay ninguna construcción en curso"
        item = queue[0]
    elif cola == COLA_INVESTIGACION:
        queue = None
        item = state.get("cola_investigacion")
        if not item:
            return False, "No hay ninguna investigación en curso"
    else:
        return False, "Cola no acelerable"
    restante = int(item["fin"]) - now
    if restante <= 0:
        return False, "Ya está a punto de terminar"
    coste = max(1, int(math.ceil(restante * ACELERACION_DEUT_POR_S)))
    if state["recursos"].get("deuterio", 0) < coste:
        return False, f"Faltan deuterio: necesitas {coste} 💧 (ahorras {restante}s)"
    state["recursos"]["deuterio"] -= coste
    item["fin"] = now
    if queue:  # reencadena los siguientes tras adelantar el primero
        for sig in queue[1:]:
            sig["inicio"] = max(now, int(sig["inicio"]) - restante)
            sig["fin"] = int(sig["fin"]) - restante
    return True, f"¡Acelerado! Termina ya (−{restante}s por {coste}💧)"


def accion_expedicion(
    state: dict[str, Any],
    naves: dict[str, int],
    now: int | None = None,
) -> tuple[bool, str]:
    now = _now() if now is None else now
    settle(state, now)
    if not isinstance(naves, dict) or not naves:
        return False, "Selecciona al menos una nave"
    disponibles = state["naves"]
    total_naves = 0
    seleccion: dict[str, int] = {}
    for k, v in naves.items():
        if k not in NAVES:
            return False, "Nave desconocida"
        try:
            c = int(v)
        except (TypeError, ValueError):
            return False, "Cantidad no válida"
        if c <= 0:
            continue
        if disponibles.get(k, 0) < c:
            return False, f"No tienes suficientes {NAVES[k]['nombre']}"
        seleccion[k] = c
        total_naves += c
    if total_naves == 0:
        return False, "Selecciona al menos una nave"

    inv = state["investigaciones"]
    dur = (
        EXPEDICION_BASE_S
        * (1 - 0.08 * inv.get("tecnologia_combustion", 0))
        * (1 - 0.06 * inv.get("tecnologia_navegacion", 0))
    )
    dur = int(max(EXPEDICION_MIN_S, dur))

    for k, c in seleccion.items():
        disponibles[k] -= c

    fleet_id = int(state.get("next_fleet_id", 1))
    state["next_fleet_id"] = fleet_id + 1
    state.setdefault("flotas", []).append(
        {
            "id": fleet_id,
            "naves": seleccion,
            "inicio": now,
            "fin": now + dur,
            "dur": dur,
            "estado": "ida",
        }
    )
    resumen = ", ".join(f"{c}× {NAVES[k]['nombre']}" for k, c in seleccion.items())
    return True, f"Expedición #{fleet_id} lanzada: {resumen}"


def _resolver_expedicion(
    state: dict[str, Any], fl: dict[str, Any], now: int, eventos: list[str]
) -> None:
    inv = state["investigaciones"]
    rng = random.Random()

    # Capacidad de carga de la flota (las sondas amplían el botín)
    exploradores = int(fl["naves"].get("explorador", 0))
    bonus_sonda = min(3.0, 1 + 0.25 * exploradores) if exploradores else 1.0
    # Bonus de botín por nave (campo «botin») y escudo de flota (campo «escudo»)
    bonus_nav = 1.0
    escudo_flota = 0.0
    for k, c in fl["naves"].items():
        dn = NAVES.get(k)
        if not dn:
            continue
        bonus_nav += dn.get("botin", 0.0) * c
        escudo_flota += dn.get("escudo", 0.0) * c
    bonus_nav = min(2.5, bonus_nav)
    bonus_observatorio = 1 + 0.05 * state["edificios"].get("observatorio", 0)
    capacidad_total = sum(NAVES[k]["capacidad"] * c for k, c in fl["naves"].items())
    bonus_impulso = 1 + 0.10 * inv.get("tecnologia_impulso", 0)
    botin_bruto = (
        capacidad_total
        * rng.uniform(0.05, 0.35)
        * bonus_impulso
        * bonus_sonda
        * bonus_nav
        * bonus_observatorio
    )
    botin_bruto = min(botin_bruto, capacidad_total)

    reparto: dict[str, float] = {}
    restante = botin_bruto
    for r in ("metal", "cristal"):
        parte = restante * rng.uniform(0.3, 0.7)
        reparto[r] = parte
        restante -= parte
    reparto["deuterio"] = max(0.0, restante)

    # Pérdidas de naves (el blindaje las reduce; nunca por debajo de0)
    perdida_prob = max(
        0.0, min(0.5, 0.15 * (1 - 0.05 * inv.get("tecnologia_blindaje", 0)))
    )
    perdida_prob *= max(0.3, 1 - escudo_flota)
    perdidas: dict[str, int] = {}
    for k, c in fl["naves"].items():
        perdidas[k] = sum(1 for _ in range(c) if rng.random() < perdida_prob)
        # al salir se restaron TODAS; ahora vuelven las supervivientes
        state["naves"][k] = state["naves"].get(k, 0) + (c - perdidas[k])

    almacenes = {
        "metal": state["edificios"].get("almacen_metal", 0),
        "cristal": state["edificios"].get("almacen_cristal", 0),
        "deuterio": state["edificios"].get("almacen_deuterio", 0),
    }
    for r in RECURSOS:
        cap_r = capacidad(r, almacenes[r])
        actual = state["recursos"].get(r, 0)
        cabe = max(0.0, cap_r - actual)
        ganado = min(reparto.get(r, 0.0), cabe)
        state["recursos"][r] = actual + ganado

    perdidas_txt = (
        ", ".join(f"-{n} {NAVES[k]['nombre']}" for k, n in perdidas.items() if n)
        or "ninguna"
    )
    botin_txt = (
        ", ".join(f"{int(g)} {r}" for r, g in reparto.items() if g >= 1) or "nada"
    )
    resumen = (
        f"Expedición #{fl['id']} de vuelta — botín: {botin_txt} | pérdidas: {perdidas_txt}"
    )
    state["ultimo_viaje"] = {
        "id": fl["id"],
        "texto": resumen,
        "botin": {k: int(v) for k, v in reparto.items()},
        "perdidas": perdidas,
        "fin": now,
    }
    state["viajes"] = int(state.get("viajes", 0)) + 1
    eventos.append(resumen)


def accion_cancelar(
    state: dict[str, Any], cola: str, now: int | None = None
) -> tuple[bool, str]:
    now = _now() if now is None else now
    settle(state, now)
    if cola == COLA_EDIFICIO:
        queue = state.get("cola_edificio") or []
        if isinstance(queue, dict):
            queue = [queue]
        if not queue:
            return False, "No hay edificios en construcción"
        # Se cancela el ÚLTIMO pedido (la cadena de arriba no se toca).
        item = queue.pop()
        _devolver(state, item.get("coste", {}), 0.75)
        state["cola_edificio"] = queue
        nombre = EDIFICIOS[item["id"]]["nombre"]
        return True, f"{nombre} nivel {item['nivel']} cancelado (75% de reembolso)"
    if cola == COLA_INVESTIGACION:
        c = state.get("cola_investigacion")
        if not c:
            return False, "No hay investigación en curso"
        _devolver(state, c.get("coste", {}), 0.75)
        state["cola_investigacion"] = None
        return True, "Investigación cancelada (75% de reembolso)"
    if cola == COLA_NAVES:
        queue = state.get("cola_naves") or []
        if not queue:
            return False, "No hay naves en construcción"
        item = queue.pop(0)
        _devolver(state, item.get("coste", {}), 0.75)
        if queue:
            _programar_siguiente_nave(state, queue, now)
        return True, "Pedido de naves cancelado (75% de reembolso)"
    return False, "Cola desconocida"


# ---------------------------------------------------------------------------
# Vista para la mini-app XDC
# ---------------------------------------------------------------------------

def puntos(state: dict[str, Any]) -> int:
    p = sum(state["edificios"].values())
    p += 2 * sum(state["investigaciones"].values())
    p += sum(state["naves"].values()) // 10
    return p


def estado_para_ui(state: dict[str, Any], now: int | None = None) -> dict[str, Any]:
    """Convierte el estado interno en el JSON que renderiza el XDC."""
    now = _now() if now is None else now
    settle(state, now)
    ed = state["edificios"]
    inv = state["investigaciones"]
    rec = state["recursos"]
    energia = energia_actual(state)
    tasas = tasas_produccion(state)
    # Niveles ya encolados: el «siguiente» mostrado es el que tocaría
    # comprar ahora (coste y requisitos reales de la próxima cola).
    cola_ui = state.get("cola_edificio") or []
    if isinstance(cola_ui, dict):
        cola_ui = [cola_ui]
    encolados: dict[str, int] = {}
    for it in cola_ui:
        encolados[it["id"]] = encolados.get(it["id"], 0) + 1
    efectivos = _edificios_efectivos(state)

    def _siguiente(coste_fn, definicion, nivel, aceleracion, factor=1.0):
        if nivel >= definicion["max"]:
            return None
        c = coste_fn(nivel)
        t = tiempo_por_coste(c, DIVISOR_TIEMPO_EDIFICIO, aceleracion)
        return {
            "coste": c,
            "tiempo": max(5, int(round(t * factor))),
            "nivel": nivel + 1,
        }

    def defs_edificio(eid: str) -> dict[str, Any]:
        d = EDIFICIOS[eid]
        nivel = ed.get(eid, 0)
        eff = efectivos.get(eid, nivel)
        return {
            "id": eid,
            "nombre": d["nombre"],
            "icono": d["icono"],
            "desc": d["desc"],
            "nivel": nivel,
            "encolados": encolados.get(eid, 0),
            "max": d["max"],
            "requisitos": d["requisitos"],
            "siguiente": _siguiente(
                lambda n: coste_edificio(eid, n), d, eff, efectivos.get("fabrica_roboticas", 0),
                factor=factor_tiempo_edificio(state),
            ),
        }

    def defs_tech(tid: str) -> dict[str, Any]:
        d = TECNOLOGIAS[tid]
        nivel = inv.get(tid, 0)
        return {
            "id": tid,
            "nombre": d["nombre"],
            "icono": d["icono"],
            "desc": d["desc"],
            "nivel": nivel,
            "max": d["max"],
            "requisitos": d["requisitos"],
            "siguiente": _siguiente(
                lambda n: coste_tecnologia(tid, n),
                d,
                nivel,
                ed.get("centro_investigacion", 0) + ed.get("laboratorio_avanzado", 0),
            ),
        }

    def defs_nave(nid: str) -> dict[str, Any]:
        d = NAVES[nid]
        f_coste = factor_coste_nave(state)
        return {
            "id": nid,
            "nombre": d["nombre"],
            "icono": d["icono"],
            "desc": d["desc"],
            "coste": {
                k: int(math.ceil(v * f_coste)) for k, v in d["coste"].items()
            },
            "capacidad": d["capacidad"],
            "requisitos": d["requisitos"],
            "tiempo_unit": max(
                1,
                int(
                    round(
                        tiempo_por_coste(
                            d["coste"],
                            DIVISOR_TIEMPO_NAVE,
                            aceleracion_naves(state),
                        )
                        * factor_tiempo_nave(state)
                    )
                ),
            ),
            "disponible": state["naves"].get(nid, 0),
        }

    almacenes = {
        "metal": ed.get("almacen_metal", 0),
        "cristal": ed.get("almacen_cristal", 0),
        "deuterio": ed.get("almacen_deuterio", 0),
    }

    out = {
        "tipo": "estado",
        "v": 1,
        "t": now,
        "jugador": {
            "nombre": state.get("nombre", "Comandante"),
            "puntos": puntos(state),
            "viajes": int(state.get("viajes", 0)),
        },
        "recursos": {
            "metal": round(rec.get("metal", 0), 1),
            "cristal": round(rec.get("cristal", 0), 1),
            "deuterio": round(rec.get("deuterio", 0), 1),
            "capacidad": {r: capacidad(r, almacenes[r]) for r in RECURSOS},
            "produccion": {r: round(tasas[r], 1) for r in RECURSOS},
            "almacen": almacenes,
            "energia": energia,
        },
        "edificios": [defs_edificio(k) for k in EDIFICIOS],
        "cola_edificio": cola_ui,
        "max_cola_edificio": MAX_COLA_EDIFICIO,
        "investigaciones": [defs_tech(k) for k in TECNOLOGIAS],
        "cola_investigacion": state.get("cola_investigacion"),
        "naves": [defs_nave(k) for k in NAVES],
        "flotas": state.get("flotas", []),
        "cola_naves": state.get("cola_naves", []),
        "ultimo_viaje": state.get("ultimo_viaje"),
        "avisos": list(state.get("avisos", [])),
    }
    state["avisos"] = []
    return out


def resumen_texto(state: dict[str, Any], now: int | None = None) -> str:
    """Resumen en texto plano para el comando /status."""
    now = _now() if now is None else now
    settle(state, now)
    rec = state["recursos"]
    en = energia_actual(state)
    lineas = [
        f"🌍 Estado de tu imperio — {state.get('nombre', 'Comandante')}",
        f"⭐ Puntos: {puntos(state)}",
        (
            f"⛏ Metal: {int(rec['metal'])}  💎 Cristal: {int(rec['cristal'])}  "
            f"🧪 Deuterio: {int(rec['deuterio'])}"
        ),
        f"⚡ Energía: {int(en['producida'])} / {int(en['usada'])} "
        f"(eficiencia {int(en['factor'] * 100)}%)",
    ]
    cola = state.get("cola_edificio") or []
    if isinstance(cola, dict):
        cola = [cola]
    if cola:
        c = cola[0]
        extra = f" (+{len(cola) - 1} más en cola)" if len(cola) > 1 else ""
        lineas.append(
            f"🏗 En construcción: {EDIFICIOS[c['id']]['nombre']} nivel {c['nivel']} "
            f"(faltan {max(0, c['fin'] - now)}s){extra}"
        )
    if state.get("cola_investigacion"):
        c = state["cola_investigacion"]
        lineas.append(
            f"🔬 Investigando: {TECNOLOGIAS[c['id']]['nombre']} nivel {c['nivel']} "
            f"(faltan {max(0, c['fin'] - now)}s)"
        )
    if state.get("cola_naves"):
        c = state["cola_naves"][0]
        lineas.append(
            f"🚀 En astillero: {c['cant']}× {NAVES[c['id']]['nombre']} "
            f"(faltan {max(0, c['fin'] - now)}s)"
        )
    for f in state.get("flotas", []):
        lineas.append(f"🛰 Expedición #{f['id']} de vuelta en {max(0, f['fin'] - now)}s")
    lineas.append(
        "Abre el XDC del chat para gestionar tu imperio. ¿Lo perdiste? /restore"
    )
    return "\n".join(lineas)
