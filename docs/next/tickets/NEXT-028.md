---
id: NEXT-028
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-002, NEXT-003]
---
# NEXT-028 RoCoF nativo y derivado

## Objetivo
Comparar la salida nativa de RoCoF con la derivada de frecuencia usando una referencia física coherente. La evaluación debe identificar las muestras afectadas por discontinuidades de fase para evitar atribuirles una pendiente física inexistente.

## Alcance
Leer `src/openfreqbench/metrics/rocof.py` y los contratos de `src/openfreqbench/application/paired.py`. Escribir `src/openfreqbench/metrics/rocof_comparison.py` y `tests/unit/metrics/test_rocof_comparison.py`. Excluir cambios al cálculo interno de los estimadores.

## Trabajo
1. Definir la procedencia de cada serie y la diferencia temporal usada para derivar frecuencia.
2. Alinear tiempos, unidades y máscaras de referencia con las salidas disponibles.
3. Marcar discontinuidades de fase y el soporte temporal de la derivada afectada.
4. Informar errores nativos y derivados con cobertura separada y política explícita de exclusión.

## Aceptación
- [x] Una rampa de 2 Hz/s produce una derivada de 2 Hz/s en muestras interiores.
- [x] Un salto de fase identifica el intervalo afectado sin crear una referencia de RoCoF infinita.
- [x] Una salida nativa ausente queda declarada como tal y no se sustituye por cero.

## Verificación
Ejecutar `python -m pytest tests/unit/metrics/test_rocof_comparison.py`.

## Evidencia

Cuatro controles de RoCoF verifican rampa, salto de fase, ausencia y alineación temporal con huecos. Se informa la cobertura común y las dos procedencias.
