---
id: NEXT-066
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-032, NEXT-033, NEXT-058]
---

# NEXT-066 Reproducir los cinco paneles temporales de la Figura 2

## Objetivo

Reproducir la alineación y la cobertura de los paneles 00, 01, 10, 11 y 21.

## Alcance

Escribir `src/openfreqbench/plotting/p03_tracking.py` y `tests/unit/plotting/test_p03_tracking.py`. Leer P03-FIGURAS.md, `mega_dashboard2_time_utils.py` y los cinco módulos de panel como referencia.

## Trabajo

1. Fijar las cinco mallas de 900 puntos con unidades y orígenes específicos. En 21 mantener el tiempo absoluto.
2. Alinear por evento y semilla. Interpolar solo tramos contiguos válidos. Separar modo histórico y versión revisada con conteo de soporte.
3. Exportar tiempos, medianas, n por punto, referencias y huellas. Rechazar referencias incompatibles entre métodos.

## Aceptación

- [x] Un hueco interior y los bordes sin soporte quedan ausentes, sin extrapolación.
- [x] Desplazar una misma falla en tiempo absoluto produce la misma curva relativa dentro de la tolerancia.
- [x] Cada panel se reproduce de su tabla sin llamar al motor.

## Verificación

`python -m pytest -q tests/unit/plotting/test_p03_tracking.py`

## Evidencia

Cuatro pruebas de trazas sintéticas deterministas cubren mallas de 900 puntos, orígenes, huecos y reconstrucción tabular del panel. Sin archivos de predicciones históricos no se afirma réplica del experimento.
