---
id: NEXT-011
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-004]
---

# NEXT-011 Resolver una receta versionada antes de ejecutar

## Objetivo

Definir ExperimentSpec v1 para la matriz local. Separar la entrada YAML del plan validado sin alterar la CLI antigua.

## Alcance

Leer `src/openfreqbench/core/config_models.py` y `src/openfreqbench/application/paired.py`. Crear `src/openfreqbench/application/spec.py`, `src/openfreqbench/io/recipes.py`, `examples/paired_ibr.yaml` y `tests/unit/application/test_spec.py`. Evitar importar YAML en la aplicación.

## Trabajo

1. Describir ID y versión, escenario con parámetros, lista de métodos con variantes, modo, master_seed, número de realizaciones y protocolo.
2. Cargar YAML en el borde, prohibir campos desconocidos y validar capacidades, colisiones, tipos y parámetros incompatibles antes de instanciar estimadores.
3. Expandir el calendario con SeedSchedule y devolver un plan inmutable que incluya valores por defecto y el orden declarado.

## Aceptación

- [x] La receta de tres semillas, dos métodos y tres ventanas predice 18 filas.
- [x] Reordenar claves no altera los valores efectivos.
- [x] ID duplicado, versión futura, cero ensayos y combinación de rampa con frecuencia impuesta fallan antes de generar señales.

## Verificación

`python -m pytest -q tests/unit/application/test_spec.py`

## Evidencia

14 pruebas en `tests/unit/application/test_spec.py` correctas. Se verificó la proyección de 18 filas y el rechazo de tipos, colisiones, claves inesperadas, parámetros físicos y versiones incorrectas antes de construir una señal. La versión 1 cubre IBR_Fault_v1, ZeroCrossing y EKF_Freq con parámetros por defecto.
