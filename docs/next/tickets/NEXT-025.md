---
id: NEXT-025
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-004]
---
# NEXT-025 Bootstrap pareado por semilla

## Objetivo
Estimar la incertidumbre de la diferencia entre métodos usando los ensayos de `run_paired`. Cada remuestreo debe conservar el vínculo entre métodos y la realización física para que los intervalos reflejen la variación entre semillas.

## Alcance
Leer `src/openfreqbench/application/paired.py` y `src/openfreqbench/metrics/event_windows.py`. Escribir `src/openfreqbench/stats/paired_bootstrap.py` y `tests/unit/stats/test_paired_bootstrap.py`. Excluir cambios al ejecutor y a los resultados históricos.

## Trabajo
1. Definir la diferencia con signo y fijar el método de intervalo, nivel de confianza y semilla del generador.
2. Construir pares por semilla y ventana, detectar duplicados y conservar los motivos de exclusión.
3. Remuestrear semillas completas con reemplazo y devolver estimación, intervalo y denominadores previstos, observados y elegibles.
4. Documentar el tratamiento de pares inválidos y el mínimo necesario para inferencia.

## Aceptación
- [x] Tres diferencias de 1, 2 y 3 Hz producen una media de 2 Hz.
- [x] El mismo generador y semilla reproducen el intervalo.
- [x] Un par ausente reduce la cobertura declarada y una semilla duplicada genera un error.

## Verificación
Ejecutar `python -m pytest tests/unit/stats/test_paired_bootstrap.py`.

## Evidencia

8 pruebas correctas en `tests/unit/stats/test_paired_bootstrap.py`. IC percentil del 95 % con remuestreo por semilla, memoria acotada, media con un par y sin intervalo si hay menos de dos pares válidos.
