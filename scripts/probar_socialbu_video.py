"""Ensayo real contra SocialBu con un vídeo: crea un borrador por red y lo borra enseguida.

Se lanza a mano:  uv run python scripts/probar_socialbu_video.py artefactos/<corrida>/reel/reel.mp4
Muestra si cada red acepta el vídeo. Solo crea borradores programados para mañana y los borra al terminar.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fabrica.publicacion.carrusel import ids_de_respuesta
from fabrica.publicacion.socialbu import ErrorSocialBu, SocialBu
from fabrica.settings import cargar

TEXTO = "[PRUEBA de la fábrica: borrador de vídeo, no publicar]"
REDES = [
    ("instagram", ("instagram.api", "codeia_academy")),
    ("facebook", ("facebook.page", "Codeia")),
    ("x", ("twitter.profile", "CodeIA")),
]


def main() -> None:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        sys.exit("Uso: probar_socialbu_video.py RUTA_DEL_VIDEO.mp4")
    video = Path(sys.argv[1])
    sb = SocialBu(cargar().socialbu_api_key)
    manana = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    creados: list[int] = []
    try:
        token = sb.subir(video)
        print(f"subido {video.name}")
        for red, cuenta in REDES:
            try:
                cuenta_id = sb.resolver_cuentas([cuenta])[cuenta]
                r = sb.crear_post([cuenta_id], TEXTO, manana, [token], borrador=True)
                creados += ids_de_respuesta(r)
                print(
                    f"{red}: OK ids={ids_de_respuesta(r)} respuesta={json.dumps(r, ensure_ascii=False)[:300]}"
                )
            except ErrorSocialBu as e:
                print(f"{red}: ERROR {e}")
    except ErrorSocialBu as e:
        print(f"ERROR en la subida: {e}")
    finally:
        for post_id in creados:
            try:
                sb.borrar_post(post_id)
                print(f"borrado el borrador {post_id}")
            except ErrorSocialBu as e:
                print(f"NO se pudo borrar el borrador {post_id}: bórralo a mano en SocialBu ({e})")


if __name__ == "__main__":
    main()
