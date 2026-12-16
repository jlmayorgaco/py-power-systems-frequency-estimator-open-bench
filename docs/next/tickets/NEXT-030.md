---
id: NEXT-030
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-025, NEXT-029]
---
# NEXT-030 Barridos pareados ATLAS

## Objetivo
Construir barridos de severidad ATLAS que comparen métodos sobre realizaciones compartidas y permitan estudiar ambos signos de la perturbación. Cada punto debe conservar identidad, cobertura y procedencia para contrastes posteriores.

## Alcance
Leer `src/openfreqbench/application/paired.py`, `src/openfreqbench/stats/paired_bootstrap.py` y `src/openfreqbench/tuning/protocol.py`. Escribir `src/openfreqbench/application/atlas.py` y `tests/unit/application/test_atlas.py`. Excluir cambios a algoritmos y publicación de resultados.

## Trabajo
1. Definir una malla de severidades y signos con unidades y parámetros físicos explícitos.
2. Resolver semillas reservadas mediante el protocolo congelado y compartir cada realización entre métodos.
3. Ejecutar los pares por punto y conservar huellas, fallos, cobertura y denominadores.
4. Agregar diferencias con bootstrap pareado y señalar comparaciones incompatibles.

## Aceptación
- [x] Tres magnitudes, dos signos y cuatro semillas producen 24 casos antes de multiplicar por métodos.
- [x] Dentro de cada caso ambos métodos reciben la misma huella de señal.
- [x] Una semilla de ajuste o una huella discrepante bloquea el contraste correspondiente.

## Verificación
Ejecutar `python -m pytest tests/unit/application/test_atlas.py`.

## Evidencia

Cuatro pruebas confirman 24 casos antes de multiplicar por método, la realización compartida y la exclusión de semillas fuera de prueba o hashes discrepantes.
