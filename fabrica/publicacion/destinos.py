"""A qué cuentas de SocialBu publica la fábrica. Se identifican por (tipo, nombre), no por id."""

# red -> cuentas, por formato de pieza. Decididas por Paulo; para añadir una cuenta basta una línea.
CARRUSEL: dict[str, list[tuple[str, str]]] = {
    "instagram": [("instagram.api", "codeia_academy")],
    "facebook": [("facebook.page", "Codeia")],
    "linkedin": [("linkedin.org", "Codeia"), ("linkedin.profile", "Paulo Guachizaca Salcedo")],
    "x": [("twitter.profile", "CodeIA")],
}
# El reel va como borrador a las redes de vídeo corto que ya acepta SocialBu.
REEL: dict[str, list[tuple[str, str]]] = {
    "instagram": CARRUSEL["instagram"],
    "facebook": CARRUSEL["facebook"],
    "x": CARRUSEL["x"],
}
# Reservadas para más vídeo: ("google.youtube", "CodeIA"), ("tiktok.profile", "Paulo Guachizaca").
