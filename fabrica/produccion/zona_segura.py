"""Zona segura de los vídeos verticales 1080x1920: lo que la interfaz de la red no tapa.

Instagram, TikTok y YouTube Shorts dibujan encima del vídeo el usuario, el texto del post, el audio
y los botones. Medido en la vista previa de Instagram: abajo la interfaz ocupa desde y=1430 y a la
derecha los botones ocupan de x=980 en adelante. Todo texto o elemento que deba leerse en un vídeo
vertical (subtítulos, tarjetas, rótulos) se coloca dentro de esta zona.
"""

ANCHO, ALTO = 1080, 1920
MARGEN_SUPERIOR = 200
MARGEN_INFERIOR = 530  # el contenido legible acaba en y = ALTO - MARGEN_INFERIOR = 1390
MARGEN_IZQUIERDO = 70
MARGEN_DERECHO = 150  # más ancho que el izquierdo: los botones de la red van por ese lado
