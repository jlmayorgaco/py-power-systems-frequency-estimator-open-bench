---
id: NEXT-054
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-012, NEXT-015, NEXT-026]
---

# NEXT-054 Comparar dos reglas sobre las mismas predicciones

## Objetivo

Permitir proponer protocolos y explicar qué casos cambian al variar el umbral o la ventana. Evitar repetir algoritmos cuando las mediciones guardadas bastan.

## Alcance

Crear `src/openfreqbench/application/compare_protocols.py`, `examples/protocol_variants.yaml` y `tests/integration/test_compare_protocols.py`. No declarar cumplimiento normativo.

## Trabajo

1. Leer el almacén por puerto y validar referencia, cobertura, unidades, malla, latencia y versión.
2. Evaluar cada conjunto de reglas y clasificar casos estables, reclasificados y no evaluables. Devolver las causas por ensayo.
3. Exponer un resumen con ID de protocolo original y candidato, huellas e IDs de los ensayos que cambian.

## Aceptación

- [x] Para errores 0,01, 0,04 y 0,08 Hz, relajar el límite inclusivo de 0,03 a 0,05 Hz cambia solo el segundo caso.
- [x] Los valores nulos siguen indeterminados y ninguna ruta invoca un estimador.
- [x] Una malla incompatible exige repetir o aportar trazas adecuadas.

## Verificación

`python -m pytest -q tests/integration/test_compare_protocols.py`

## Evidencia

Cuatro pruebas de integración verifican límites inclusivos, conservación de nulos, necesidad de repetir ante malla incompatible y evaluación desde predicciones sin ejecutar el estimador.
