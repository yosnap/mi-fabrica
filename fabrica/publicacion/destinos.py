"""A qué cuentas de SocialBu publica la fábrica. Se identifican por (tipo, nombre), no por id."""

# red -> cuentas, por formato de pieza. Decididas por Paulo; para añadir una cuenta basta una línea.
CARRUSEL: dict[str, list[tuple[str, str]]] = {
    "instagram": [("instagram.api", "codeia_academy")],
    "facebook": [("facebook.page", "Codeia")],
    "linkedin": [("linkedin.org", "Codeia"), ("linkedin.profile", "Paulo Guachizaca Salcedo")],
    "x": [("twitter.profile", "CodeIA")],
}
# El reel va como borrador a las redes de vídeo corto. YouTube y TikTok aceptan el vídeo sin opciones
# extra (ensayo real). Los borradores se revisan en SocialBu antes de lanzarlos.
REEL: dict[str, list[tuple[str, str]]] = {
    "instagram": CARRUSEL["instagram"],
    "facebook": CARRUSEL["facebook"],
    "x": CARRUSEL["x"],
    "youtube": [("google.youtube", "CodeIA")],
    "tiktok": [("tiktok.profile", "Paulo Guachizaca")],
}
# Los shorts explicativos del vídeo largo van solo a YouTube Shorts y TikTok, también en borrador.
SHORT: dict[str, list[tuple[str, str]]] = {red: REEL[red] for red in ("youtube", "tiktok")}
