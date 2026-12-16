---
id: NEXT-024
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-023]
---
# NEXT-024 Coste por fase y repetición

## Objetivo

Medir coste de CPU por fase, memoria y variación entre repeticiones bajo un entorno registrado. Los tiempos deben ser interpretables junto con la configuración y las condiciones de ejecución.

## Alcance

Leer `src/openfreqbench/profiling/` y `src/openfreqbench/metrics/availability.py`. Escribir `src/openfreqbench/profiling/phases.py` y `tests/unit/profiling/test_phases.py`. Excluir cambios al estimador, ejecución distribuida y publicación de datos.

## Trabajo

1. Separar inicialización, procesamiento y cierre con medición de CPU del proceso.
2. Registrar memoria, método de medición y limitaciones de la plataforma.
3. Repetir con entradas y configuración idénticas y guardar versiones del entorno.
4. Resumir las repeticiones con unidades y conservar errores de medición.
5. Separar una receta de perfilado de la matriz científica. La primera mide repeticiones sobre trazas ya seleccionadas. La segunda no repite el estimador para obtener tiempos.

## Aceptación

- [x] Tres repeticiones producen tres registros por fase y un resumen reproducible de sus conteos.
- [x] Una repetición con error conserva su estado y no aporta un tiempo cero.
- [x] Un número de repeticiones menor que uno genera un error en el perfilado.
- [x] Un contador comprueba una sola pasada científica por par método–realización y coste ausente si no se solicitó perfilado.

## Verificación

Ejecutar `python -m pytest tests/unit/profiling/test_phases.py` después de implementar las pruebas indicadas.

## Evidencia

Cinco pruebas comprueban las fases, medianas, contadores y fallos de repetición, el estado del trazador de memoria y la única pasada científica sin tiempos inventados.
