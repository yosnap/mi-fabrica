"""Prueba mínima de conexión con el proveedor de modelos activo. No imprime la clave.

Uso: uv run python scripts/probar_llm.py [modelo]
"""

import sys

from pydantic import BaseModel

from fabrica.llm.clientes import crear_cliente

PREDETERMINADOS = {
    "anthropic": "claude-haiku-5-5",
    "openrouter": "anthropic/claude-haiku-5.5",
}


class Angulo(BaseModel):
    titulo: str
    puntuacion: int


nombre, cliente = crear_cliente()
modelo = sys.argv[1] if len(sys.argv) > 1 else PREDETERMINADOS.get(nombre)
if not modelo:
    sys.exit(f"Con '{nombre}' hay que indicar el modelo: probar_llm.py <modelo>")

print(f"proveedor={nombre} modelo={modelo}")
print(f"texto={cliente.texto('Responde solo con la palabra: lista', modelo, 40)!r}")
print(
    f"estructurado={cliente.estructurado('Dame un ángulo de contenido sobre IA y una puntuación de 1 a 10.', Angulo, modelo)}"
)
