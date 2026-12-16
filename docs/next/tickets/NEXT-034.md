---
id: NEXT-034
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-030, NEXT-024]
---

# NEXT-034 Mapa de severidad y Pareto

## Objetivo
Presentar los resultados ATLAS mediante un mapa de severidad y una frontera de Pareto. El coste debe representar únicamente mediciones de equipo compatibles con la comparación realizada. Las unidades y la identidad del equipo deben quedar visibles para que el lector pueda interpretar los compromisos entre precisión y coste.

## Alcance
Leer `src/openfreqbench/plotting/pareto.py`, las salidas ATLAS de NEXT-030 y los costes de NEXT-024. Escribir en `src/openfreqbench/plotting/atlas_severity.py` y `tests/unit/plotting/test_atlas_severity.py`. Excluir cambios en el barrido y estimaciones de coste sin procedencia.

## Trabajo
1. Validar dimensiones de severidad y unidades de los resultados.
2. Dibujar el mapa con escala y celdas ausentes identificables.
3. Filtrar costes incompatibles por equipo o condiciones de medición y calcular la frontera con los puntos restantes.

## Aceptación
- [x] El mapa conserva los valores y marca las combinaciones ausentes.
- [x] La frontera excluye puntos dominados en un ejemplo calculable.
- [x] Una contraprueba con equipos distintos impide construir una frontera conjunta y explica la causa.

## Verificación
`python -m pytest tests/unit/plotting/test_atlas_severity.py`

## Evidencia

Cinco pruebas cubren celdas sin datos, dominancia y exclusión de costes de CPU incompatibles por equipo o condiciones. El coste se toma de mediciones separadas.
