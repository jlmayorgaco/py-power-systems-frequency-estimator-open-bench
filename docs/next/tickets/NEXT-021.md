---
id: NEXT-021
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-012, NEXT-015]
---
# NEXT-021 Importación de predicciones CSV

## Objetivo

Incorporar predicciones producidas en MATLAB, C++ o Rust mediante archivos CSV. La importación debe preservar la procedencia y permitir evaluación posterior sin ejecutar código del productor.

## Alcance

Leer `src/openfreqbench/io/readers.py` y los contratos de `EvaluationProtocol` y `TraceStore`. Escribir `src/openfreqbench/io/prediction_csv.py` y `tests/unit/io/test_prediction_csv.py`. Excluir intérpretes externos y cambios a los productores.

## Trabajo

1. Definir columnas obligatorias de tiempo, frecuencia y validez junto con metadatos de identidad.
2. Leer el archivo y comprobar unidades, orden temporal y rejilla declarada.
3. Vincular la predicción con la huella de entrada y el protocolo correspondiente.
4. Guardar la procedencia y emitir errores para filas incompatibles.

## Aceptación

- [x] Un CSV de diez muestras a 1 kHz conserva diez tiempos y valores.
- [x] Tiempos duplicados o una huella distinta bloquean la importación.
- [x] Ningún contenido del CSV se interpreta como código ejecutable.

## Verificación

Ejecutar `python -m pytest tests/unit/io/test_prediction_csv.py` después de implementar las pruebas indicadas.

## Evidencia

13 pruebas de test_prediction_csv.py correctas. Lectura de cuatro columnas, control de tiempos y huella por fila, detección de cambios del archivo, máscara y evaluación por protocolo. Ruff y mypy dirigidos pasan. La rejilla debe conservar los tiempos al convertirlos a float64.
