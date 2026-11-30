# Publicar con Linkpost

La fábrica puede enviar lo aprobado a dos servicios de publicación: SocialBu (el de por defecto) y Linkpost. Cada
perfil elige el suyo; un perfil puede usar SocialBu y otro Linkpost sin que se mezclen cuentas ni claves.

## Qué es

Linkpost es un servicio de programación de publicaciones con API REST. La fábrica le sube los medios (imágenes o
vídeo) y crea el post en las cuentas que el perfil tenga indicadas. Autentica con una clave de la forma `lp_...`, que
se obtiene en Linkpost, en Developers > API.

## Los envíos son borradores

Todo lo que la fábrica envía a Linkpost se crea como borrador. No sale nada hasta que lo apruebas dentro de Linkpost.
El flujo de la fábrica no cambia: aprobar en Telegram deja la entrega «aprobada» y el envío lo lanzas tú con
`fabrica enviar <corrida>`; después, en Linkpost, revisas el borrador y lo apruebas.

## Elegir el servicio de un perfil

1. Abre el panel y entra en el perfil: `/p/<perfil>/ajustes`.
2. En la sección «Servicio de publicación», elige Linkpost.
3. Pega la clave de Linkpost y guarda.
4. Pulsa «Probar conexión»: la fábrica consulta las cuentas de Linkpost con esa clave y dice si funciona.

Al guardar se escribe `servicio = "linkpost"` en el `destinos.toml` del perfil (si ya existía, se hace antes una
copia `.bak`). La clave no vuelve nunca al navegador ni aparece en los mensajes de error.

## Dónde se guarda la clave

En el fichero `env` de la ficha del perfil, fuera del repositorio y con permisos 600:

```
~/.config/mi-fabrica/perfiles/<perfil>/env
```

La variable es `LINKPOST_API_KEY`. Si el perfil no la tiene, no publica: nunca recae en la clave de otro perfil ni en
la global. También puedes escribirla a mano en ese fichero en lugar de usar Ajustes.

## Formato de `destinos.toml`

El fichero vive en la ficha del perfil. Tiene una tabla por formato (`carrusel`, `reel`, `short`) y, dentro, una lista
de cuentas por red. Cada cuenta es un par `[tipo, nombre]`.

```toml
servicio = "linkpost"   # opcional: "socialbu" (por defecto) o "linkpost"

[carrusel]
instagram = [["instagram", "nombre_de_la_cuenta"]]
linkedin = [["linkedin", "nombre_de_la_cuenta"]]

[reel]
instagram = [["instagram", "nombre_de_la_cuenta"]]
tiktok = [["tiktok", "nombre_de_la_cuenta"]]
youtube = [["youtube", "nombre_de_la_cuenta"]]
```

Con Linkpost, el tipo de cuenta es el `platform` que Linkpost da a esa cuenta: `instagram`, `tiktok`, `youtube`,
`linkedin`, `x`, `facebook`, etc. Para cada formato y red, la fábrica usa el primer formato de post que la cuenta
admita (por ejemplo, un reel de Instagram o un carrusel de LinkedIn como documento).

## Advertencia: tipos y nombres de Linkpost, no de SocialBu

Al cambiar un perfil de SocialBu a Linkpost, no sirve dejar el `destinos.toml` como estaba. Los tipos de cuenta de
SocialBu (por ejemplo `instagram.api`) no existen en Linkpost, y los nombres deben coincidir con los de las cuentas
conectadas en Linkpost. Si no coinciden, la cuenta no se encuentra y el envío falla para esa red. Revisa cada línea
del fichero al cambiar de servicio.

## Si el perfil no puede publicar

Sin `destinos.toml`, con un `servicio` desconocido o sin la clave del servicio elegido, el perfil sigue produciendo y
aprobando contenido, pero lo aprobado se queda en `artefactos/<perfil>/` para subirlo a mano. Un valor de `servicio`
que no sea `socialbu` ni `linkpost` se rechaza con un mensaje que lista los admitidos.
