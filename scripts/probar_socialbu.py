"""Ensayo real contra SocialBu: crea un borrador de prueba en cada red y lo borra enseguida.

Escribe en las cuentas conectadas (solo borradores, programados para mañana, y los borra al terminar),
así que se lanza a mano:  uv run python scripts/probar_socialbu.py
Con --programar prueba además el modo programado: crea UN post no borrador en X para mañana y lo
borra al terminar. Si el borrado fallase, el post saldría mañana: bórralo a mano en SocialBu.
Con --video prueba solo YouTube y TikTok con un clip de 3 s (admite --opciones-youtube y
--opciones-tiktok con un JSON para descubrir las opciones que exige cada red).
Muestra el formato real de la respuesta y si cada red acepta las imágenes o el PDF. No imprime el token.
"""

import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PIL import Image

from fabrica.produccion.carrusel_png import carrusel_a_pdf
from fabrica.publicacion.carrusel import ids_de_respuesta
from fabrica.publicacion.socialbu import ErrorSocialBu, SocialBu
from fabrica.settings import cargar

TEXTO = "[PRUEBA de la fábrica: borrador, no publicar]"


def casos_de_video(carpeta: Path) -> list:
    """Un clip vertical de 3 s con audio para probar YouTube y TikTok; las opciones se pasan por
    `--opciones-youtube '{"...": ...}'` y `--opciones-tiktok '{...}'` hasta dar con las que acepta la red."""
    clip = carpeta / "prueba.mp4"
    subprocess.run(
        [
            *("ffmpeg", "-y", "-loglevel", "error"),
            *("-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=3"),
            *("-f", "lavfi", "-i", "sine=frequency=440:duration=3"),
            *("-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip)),
        ],
        check=True,
    )

    def opciones(nombre: str) -> dict:
        args = sys.argv[1:]
        return json.loads(args[args.index(nombre) + 1]) if nombre in args else {}

    return [
        ("youtube", ("google.youtube", "CodeIA"), [clip], opciones("--opciones-youtube")),
        ("tiktok", ("tiktok.profile", "Paulo Guachizaca"), [clip], opciones("--opciones-tiktok")),
    ]


def main() -> None:
    sb = SocialBu(cargar().socialbu_api_key)
    carpeta = Path(tempfile.mkdtemp(prefix="prueba-socialbu-"))
    pngs = []
    for i in (1, 2):
        ruta = carpeta / f"slide-0{i}.png"
        Image.new("RGB", (1080, 1350), (10, 6, 20 + i * 30)).save(ruta)
        pngs.append(ruta)
    manana = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    casos = [
        (
            "instagram",
            ("instagram.api", "codeia_academy"),
            pngs,
            {"media_alt_text": ["Uno", "Dos"]},
        ),
        (
            "linkedin",
            ("linkedin.org", "Codeia"),
            [carrusel_a_pdf(pngs, carpeta / "prueba.pdf")],
            {"document_title": "Prueba de la fábrica"},
        ),
        (
            "facebook",
            ("facebook.page", "Codeia"),
            pngs,
            {"media_alt_text": ["Uno", "Dos"]},
        ),
        (
            "linkedin_perfil",
            ("linkedin.profile", "Paulo Guachizaca Salcedo"),
            [carrusel_a_pdf(pngs, carpeta / "prueba-perfil.pdf")],
            {"document_title": "Prueba de la fábrica"},
        ),
        ("x", ("twitter.profile", "CodeIA"), pngs[:1], {"media_alt_text": ["Uno"]}),
    ]
    if "--video" in sys.argv[1:]:
        casos = casos_de_video(carpeta)
    programar = "--programar" in sys.argv[1:]
    creados: list[int] = []
    try:
        for red, cuenta, ficheros, opciones in casos:
            try:
                cuenta_id = sb.resolver_cuentas([cuenta])[cuenta]
                tokens = [sb.subir(f) for f in ficheros]
                borrador = not (programar and red == "x")
                r = sb.crear_post([cuenta_id], TEXTO, manana, tokens, opciones, borrador=borrador)
                creados += ids_de_respuesta(r)
                print(
                    f"{red}: OK ({'borrador' if borrador else 'PROGRAMADO'}) ids={ids_de_respuesta(r)} respuesta={json.dumps(r, ensure_ascii=False)[:300]}"
                )
            except ErrorSocialBu as e:
                print(f"{red}: ERROR {e}")
    finally:
        for post_id in creados:
            try:
                sb.borrar_post(post_id)
                print(f"borrado el borrador {post_id}")
            except ErrorSocialBu as e:
                print(f"NO se pudo borrar el borrador {post_id}: bórralo a mano en SocialBu ({e})")


if __name__ == "__main__":
    main()
