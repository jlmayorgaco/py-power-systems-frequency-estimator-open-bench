---
id: NEXT-065
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-031, NEXT-058, NEXT-062]
---

# NEXT-065 Reconstruir las seis filas de la Figura 1

## Objetivo

Construir una vista reproducible de los seis escenarios de la Figura 1 con procedencia y tiempos en cada fila.

## Alcance

Crear `src/openfreqbench/plotting/p03_scenarios.py` y `tests/unit/plotting/test_p03_scenarios.py`. Leer la sección Figura 1 de P03-FIGURAS.md y las entradas de TraceStore.

## Trabajo

1. Materializar GRID_SPECS como datos versionados con títulos, ID exacto, marcas, escalas y límites. Usar orden de P03 y dos columnas de tensión y frecuencia.
2. Obtener cada fila de una única realización trazable. Declarar si se importó, reconstruyó o simuló de nuevo.
3. Exportar datos de panel y SVG con descripción accesible. Reservar el espacio si falta un caso.

## Aceptación

- [x] Seis filas y doce paneles trazan sus datos a seis identidades. No se usan raíces alternativas implícitas.
- [x] Falta de señal se indica en ambos paneles afectados. No hay senoides de reemplazo.
- [x] La prueba controla unidades y coordenadas de las marcas de evento.

## Verificación

`python -m pytest -q tests/unit/plotting/test_p03_scenarios.py`

## Evidencia

Cuatro pruebas con registros controlados validan 12 paneles, marcas de eventos, CSV, SVG accesible y gestión de ausencias. El almacén local IBR_Fault_v1 no equivale a los seis originales de P03. No se afirma reproducción de sus datos históricos. Con scripts/replay_p03_overview.py y la revisión d5abb987 de P03 se volvieron a simular los seis generadores con semilla 20260612. El SVG de doce paneles, CSV y metadatos locales registran origen resimulated.
