---
id: NEXT-058
status: done
priority: P0
agent: luna_evidence
depends_on: [NEXT-006]
---

# NEXT-058 Trazar experimentos y figuras de P03 hasta sus datos

## Objetivo

Inventariar la migración real de los experimentos, imágenes y reportes de P03 hacia el producto.

## Alcance

Leer P03 d5abb98 sin modificar sus archivos. Crear `docs/next/P03-FIGURAS.md`. No ejecutar estudios de coste alto ni importar P03 en la aplicación.

## Trabajo

1. Rastrear recetas y archivos hasta funciones, transformaciones y salidas.
2. Registrar qué se preserva, qué se corrige y qué falta por implementar en cada caso.

## Aceptación

- [x] Cada panel del dashboard 4 × 2 tiene trazas, métrica, ejes y fuente identificados.
- [x] Distinguir un artefacto publicado de un gráfico de diagnóstico y un plan sin ejecutar.

## Verificación

`python -m pytest -q tests/unit/test_next_tickets.py`

## Evidencia

`docs/next/P03-FIGURAS.md` revisado contra `d5abb98` y los ocho módulos de panel. `python -m pytest -q tests/unit/test_next_tickets.py` dentro de la selección de 49 pruebas superadas. Inspección de recetas, sin atribuir identidad editorial.
