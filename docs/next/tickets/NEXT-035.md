---
id: NEXT-035
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-032, NEXT-033]
---

# NEXT-035 Informe HTML reproducible

## Objetivo
Definir un modelo común ReportModel y generar un informe HTML automático a partir de resultados guardados. El informe debe poder abrirse sin conexión y reunir la procedencia, las métricas y las figuras disponibles. La estructura debe facilitar la lectura de resultados parciales y permitir incorporar nuevas figuras sin modificar la lógica que organiza las secciones.

## Alcance
Leer `src/openfreqbench/reports/scenario_report.py`, `src/openfreqbench/reports/suite_report.py` y las figuras de NEXT-032 y NEXT-033. Escribir en `src/openfreqbench/reports/report_model.py`, `src/openfreqbench/reports/html_report.py` y `tests/unit/reports/test_html_report.py`. Excluir llamadas a estimadores y servicios externos.

## Trabajo
1. Definir campos tipados para identidad, configuración, semillas, métricas y figuras.
2. Adaptar resultados persistidos al modelo y generar HTML con recursos locales incorporados.
3. Escapar texto procedente de resultados y mostrar explícitamente los datos ausentes.

## Aceptación
- [x] Un modelo de prueba genera un informe con identidad, métricas y figuras.
- [x] El HTML funciona sin solicitudes de red y conserva caracteres especiales.
- [x] Un resultado incompleto muestra su ausencia y una entrada inválida produce un error comprobable.

## Verificación
`python -m pytest tests/unit/reports/test_html_report.py`

## Evidencia

El modelo se alimenta exclusivamente de trazas leídas y validadas. Dos pruebas de HTML cubren gráficos incorporados, escape de texto, datos ausentes y errores. Un control de 32 semillas produjo 192 registros y 32 pares en 100 ms.
