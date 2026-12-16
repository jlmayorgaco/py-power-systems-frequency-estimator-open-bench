---
id: NEXT-052
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-009, NEXT-045, NEXT-046, NEXT-047, NEXT-048, NEXT-049, NEXT-051, NEXT-017]
---
# NEXT-052 Receta del piloto comparativo

## Objetivo

Definir una receta reproducible de seis métodos y ocho familias de escenarios. Declarar las expectativas y exclusiones de cada combinación antes de ejecutar la comparación.

## Alcance

Leer las fichas en `docs/next/validation/`, los registros en `src/openfreqbench/core/` y la CLI disponible en `src/openfreqbench/`. Escribir la receta en `docs/next/pilot.md` y pruebas en `tests/integration/test_pilot_recipe.py`. Excluir métodos sin validar y capacidades incompatibles con el protocolo.

## Trabajo

1. Confirmar los seis métodos elegibles y sus versiones.
2. Enumerar seno, escalones, rampas y las cinco clases de perturbación según el catálogo aprobado.
3. Crear también `examples/pilot_6x8.yaml` con la versión del protocolo y los 48 casos candidatos. Registrar por combinación la referencia, ventanas, cobertura y expectativa. Las señales sin evento necesitan una ventana estacionaria explícita.
4. Documentar exclusiones, semillas y comando de ejecución mediante la CLI.

## Aceptación

- [x] Contabilizar 48 combinaciones y justificar cada exclusión.
- [x] Verificar identidad de señales y referencias dentro de cada comparación.
- [x] Detectar mediante contraprueba una capacidad declarada sin validar.
- [x] Conservar resultados faltantes con su motivo y procedencia.

## Verificación

Ejecutar `python -m pytest tests/integration/test_pilot_recipe.py` para validar la receta.

## Evidencia

El plan contiene 48 candidatos, 13 elegibles y 35 exclusiones razonadas. El piloto local de las tres semillas obtuvo 39 resultados, sin ausencias. La configuración RLS usa decimación 10 conforme a NEXT-048. La corrida exploratoria adicional contiene los 144 resultados sin clasificarlos. No es un ranking de las combinaciones excluidas.
