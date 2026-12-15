---
id: NEXT-065
status: doing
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

- [ ] Seis filas y doce paneles trazan sus datos a seis identidades. No se usan raíces alternativas implícitas.
- [ ] Falta de señal se indica en ambos paneles afectados. No hay senoides de reemplazo.
- [ ] La prueba controla unidades y coordenadas de las marcas de evento.

## Verificación

`python -m pytest -q tests/unit/plotting/test_p03_scenarios.py`

## Evidencia

Pendiente. Registrar comando, resultado y limitaciones.
