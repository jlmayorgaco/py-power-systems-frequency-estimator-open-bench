---
id: NEXT-026
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-003]
---
# NEXT-026 Establecimiento con censura

## Objetivo
Medir el tiempo de establecimiento de la métrica m30 después del evento. El resultado debe distinguir los ensayos que alcanzan la banda y permanecen en ella de aquellos cuyo seguimiento termina antes de confirmar el criterio.

## Alcance
Leer `src/openfreqbench/metrics/event_windows.py` y `src/openfreqbench/metrics/frequency.py`. Escribir `src/openfreqbench/metrics/settling.py` y `tests/unit/metrics/test_settling.py`. Excluir cambios a escenarios y estimadores.

## Trabajo
1. Definir m30, la banda de tolerancia y la duración mínima de permanencia en segundos.
2. Buscar desde el evento el primer tramo válido que cumpla la banda durante toda la permanencia requerida.
3. Interrumpir el tramo ante muestras inválidas y registrar el horizonte de observación cuando exista censura.
4. Devolver el tiempo relativo al evento, el indicador de censura y la razón del resultado.

## Aceptación
- [x] Con muestreo de 1 kHz y permanencia de 10 ms, un tramo dentro de banda desde 20 ms confirma establecimiento a 20 ms.
- [x] Una salida de banda antes de completar la permanencia reinicia la búsqueda.
- [x] Una traza que termina a 25 ms sin confirmación queda censurada.

## Verificación
Ejecutar `python -m pytest tests/unit/metrics/test_settling.py`.

## Evidencia

Cuatro controles comprueban la permanencia dentro de ±30 mHz, reinicio ante hueco o salida de banda y censura al finalizar la traza.
