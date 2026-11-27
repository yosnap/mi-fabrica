---
name: feedback-suite-completa-satura-pool
description: En mi-fabrica, la suite completa de pytest usa la base de datos real y puede saturar su pool de conexiones; en revisiones, ejecutar solo los tests de la rama
metadata:
  type: feedback
---

En las revisiones, ejecuta solo los tests de los ficheros tocados. No lances `uv run pytest -q` completo, y menos en segundo plano.

**Por qué:** el 2026-11-08 el coordinador cortó mi suite completa (código 144) porque saturaba el pool de la base de datos. La suite completa (402 tests) la ejecuta él, de una pasada, antes de integrar.

**Cómo aplicarlo:** usa `uv run pytest -q tests/<fichero>` más ruff, y di en el informe que la suite completa queda para quien integra.
