# Guías alojadas

Al aprobar una entrega, la fábrica sube la guía en PDF al almacén que elija el perfil y guarda el enlace público.
El panel lo muestra en la ficha de la entrega. La guía nunca se sube antes de aprobar.

## Elegir el almacén: `perfil.toml`

```toml
almacen_guias = "bunny"   # "bunny", "drive" o ausente
```

Sin `almacen_guias` no se sube nada y no es un error (la ficha lo indica). Un valor distinto de `bunny` o `drive`
invalida la ficha.

## Credenciales: `env` del perfil

Van en `<ficha>/env` (permisos 600), junto a las demás claves del perfil. Los perfiles distintos de CodeIA no heredan
las claves globales. Los mensajes de error nombran la variable que falta, nunca su valor.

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
