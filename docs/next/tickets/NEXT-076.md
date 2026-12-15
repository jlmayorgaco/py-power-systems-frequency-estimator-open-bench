---
id: NEXT-076
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-017, NEXT-020, NEXT-021, NEXT-025]
---

# NEXT-076 Comparar métodos externos con las mismas señales de un estudio

## Objetivo

Reutilizar un estudio verificado y las salidas de sus dos métodos base sin exponer referencias en los archivos de entrada.

## Alcance

CLI de estudio, orquestación de importación, bootstrap parametrizable, informe externo, ejemplo de Python y pruebas de integración. Coordinar contratos con NEXT-020 y NEXT-021 antes del cierre.

## Trabajo

1. Exportar tiempo, tensión e identidad por semilla sin etiquetas.
2. Leer predicciones por semilla y método offline. Conservar ausencias y rechazar entradas ajenas.
3. Comparar mediante diferencias pareadas con ambas bases y registrar la procedencia. Incluir ejemplo Python ejecutable.

## Aceptación

- [x] La CLI acepta una carpeta CSV sin ejecutar código del productor.
- [x] El informe distingue pares observados y elegibles y detecta señales alteradas.
- [x] El ejemplo Python usa únicamente el tiempo y el voltaje.

## Verificación

`python -m pytest -q tests/integration/test_external_study.py tests/unit/stats/test_paired_bootstrap.py`

## Evidencia

10 pruebas de test_external_study.py y test_paired_bootstrap.py correctas. La ejecución conjunta con NEXT-020 y NEXT-021 pasó 42 pruebas. examples/my_estimator.py generó 32 CSV y un informe offline con 32 parejas elegibles en cada ventana frente a ambas bases. Hilbert usa información futura y sirve como demostración, sin afirmaciones de causalidad.
