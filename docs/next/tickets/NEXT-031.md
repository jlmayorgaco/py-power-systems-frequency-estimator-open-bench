---
id: NEXT-031
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-015]
---

# NEXT-031 Figura de falla IBR

## Objetivo
Crear una figura reproducible de una falla IBR con una vista ampliada del evento. La figura debe permitir revisar la relación temporal entre la tensión y la frecuencia de referencia, siguiendo la intención visual de P03. La vista general debe conservar el contexto anterior y posterior para distinguir el inicio de la perturbación de la recuperación del sistema.

## Alcance
Leer `src/openfreqbench/plotting/scenario_plots.py` y las trazas archivadas mediante NEXT-015. Escribir en `src/openfreqbench/plotting/ibr_fault.py` y `tests/unit/plotting/test_ibr_fault.py`. Consultar la figura de P03 como referencia visual documentada en el plan. Excluir cambios en la generación física y nuevas ejecuciones de estimadores.

## Trabajo
1. Definir entradas con tiempo, tensión, referencia y límites de la ventana de falla.
2. Dibujar señales con ejes y unidades legibles, una ampliación y marcas del evento.
3. Colocar anotaciones según el espacio disponible y comprobar sus límites al renderizar.

## Aceptación
- [x] La figura muestra la señal y la referencia con una ventana que contiene la falla.
- [x] Las anotaciones quedan dentro del lienzo y no se solapan en el caso de prueba.
- [x] Una ventana inválida produce un error claro y verificable.

## Verificación
`python -m pytest tests/unit/plotting/test_ibr_fault.py`

## Evidencia

Cinco pruebas de la figura completa y la ampliación, límites de las anotaciones, unidades y ventana inválida. Se inspeccionó la traza de la semilla 2684470948.
