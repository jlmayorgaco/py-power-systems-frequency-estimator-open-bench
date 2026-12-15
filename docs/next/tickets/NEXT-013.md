---
id: NEXT-013
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-011, NEXT-012]
---

# NEXT-013 Versionar la identidad de entradas y comparaciones

## Objetivo

Evitar reutilizaciones indebidas de caché cuando dos ensayos comparten semilla pero difieren en señales, parámetros o referencia.

## Alcance

Consultar `src/openfreqbench/core/run_identity.py`, `src/openfreqbench/core/hashing.py` y `src/openfreqbench/application/paired.py`. Crear `src/openfreqbench/application/identity.py` y `tests/unit/application/test_identity.py`. Mantener intactas las identidades históricas.

## Trabajo

1. Mantener la huella de tiempo y tensión. Añadir identidad separada para referencia, máscara, eventos y unidades.
2. Derivar clave de predicción de entrada, nominal, método, parámetros, modo, versión de código y pesos. Derivar clave de evaluación con referencia y protocolo.
3. Serializar de forma canónica con versión y SHA-256 completo. Rechazar valores no finitos en configuración y distinguir referencia ausente.

## Aceptación

- [x] Cambiar solo umbral o referencia conserva la clave de predicción y cambia la de evaluación.
- [x] Una muestra de voltaje distinta cambia ambas. El orden de claves de un diccionario no influye.
- [x] Nombres de archivo locales y hora de ejecución no entran en la identidad científica.

## Verificación

`python -m pytest -q tests/unit/application/test_identity.py`

## Evidencia

Dos pruebas correctas en `tests/unit/application/test_identity.py`. Huella completa sobre JSON canónico y arreglos, sin E/S. La clave de predicción y la evaluación cambian de forma independiente. La clave de evaluación incluye predicción, valores, máscara, evento, referencia, unidades y protocolo.
