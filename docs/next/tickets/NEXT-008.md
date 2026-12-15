---
id: NEXT-008
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-002]
---
# NEXT-008 Verificación de la referencia IBR histórica

## Objetivo

Cuantificar el efecto de la referencia inconsistente de P03 en las comparaciones históricas. Conservar el artículo y documentar qué resultados cambian cuando la frecuencia se deriva de la fase.

## Alcance

Leer `docs/next/PLAN.md`, `src/openfreqbench/scenarios/g4/ibr_fault_v1.py` y la evidencia portable de P03 en `tests/fixtures/ibr_reference/`. Escribir casos sintéticos en esa carpeta y pruebas en `tests/regression/test_ibr_reference.py`. Consultar P03 en un entorno separado si está disponible. Excluir cambios al artículo y a su código.

## Trabajo

1. Reconstruir la discrepancia de la semilla 20260612 alrededor de 99,973 ms de rampa.
2. Contrastar los 56,781 Hz de la referencia histórica con los 60,236 Hz derivados de la fase y comprobar la igualdad del voltaje en el interior de la rampa. La portadora parte de 60 Hz. Para la semilla 20260612 usar pendiente 2,570145151243162 Hz/s, evento en 0,9678266048607786 s, frecuencia impuesta 56,80127903921245 Hz y modulación de fase cosenoidal de 0,05 rad a 1 Hz.
3. Identificar las 510 filas de treinta semillas. Conservar salidas, parámetros y modo originales. Recalcular solo con trazas compatibles o una réplica etiquetada y marcar como pendiente cualquier agregado que requiera datos no disponibles.
4. Guardar un caso sintético mínimo con procedencia, unidades y procedimiento reproducible. Evitar dependencias de P03 en integración continua.

## Aceptación

- [x] Reproducir ambos valores con tolerancia declarada de 0,001 Hz.
- [x] Contabilizar 510 filas y treinta semillas antes de comparar agregados.
- [x] Incluir contraprueba que detecte una referencia incompatible con la fase.
- [x] Registrar diferencias y señalar cualquier evidencia histórica no disponible.

## Verificación

Ejecutar `python -m pytest tests/regression/test_ibr_reference.py` después de crear las pruebas y los casos portables.

## Evidencia

Se verificaron 510 identidades únicas, 17 métodos y 30 semillas en los CSV de P03. El índice público guarda hashes sin redistribuir resultados. La semilla 20260612 reproduce 56,780617 y 60,236285 Hz. Tres pruebas de regresión pasan. Sin trazas compatibles no se recalcularon los agregados.
