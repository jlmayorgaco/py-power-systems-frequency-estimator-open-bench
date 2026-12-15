---
id: NEXT-033
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-025, NEXT-015]
---

# NEXT-033 Bandas y diferencias Monte Carlo

## Objetivo
Visualizar la dispersión de las realizaciones Monte Carlo y la diferencia pareada entre métodos. Las bandas deben permitir interpretar la variabilidad temporal y reconocer cuántos ensayos contribuyen a cada punto. La leyenda debe explicar qué representa cada percentil y permitir distinguir una reducción real del error de un cambio en la muestra disponible.

## Alcance
Leer `src/openfreqbench/plotting/mc_summary.py`, las estadísticas de NEXT-025 y el archivo de trazas de NEXT-015. Escribir en `src/openfreqbench/plotting/mc_bands.py` y `tests/unit/plotting/test_mc_bands.py`. Excluir nuevas simulaciones y cambios en las reglas estadísticas.

## Trabajo
1. Consumir percentiles P10, P50 y P90 con sus conteos de muestras válidas.
2. Dibujar la banda y la mediana sobre una base temporal común.
3. Mostrar diferencias por semilla compartida y señalar los pares excluidos por falta de validez.

## Aceptación
- [x] Los percentiles graficados coinciden con los resultados estadísticos de un conjunto conocido.
- [x] La diferencia pareada conserva el orden y la identidad de las semillas.
- [x] Un conjunto sin pares válidos produce una salida explícita sin banda engañosa.

## Verificación
`python -m pytest tests/unit/plotting/test_mc_bands.py`

## Evidencia

Cuatro pruebas verifican percentiles, recuentos, orden de las semillas, máscaras y ausencia de pares. Se exportan figuras sin red.
