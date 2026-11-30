# Guías alojadas

Al aprobar una entrega, la fábrica sube la guía en PDF al almacén que elija el perfil y guarda el enlace público.
El panel lo muestra en la ficha de la entrega. La guía nunca se sube antes de aprobar.

## Configurar desde el panel

En **Ajustes del perfil** (`/p/<perfil>/ajustes`, sección «Guías en PDF») eliges el almacén (Ninguno, Bunny o Google
Drive) y rellenas sus campos. Es por perfil. Al guardar, el panel escribe en los mismos sitios que ya leía el
alojamiento, así que lo editado a mano en `perfil.toml` y en el `env` sigue valiendo y se puede mezclar:

- `almacen_guias` en el `perfil.toml` (se quita si eliges «Ninguno»; el resto del fichero no se toca).
- Las claves en `<ficha>/env`, con permisos 600 (ver abajo). Elegir «Ninguno» conserva las claves.
- En Drive, el JSON de la cuenta de servicio se puede pegar en el formulario: se guarda en
  `<ficha>/drive-cuenta-servicio.json` con permisos 600 y `DRIVE_CUENTA_SERVICIO` apunta a él. También se puede
  indicar la ruta de un JSON que ya tengas.

Los secretos (clave de Bunny, JSON de la cuenta) nunca vuelven al navegador: el campo enseña «configurada» y, si lo
dejas vacío al guardar, se conserva el valor actual. Los errores de validación (p. ej. la URL pública de Bunny debe
empezar por `https://`, campos obligatorios) dicen qué falla sin citar valores, y no se guarda nada si hay alguno.

**Probar conexión** sube un PDF diminuto con la configuración ya guardada y lo borra después; muestra si ha ido bien o
el motivo del fallo (por ejemplo, clave rechazada). Guarda antes de probar si has cambiado algo.

## A mano: `perfil.toml`

```toml
almacen_guias = "bunny"   # "bunny", "drive" o ausente
```

Sin `almacen_guias` no se sube nada y no es un error (la ficha lo indica). Un valor distinto de `bunny` o `drive`
invalida la ficha.

## Credenciales: `env` del perfil

Van en `<ficha>/env` (permisos 600), junto a las demás claves del perfil; el panel las escribe aquí. Los perfiles
distintos de CodeIA no heredan las claves globales. Los mensajes de error nombran la variable que falta, nunca su
valor.

Bunny Storage (`almacen_guias = "bunny"`):

| Variable | Obligatoria | Qué es |
|----------|-------------|--------|
| `BUNNY_STORAGE_CLAVE` | sí | Clave de acceso de la zona de almacenamiento (cabecera `AccessKey`). |
| `BUNNY_STORAGE_ZONA` | sí | Nombre de la zona de almacenamiento. |
| `BUNNY_URL_PUBLICA` | sí | URL base pública de la zona (pull zone o CDN), p. ej. `https://mi-zona.b-cdn.net`. |
| `BUNNY_STORAGE_REGION` | no | Código de región (`ny`, `la`...) o host completo. Vacío: `storage.bunnycdn.com`. |
| `BUNNY_STORAGE_CARPETA` | no | Carpeta dentro de la zona; vacío: la raíz. |

Google Drive (`almacen_guias = "drive"`):

| Variable | Obligatoria | Qué es |
|----------|-------------|--------|
| `DRIVE_CUENTA_SERVICIO` | sí | Ruta al JSON de la cuenta de servicio. |
| `DRIVE_CARPETA_ID` | sí | Id de la carpeta de Drive, compartida con el correo de la cuenta de servicio como editora. |

El fichero se sube y se deja con permiso de lectura para «cualquiera con el enlace».

## Comportamiento

- El PDF se guarda con el nombre `<run_id>-guia-<hash corto>.pdf`.
- El enlace se anota en la tabla `guias_alojadas`. Si ya hay enlace no se vuelve a subir.
- Si falta configuración o la subida falla, la aprobación no se pierde: el motivo queda anotado y la ficha del panel
  lo muestra. Una nueva aprobación de esa entrega reintenta la subida.

## Llamada a la acción por red

Cuando la entrega tiene guía, a los textos pendientes (carrusel y reel) se les añade una línea con un marcador:

- Instagram: «He preparado una guía con todo esto: coméntame GUÍA y te la paso por privado.» Sin enlace; la
  automatización de SocialBu envía el mensaje privado.
- Resto de redes (X, Facebook, LinkedIn, YouTube, TikTok...): «Guía con todo esto: <enlace público>».

El marcador se resuelve al enviar a SocialBu y en la vista previa del panel, con la URL de `guias_alojadas`. Sin URL
(sin almacén o con la subida fallida) la línea se quita entera. Antes de aprobar, el panel muestra
«(enlace de la guía, se añade al aprobar)». Lo hace `fabrica/guia/cta.py`.

## Herramientas destacadas

Los prompts del guion, el reel, el carrusel y los textos por red piden el patrón «con esta skill hacemos esto»: el
nombre propio de la herramienta tal cual está en el catálogo y una frase que diga qué hace. La revisión de calidad
(`fabrica/calidad/herramientas.py`) penaliza la herramienta nombrada sin explicar (juez LLM) y la escrita sin su nombre
propio, p. ej. en minúsculas (comprobación determinista, también aplicada a los textos por red).
