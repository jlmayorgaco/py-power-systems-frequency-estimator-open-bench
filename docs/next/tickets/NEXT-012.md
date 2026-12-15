---
id: NEXT-012
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-004]
---

# NEXT-012 Separar protocolo de evaluación y predicción

## Objetivo

Recalcular métricas desde trazas fijas cambiando solo las reglas. El perfil inicial debe reproducir las tres ventanas de NEXT-003.

## Alcance

Crear `src/openfreqbench/application/protocol.py` y `tests/unit/application/test_protocol.py`. Extraer la puntuación de `src/openfreqbench/application/paired.py`. Mantener la firma pública actual por defecto. No incluir serialización ni CLI.

## Trabajo

1. Definir EvaluationProtocol inmutable con identidad y versión, rejilla, ventanas, modo y regla de cobertura.
2. Extraer una función pura que reciba EventCase, frecuencia, máscara y protocolo. Mantener conteos y el orden declarado.
3. Hacer que el flujo actual delegue en ella y rechazar versiones y modos incompatibles. Añadir una ventana estacionaria de tiempo absoluto para señales sin evento. No inventar un evento en t=0.

## Aceptación

- [x] La salida actual permanece idéntica dentro de una tolerancia de 1e-12 Hz en los controles sintéticos.
- [x] Cambiar de 100 a 50 ms altera el conteo de 1000 a 500 a 10 kHz sin invocar un estimador.
- [x] Una máscara de longitud incorrecta y dos ventanas con la misma clave fallan antes de emitir puntuaciones.

## Verificación

`python -m pytest -q tests/unit/application/test_protocol.py tests/integration/test_paired_ibr.py`

## Evidencia

Pruebas del protocolo y del ejecutor confirmadas junto a NEXT-007 y 011 en una ejecución de 61 pruebas correctas. Cambiar la ventana intermedia conserva las predicciones. La política estacionaria usa tiempo absoluto. La ruta nativa conserva la resolución común de ventanas.
