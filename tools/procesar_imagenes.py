#!/usr/bin/env python3
"""Procesa las imágenes generadas por IA y las deja listas para el proyecto.

- assets/icon.png          → icono del proyecto (512×512)
- assets/bot-avatar.png    → avatar de la cuenta del bot (512×512)
- webxdc/icon.png          → icono de la mini-app dentro del chat (512×512)
- webxdc/img/banner.png    → cabecera de la mini-app (640×160)

Las fuentes son assets/_gen_*.png (resultados de la generación de imágenes).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent


def cuadrado(img: Image.Image, lado: int) -> Image.Image:
    w, h = img.size
    lado0 = min(w, h)
    img = img.crop(((w - lado0) // 2, (h - lado0) // 2, (w + lado0) // 2, (h + lado0) // 2))
    return img.resize((lado, lado), Image.LANCZOS)


def banda(img: Image.Image, ancho: int, alto: int) -> Image.Image:
    w, h = img.size
    ratio = ancho / alto
    if w / h > ratio:  # demasiado ancha: recorta los laterales
        nw = int(h * ratio)
        img = img.crop(((w - nw) // 2, 0, (w + nw) // 2, h))
    else:  # demasiado alta: recorta arriba/abajo
        nh = int(w / ratio)
        top = int((h - nh) * 0.35)  # sesgo ligeramente hacia arriba
        img = img.crop((0, top, w, top + nh))
    return img.resize((ancho, alto), Image.LANCZOS)


def guardar(img: Image.Image, ruta: Path, max_bytes: int = 400_000) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    img.save(ruta, "PNG", optimize=True)
    tam = ruta.stat().st_size
    if tam > max_bytes:  # si pesa mucho, bajar a 8 bits con paleta
        img.convert("P", palette=Image.ADAPTIVE, colors=256).save(
            ruta, "PNG", optimize=True
        )
        tam = ruta.stat().st_size
    print(f"  ✓ {ruta.relative_to(RAIZ)} — {img.size[0]}×{img.size[1]}, {tam} bytes")


def guardar_webxdc(img: Image.Image, ruta_png: Path, max_png: int = 130_000) -> Path:
    """Guarda el asset del XDC lo más ligero posible.

    PNG cuantizado; si sigue siendo grande, cambia a JPEG (el formato del
    icono de la app puede ser .png o .jpg según la especificación webxdc).
    """
    ruta_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(ruta_png, "PNG", optimize=True)
    if ruta_png.stat().st_size > max_png:
        img.convert("P", palette=Image.ADAPTIVE, colors=192).save(
            ruta_png, "PNG", optimize=True
        )
    if ruta_png.stat().st_size > max_png:
        ruta_jpg = ruta_png.with_suffix(".jpg")
        img.convert("RGB").save(ruta_jpg, "JPEG", quality=84, optimize=True)
        ruta_png.unlink()
        ruta_png = ruta_jpg
    tam = ruta_png.stat().st_size
    print(f"  ✓ {ruta_png.relative_to(RAIZ)} — {img.size[0]}×{img.size[1]}, {tam} bytes")
    return ruta_png


def main() -> None:
    icono = RAIZ / "assets" / "_gen_icon.png"
    avatar = RAIZ / "assets" / "_gen_avatar.png"
    banner = RAIZ / "assets" / "_gen_banner.png"

    if not icono.is_file():
        raise SystemExit(f"Falta {icono} (genera las imágenes primero)")

    guardar(cuadrado(Image.open(icono), 512), RAIZ / "assets" / "icon.png")
    guardar_webxdc(cuadrado(Image.open(icono), 512), RAIZ / "webxdc" / "icon.png")
    if avatar.is_file():
        guardar(cuadrado(Image.open(avatar), 512), RAIZ / "assets" / "bot-avatar.png")
    if banner.is_file():
        ancho = banda(Image.open(banner), 640, 160)
        guardar_webxdc(ancho, RAIZ / "webxdc" / "img" / "banner.png")
        guardar(ancho, RAIZ / "assets" / "banner.png")
    print("Listo ✔")


if __name__ == "__main__":
    main()
