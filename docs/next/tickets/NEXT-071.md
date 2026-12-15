---
id: NEXT-071
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-060, NEXT-061]
---

# NEXT-071 Reducir el tiempo del barrido IBR con CPU multinúcleo

## Objetivo

Acelerar el barrido de ocho semillas y dos métodos conservando resultados completos. Evaluar también mil semillas con memoria acotada.

## Alcance

Acotar a IbrFaultV1, los dos métodos C++ existentes y lotes de ruido. Adaptar el ejemplo con una opción, añadir un corredor, medición alternada y prueba de integración. Mantener el camino de referencia y la ejecución general de NEXT-019 separados.

## Trabajo

1. Construir la parte determinista una vez por ejecución y variar únicamente el ruido en cada semilla. Conservar señal, referencia y SHA-256 originales.
2. Limitar tareas en vuelo, recoger en orden de SeedSchedule y usar la misma función de métricas. Comprobar también escalón, ventanas truncadas y semilla final de un lote parcial.
3. Medir con 1, 2, 4 y 8 trabajadores y la ruta C++ previa en la misma sesión. Incluir creación y cierre de trabajadores y validación por separado. Informar el resultado con mil casos.

## Aceptación

- [x] Al menos 20 repeticiones para la carga corta. Objetivo de mediana inferior a 8 ms y mejora de 2× frente a C++ previo con todos los campos.
- [x] Exigir igualdad de huellas, semillas, máscaras, salidas y métricas con C++ previo. Prohibir datos o predicciones precalculadas entre repeticiones.
- [x] Indicar coste de concurrencia y duración completa para mil ensayos. Registrar si no se alcanza el objetivo.

## Verificación

`python -m pytest -q tests/integration/test_ibr_parallel.py tests/integration/test_native.py tests/integration/test_ibr_report.py`

## Evidencia

`python -m pytest -q tests/integration/test_ibr_parallel.py tests/integration/test_native.py tests/integration/test_ibr_report.py` incluido en 122 pruebas focalizadas correctas. `scripts/benchmark_ibr_cpu.py` verificó exactamente las 1.000 semillas con 4 y 8 trabajadores. Medianas completas en memoria de 5,9013 ms para ocho semillas y 460,5039 ms para mil frente a 15,7646 y 1.574,395 ms. Ver `docs/next/ACELERACION.md` y `docs/next/evidencia/cpu-ibr.json`.
