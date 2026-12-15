---
id: NEXT-072
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-071]
---

# NEXT-072 Medir el EKF en OpenCL de doble precisión

## Objetivo

Determinar si la GPU local justifica otra ruta de cálculo para el EKF.

## Alcance

Prototipo opcional `scripts/benchmark_ibr_opencl.py` y `scripts/probes/ekf_fp64.cl` fuera del SDK. Consultar `docs/next/ACELERACION.md`. No modificar dependencias base ni rendimiento declarado del experimento completo.

## Trabajo

1. Probar 8, 128 y 512 señales con cuatro hilos de CPU y GPU. Separar tiempo del dispositivo y tiempo total con transferencias.
2. Rechazar diferencias de máscara o de frecuencia superiores a 1e-8 Hz. Comparar sobre los mismos voltajes antes de recomendar una ruta.

## Aceptación

- [x] Medir nueve repeticiones alternadas por tamaño con compilación excluida.
- [x] Registrar driver, huellas, tiempos y error máximo. No activar esta vía en producción sin superar la CPU.

## Verificación

`python -m pytest -q tests/integration/test_native.py`

## Evidencia

`python scripts/benchmark_ibr_opencl.py --library build/native/ofb_kernels.dll` ejecutado con PyOpenCL en la Intel Arc local. Las máscaras coincidieron y la diferencia máxima fue 1,57e-13 Hz o menos. GPU más lenta en los tres tamaños. `tests/integration/test_native.py` pasó para la referencia CPU. Datos en `docs/next/evidencia/opencl-ibr.json`.
