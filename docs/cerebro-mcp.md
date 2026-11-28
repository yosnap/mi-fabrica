# Conocimiento desde el cerebro de AgoraOne (MCP)

Cada perfil puede complementar el blog y sus hechos con notas propias indexadas en el cerebro de AgoraOne, consultadas en modo solo lectura por MCP (`stdio`).

## Configuración global (`~/.config/mi-fabrica/env`)

El comando del servidor MCP se define en el entorno del servicio, nunca en el repositorio:

```bash
CEREBRO_MCP_COMANDO=uv
CEREBRO_MCP_ARGS=["run","--directory","/ruta/a/agoraone/core","--frozen","--quiet","python","-m","agora_core.brain_mcp"]
# Opcional si los datos de AgoraOne no están en su carpeta por defecto:
# CEREBRO_MCP_DATA_DIR=/ruta/a/datos-agoraone
# Opcional, tiempo máximo por consulta en segundos (por defecto 20):
# CEREBRO_MCP_TIMEOUT_S=20
```

Si `CEREBRO_MCP_COMANDO` está vacío o AgoraOne no responde, la fábrica avisa y sigue funcionando con el blog sin interrumpir la generación de ideas ni el guion.

## Configuración por perfil (`perfil.toml`)

```toml
[cerebro]
activo = true
carpetas = ["MarcaA", "Academia/Workshops"]
limite_busqueda = 20   # opcional (1..20, por defecto 20)
max_notas = 3          # opcional (1..10, por defecto 3)
```

- Con `activo = true`, `carpetas` es obligatorio y debe listar al menos una carpeta válida.
- El servidor `brain_mcp` busca en todo el vault y devuelve el campo `folder` de cada nota. La fábrica pide por defecto el límite máximo (`20`) y descarta cualquier resultado fuera de `carpetas` antes de leer el contenido con `leer_nota` o pasarlo al modelo.
- Las carpetas permitidas deben contener solo texto propio: las frases en primera persona de sus notas se aceptan como respaldo de vivencias del perfil en ideas y guion.
- `CEREBRO_MCP_TIMEOUT_S` acota la consulta completa (arranque del MCP, búsqueda y lecturas). Es aproximado: tras agotarse, cerrar el subproceso puede tardar unos segundos más.
- Si tras filtrar por carpeta quedan `0` resultados, la fábrica registra y muestra un aviso explícito.

## Comandos

```bash
fabrica cerebro estado [--perfil <perfil>]
fabrica cerebro buscar "consulta" [--perfil <perfil>]
```
