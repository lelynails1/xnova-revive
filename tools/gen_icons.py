#!/usr/bin/env python3
"""Dibuja los iconos pequeños de la mini-app XDC (estilo plano, 64×64).

Uso:  python tools/gen_icons.py
Genera webxdc/img/*.png — iconos de recursos, edificios, tecnologías y naves.
Son intencionalmente simples y nítidos a tamaños pequeños (16–48 px).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "webxdc" / "img"
T = 64  # tamaño lienzo
BG = (13, 19, 38, 255)  # fondo oscuro coherente con la UI


def lienzo(color=BG) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, T - 1, T - 1], radius=14, fill=color)
    return img, d


def guardar(img: Image.Image, nombre: str) -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = SALIDA / nombre
    img.save(ruta, "PNG", optimize=True)
    print(f"  ✓ {ruta.relative_to(RAIZ)} ({ruta.stat().st_size} bytes)")


# ---------------------------------------------------------------------------
# Recursos
# ---------------------------------------------------------------------------

def rec_metal() -> Image.Image:
    img, d = lienzo()
    # lingotes apilados
    d.polygon([(14, 44), (30, 44), (26, 34), (10, 34)], fill=(176, 186, 208))
    d.polygon([(34, 44), (50, 44), (46, 34), (30, 34)], fill=(150, 161, 186))
    d.polygon([(22, 32), (42, 32), (38, 22), (18, 22)], fill=(206, 214, 232))
    d.polygon([(24, 20), (40, 20), (37, 13), (21, 13)], fill=(233, 238, 250))
    return img


def rec_cristal() -> Image.Image:
    img, d = lienzo()
    c = (127, 215, 255)
    d.polygon([(32, 10), (50, 26), (32, 54), (14, 26)], fill=c)
    d.polygon([(32, 10), (50, 26), (32, 30)], fill=(179, 233, 255))
    d.polygon([(32, 10), (14, 26), (32, 30)], fill=(93, 187, 233))
    d.line([(32, 30), (32, 54)], fill=(61, 150, 200), width=2)
    return img


def rec_deuterio() -> Image.Image:
    img, d = lienzo()
    # gota
    d.ellipse([20, 26, 44, 50], fill=(183, 139, 255))
    d.polygon([(32, 10), (45, 32), (19, 32)], fill=(183, 139, 255))
    d.ellipse([24, 32, 34, 44], fill=(212, 184, 255))
    return img


def rec_energia() -> Image.Image:
    img, d = lienzo()
    d.polygon(
        [(36, 8), (20, 36), (30, 36), (26, 56), (46, 28), (34, 28)],
        fill=(255, 215, 94),
    )
    d.polygon([(36, 8), (20, 36), (30, 36), (26, 56)], fill=(255, 191, 54))
    return img


# ---------------------------------------------------------------------------
# Edificios
# ---------------------------------------------------------------------------

def ed_mina_metal() -> Image.Image:
    img, d = lienzo()
    # montaña + pico
    d.polygon([(10, 52), (32, 16), (54, 52)], fill=(120, 130, 156))
    d.polygon([(32, 16), (54, 52), (36, 52)], fill=(96, 106, 132))
    d.line([(16, 44), (48, 20)], fill=(214, 178, 106), width=5)
    d.line([(40, 14), (54, 26)], fill=(206, 214, 232), width=6)
    return img


def ed_mina_crystal() -> Image.Image:
    img, d = lienzo()
    c = (127, 215, 255)
    d.polygon([(20, 52), (28, 26), (36, 52)], fill=c)
    d.polygon([(32, 52), (42, 20), (52, 52)], fill=(93, 187, 233))
    d.polygon([(10, 52), (16, 36), (24, 52)], fill=(179, 233, 255))
    d.rectangle([8, 50, 56, 56], fill=(61, 150, 200))
    return img


def ed_sintr_deuterio() -> Image.Image:
    img, d = lienzo()
    # matraz con líquido
    d.rectangle([27, 10, 37, 24], fill=(200, 210, 230))
    d.polygon([(24, 24), (40, 24), (52, 50), (12, 50)], fill=(200, 210, 230))
    d.polygon([(26, 34), (38, 34), (47, 49), (17, 49)], fill=(183, 139, 255))
    d.ellipse([26, 30, 38, 38], fill=(212, 184, 255))
    return img


def ed_planta_solar() -> Image.Image:
    img, d = lienzo()
    # sol
    d.ellipse([22, 8, 42, 28], fill=(255, 215, 94))
    for x, y in ((32, 4), (32, 34), (14, 18), (50, 18), (19, 7), (45, 7), (19, 29), (45, 29)):
        d.line([(32, 18), (x, y)], fill=(255, 191, 54), width=3)
    d.ellipse([26, 12, 38, 24], fill=(255, 236, 158))
    # panel solar
    d.polygon([(14, 56), (50, 56), (46, 34), (18, 34)], fill=(63, 96, 168))
    d.line([(24, 34), (21, 56)], fill=(35, 55, 100), width=2)
    d.line([(32, 34), (32, 56)], fill=(35, 55, 100), width=2)
    d.line([(40, 34), (43, 56)], fill=(35, 55, 100), width=2)
    d.line([(16, 45), (48, 45)], fill=(35, 55, 100), width=2)
    return img


def ed_centro_investigacion() -> Image.Image:
    img, d = lienzo()
    # matraz de laboratorio con burbujas
    d.rectangle([28, 8, 36, 22], fill=(220, 228, 245))
    d.polygon([(25, 22), (39, 22), (50, 52), (14, 52)], fill=(220, 228, 245))
    d.polygon([(27, 34), (37, 34), (45, 50), (19, 50)], fill=(55, 230, 160))
    d.ellipse([28, 28, 34, 34], fill=(140, 250, 205))
    d.ellipse([36, 40, 41, 45], fill=(140, 250, 205))
    return img


def ed_fabrica_roboticas() -> Image.Image:
    img, d = lienzo()
    # engranaje
    cx, cy, r = 32, 32, 16
    import math

    for i in range(8):
        a = i * math.pi / 4
        x1, y1 = cx + math.cos(a) * (r + 2), cy + math.sin(a) * (r + 2)
        x2, y2 = cx + math.cos(a) * (r + 9), cy + math.sin(a) * (r + 9)
        d.line([(x1, y1), (x2, y2)], fill=(176, 186, 208), width=8)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 161, 186))
    d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=BG)
    return img


def ed_astillero() -> Image.Image:
    img, d = lienzo()
    # ancla
    d.ellipse([26, 10, 38, 22], outline=(206, 214, 232), width=4)
    d.line([(32, 22), (32, 50)], fill=(206, 214, 232), width=5)
    d.line([(20, 30), (44, 30)], fill=(206, 214, 232), width=5)
    d.arc([14, 26, 50, 58], start=20, end=160, fill=(176, 186, 208), width=5)
    d.polygon([(32, 54), (26, 46), (38, 46)], fill=(176, 186, 208))
    return img


def _almacen(banda: tuple) -> Image.Image:
    img, d = lienzo()
    d.rounded_rectangle([12, 20, 52, 52], radius=6, fill=(88, 98, 124))
    d.rectangle([12, 30, 52, 40], fill=banda)
    d.line([(12, 26), (52, 26)], fill=(61, 70, 94), width=3)
    d.polygon([(16, 20), (32, 10), (48, 20)], fill=(120, 130, 156))
    return img


def ed_almacen_metal() -> Image.Image:
    return _almacen((206, 214, 232))


def ed_almacen_cristal() -> Image.Image:
    return _almacen((127, 215, 255))


def ed_almacen_deuterio() -> Image.Image:
    img, d = lienzo()
    # tanque horizontal
    d.rounded_rectangle([10, 24, 54, 48], radius=12, fill=(160, 130, 220))
    d.rounded_rectangle([10, 30, 54, 42], radius=6, fill=(183, 139, 255))
    d.rectangle([28, 16, 36, 24], fill=(200, 210, 230))
    d.ellipse([26, 12, 38, 20], fill=(220, 228, 245))
    return img


# ---------------------------------------------------------------------------
# Tecnologías
# ---------------------------------------------------------------------------

def tc_energia() -> Image.Image:
    return rec_energia()


def tc_combustion() -> Image.Image:
    img, d = lienzo()
    # llama
    d.polygon(
        [(32, 8), (44, 26), (48, 42), (32, 56), (16, 42), (20, 26)],
        fill=(255, 122, 61),
    )
    d.polygon([(32, 22), (40, 34), (38, 46), (32, 52), (26, 46), (24, 34)], fill=(255, 204, 102))
    return img


def tc_impulso() -> Image.Image:
    img, d = lienzo()
    # cohete
    d.polygon([(32, 6), (42, 24), (42, 42), (22, 42), (22, 24)], fill=(220, 228, 245))
    d.ellipse([26, 18, 38, 30], fill=(93, 187, 233))
    d.polygon([(22, 34), (12, 48), (22, 46)], fill=(255, 107, 107))
    d.polygon([(42, 34), (52, 48), (42, 46)], fill=(255, 107, 107))
    d.polygon([(26, 42), (38, 42), (32, 56)], fill=(255, 191, 54))
    return img


def tc_laser() -> Image.Image:
    img, d = lienzo()
    # emisor + haz
    d.rounded_rectangle([8, 34, 26, 50], radius=5, fill=(150, 161, 186))
    d.ellipse([20, 36, 30, 46], fill=(255, 107, 107))
    d.line([(28, 41), (56, 14)], fill=(255, 90, 90), width=5)
    d.line([(28, 41), (56, 14)], fill=(255, 200, 200), width=2)
    d.ellipse([50, 8, 58, 16], fill=(255, 230, 230))
    return img


def tc_blindaje() -> Image.Image:
    img, d = lienzo()
    # escudo
    d.polygon([(32, 8), (52, 16), (50, 38), (32, 56), (14, 38), (12, 16)], fill=(88, 120, 200))
    d.polygon([(32, 14), (46, 20), (44, 36), (32, 49), (20, 36), (18, 20)], fill=(120, 156, 230))
    d.line([(32, 20), (32, 44)], fill=(220, 232, 255), width=4)
    d.line([(23, 30), (41, 30)], fill=(220, 232, 255), width=4)
    return img


# ---------------------------------------------------------------------------
# Naves
# ---------------------------------------------------------------------------

def nv_carguero() -> Image.Image:
    img, d = lienzo()
    # carguero pequeño de perfil
    d.rounded_rectangle([12, 26, 46, 42], radius=7, fill=(206, 214, 232))
    d.polygon([(46, 28), (56, 34), (46, 40)], fill=(176, 186, 208))
    d.rectangle([18, 20, 30, 26], fill=(127, 215, 255))
    d.rectangle([20, 32, 28, 38], fill=(88, 98, 124))
    d.rectangle([32, 32, 40, 38], fill=(88, 98, 124))
    d.polygon([(12, 29), (4, 34), (12, 39)], fill=(255, 191, 54))
    return img


def nv_carguero_grande() -> Image.Image:
    img, d = lienzo()
    d.rounded_rectangle([8, 22, 50, 44], radius=8, fill=(176, 186, 208))
    d.polygon([(50, 25), (60, 33), (50, 41)], fill=(150, 161, 186))
    d.rectangle([14, 14, 26, 22], fill=(127, 215, 255))
    d.rectangle([14, 28, 24, 38], fill=(255, 191, 54))
    d.rectangle([28, 28, 38, 38], fill=(55, 230, 160))
    d.polygon([(8, 26), (1, 33), (8, 40)], fill=(255, 122, 61))
    return img


def nv_luchador() -> Image.Image:
    img, d = lienzo()
    # caza de frente
    d.polygon([(32, 6), (40, 30), (56, 46), (38, 40), (32, 56), (26, 40), (8, 46), (24, 30)], fill=(220, 228, 245))
    d.polygon([(32, 14), (37, 32), (32, 44), (27, 32)], fill=(93, 187, 233))
    d.ellipse([29, 24, 35, 32], fill=(255, 107, 107))
    return img


def nv_explorador() -> Image.Image:
    img, d = lienzo()
    # satélite
    d.ellipse([24, 24, 40, 40], fill=(206, 214, 232))
    d.ellipse([28, 28, 36, 36], fill=(93, 187, 233))
    d.rectangle([6, 28, 22, 36], fill=(63, 96, 168))
    d.rectangle([42, 28, 58, 36], fill=(63, 96, 168))
    d.line([(22, 32), (24, 32)], fill=(220, 228, 245), width=3)
    d.line([(40, 32), (42, 32)], fill=(220, 228, 245), width=3)
    d.line([(32, 24), (32, 12)], fill=(220, 228, 245), width=3)
    d.ellipse([29, 6, 35, 12], fill=(255, 107, 107))
    return img


ICONOS = {
    "rec_metal.png": rec_metal,
    "rec_cristal.png": rec_cristal,
    "rec_deuterio.png": rec_deuterio,
    "rec_energia.png": rec_energia,
    "ed_mina_metal.png": ed_mina_metal,
    "ed_mina_crystal.png": ed_mina_crystal,
    "ed_sintr_deuterio.png": ed_sintr_deuterio,
    "ed_planta_solar.png": ed_planta_solar,
    "ed_centro_investigacion.png": ed_centro_investigacion,
    "ed_fabrica_roboticas.png": ed_fabrica_roboticas,
    "ed_astillero.png": ed_astillero,
    "ed_almacen_metal.png": ed_almacen_metal,
    "ed_almacen_cristal.png": ed_almacen_cristal,
    "ed_almacen_deuterio.png": ed_almacen_deuterio,
    "tc_energia.png": tc_energia,
    "tc_combustion.png": tc_combustion,
    "tc_impulso.png": tc_impulso,
    "tc_laser.png": tc_laser,
    "tc_blindaje.png": tc_blindaje,
    "nv_carguero.png": nv_carguero,
    "nv_carguero_grande.png": nv_carguero_grande,
    "nv_luchador.png": nv_luchador,
    "nv_explorador.png": nv_explorador,
}


def main() -> None:
    print(f"Generando {len(ICONOS)} iconos en {SALIDA}…")
    for nombre, fn in ICONOS.items():
        guardar(fn(), nombre)
    print("Listo ✔")


if __name__ == "__main__":
    main()
