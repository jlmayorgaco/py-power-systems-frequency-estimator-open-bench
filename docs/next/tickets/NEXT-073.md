---
id: NEXT-073
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-061, NEXT-071]
---

# NEXT-073 Extraer análisis, gráficos y reporte IBR fuera de los ejemplos

## Objetivo

Producir la misma evidencia desde el SDK instalado, CLI y ejemplo. Conservar compatibilidad del formato de demostración.

## Alcance

Responsable de `src/openfreqbench/stats/ibr.py`, `src/openfreqbench/plotting/ibr.py`, `src/openfreqbench/reports/ibr.py`, `examples/paired_ibr_report.py` y nuevas pruebas dedicadas. El coordinador implementa almacenamiento y CLI aparte.

## Trabajo

1. Separar los cálculos puros y el dibujo de la E/S manteniendo la API anterior del ejemplo.
2. Exportar un informe HTML autocontenido, tablas y figuras PNG/PDF/SVG. Incluir procedencia, ventanas, cobertura, errores por método y diferencias emparejadas.
3. Comprobar rampa y escalón, controles negativos y presentación de pares no disponibles.

## Aceptación

- [x] El usuario puede regenerar el informe sin estimadores ni código en examples.
- [x] Los títulos reflejan los parámetros reales. Sin red ni rutas inseguras en el HTML.
- [x] Tests de cobertura incompleta y artefactos generados pasan junto al ejemplo heredado.

## Verificación

`python -m pytest -q tests/integration/test_ibr_report.py tests/integration/test_ibr_publication.py`

## Evidencia

`tests/integration/test_ibr_publication.py` y `tests/integration/test_ibr_report.py` pasan. Informe offline HTML, PNG, PDF, SVG, CSV y JSON con encabezados de rampa y escalón, sustitución de ventana e intervalos opcionales. Se preservó el lector de demostraciones anteriores.
