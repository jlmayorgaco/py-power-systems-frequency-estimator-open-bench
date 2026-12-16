---
id: NEXT-036
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-035]
---

# NEXT-036 Exportación para IEEE

## Objetivo
Exportar figuras vectoriales, un informe PDF y tablas LaTeX desde ReportModel. Los archivos deben conservar unidades, precisión declarada y referencias suficientes para incorporarlos a un manuscrito IEEE. La exportación debe mantener una nomenclatura estable para relacionar cada archivo con el escenario y método que originaron los resultados.

## Alcance
Leer `src/openfreqbench/reports/report_model.py`, `src/openfreqbench/reports/html_report.py` y `src/openfreqbench/plotting/styles.py`. Escribir en `src/openfreqbench/reports/ieee_export.py` y `tests/unit/reports/test_ieee_export.py`. Excluir cambios en las métricas y dependencias de servicios remotos.

## Trabajo
1. Exportar figuras vectoriales con dimensiones de columna configurables.
2. Generar el PDF con las figuras y los datos de procedencia del modelo.
3. Crear tablas LaTeX con unidades, escape de caracteres especiales y tratamiento de valores ausentes.

## Aceptación
- [x] Las figuras exportadas conservan elementos vectoriales y dimensiones solicitadas.
- [x] El PDF se abre y contiene las secciones previstas.
- [x] Una tabla con caracteres especiales produce LaTeX válido y una entrada inválida informa el problema.

## Verificación
`python -m pytest tests/unit/reports/test_ieee_export.py`

## Evidencia

Se comprobaron el PDF multipágina, la anchura SVG en milímetros, los elementos vectoriales y el escape de LaTeX. El exportador incluye datos y precisión en sources.json.
