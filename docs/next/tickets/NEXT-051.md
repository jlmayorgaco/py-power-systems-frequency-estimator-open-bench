---
id: NEXT-051
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-050]
---
# NEXT-051 Perturbaciones aisladas del catálogo

## Objetivo

Añadir controles reproducibles de magnitud, fase, ruido, armónicos e interarmónicos. Mantener separadas las perturbaciones individuales y las combinaciones del escenario IBR.

## Alcance

Leer `src/openfreqbench/scenarios/g2/e4_voltage_mag_step_1pct.py`, `src/openfreqbench/scenarios/g3/` y `src/openfreqbench/scenarios/g4/ibr_fault_v1.py`. Escribir variantes versionadas en las familias correspondientes y pruebas en `tests/unit/scenarios/test_isolated_catalog.py`. Excluir cambios al caso IBR compuesto.

## Trabajo

1. Definir parámetros y unidades de cada perturbación aislada.
2. Documentar la referencia de frecuencia durante saltos de magnitud y fase.
3. Registrar semilla y amplitudes para ruido y componentes espectrales.
4. Verificar que cada variante modifica únicamente la condición declarada.

## Aceptación

- [x] Cubrir las cinco clases con parámetros y versiones identificables.
- [x] Comprobar determinismo y forma de tensión por variante.
- [x] Detectar mediante contraprueba un salto de fase interpretado como frecuencia permanente.
- [x] Mantener los compuestos IBR fuera del catálogo de perturbaciones aisladas.

## Verificación

Ejecutar `python -m pytest tests/unit/scenarios/test_isolated_catalog.py` después de añadir las pruebas.

## Evidencia

Nueve pruebas de variantes aisladas de magnitud, fase, ruido, armónicos e interarmónicos con metadatos de versión y repetibilidad.
