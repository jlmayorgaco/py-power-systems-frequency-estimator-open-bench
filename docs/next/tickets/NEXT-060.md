---
id: NEXT-060
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-004]
---

# NEXT-060 Probar núcleos C++ por bloque en Monte Carlo pareado

## Objetivo

Medir la viabilidad de intercambiar el bucle escalar por procesamiento nativo en el ensayo pareado, sin cambiar el resultado científico.

## Alcance

Crear el prototipo en `native/` y `src/openfreqbench/adapters/`. Incorporar el puerto de bloque en `application/paired.py`, receta reproducible en `scripts/` y pruebas. Evitar editar métodos originales o requerir compilador al instalar el SDK.

## Trabajo

1. Congelar una línea base Python para ZeroCrossing y EKF_Freq de Q1. Compilar C++ con FP estricto.
2. Comparar trazas y máscaras, entradas idénticas, orden de semillas, ventanas y errores. Informar las dos rutas con su entorno y dispersión.
3. Medir el flujo completo del piloto tras calentamiento. Registrar cuánto se acelera y qué sigue en Python.

## Aceptación

- [x] Mismas máscaras y huellas. Tolerancia absoluta 1e-8 Hz por muestra y métrica, sin tolerancia relativa.
- [x] Solo promover el backend como candidato si la mejora mediana completa supera 2x con al menos cinco repeticiones. Nunca omitir trabajo silenciosamente.
- [x] El camino Python se ejecuta sin compilador ni biblioteca compartida.

## Verificación

`python -m pytest -q tests/integration/test_paired_ibr.py tests/unit/application tests/integration/test_native.py`

## Evidencia

49 pruebas focalizadas superadas en Windows con la biblioteca cargada, incluyendo las de integración y el tablero. `python scripts/benchmark_native.py --library build/native/ofb_kernels.dll` comprobó ocho realizaciones, seis repeticiones calientes y una inicial. Medianas de 3,2024 y 0,01597 s. Máximo 8,53e-14 Hz entre trazas. Ver `docs/next/MOTOR.md` para alcance y límites del candidato.
