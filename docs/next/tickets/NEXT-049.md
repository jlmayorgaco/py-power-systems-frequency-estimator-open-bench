---
id: NEXT-049
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-005, NEXT-037]
---
# NEXT-049 Integración de SOGI PLL

## Objetivo

Evaluar una implementación de referencia de SOGI PLL para el piloto monofásico y distinguirla de SOGI FLL y SRF PLL disponibles localmente.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f0_pll/sogi_fll.py` y `src/openfreqbench/estimators/monophasic/f0_pll/srf_pll.py`. Escribir el adaptador justificado en esa familia y pruebas en `tests/regression/test_sogi_pll_pilot.py`. Registrar licencia y procedencia en `docs/next/validation/sogi_pll.md`. Excluir código externo sin licencia compatible.

## Trabajo

1. Revisar la referencia y sus condiciones de uso antes de integrar.
2. Documentar las diferencias de observador, lazo y salida de frecuencia.
3. Validar arranque, escalones positivos y negativos y respuesta a cambios de fase.
4. Medir error y retardo con las mismas señales para cada implementación disponible.

## Aceptación

- [x] Registrar licencia y versión de la referencia utilizada.
- [x] Demostrar respuesta a escalones de ambos signos.
- [x] Detectar una sustitución deliberada por salida nominal constante.
- [x] Mantener identificadores distintos para PLL y FLL.

## Verificación

Ejecutar `python -m pytest tests/regression/test_sogi_pll_pilot.py` después de integrar las pruebas.

## Evidencia

Implementación SOGI_PLL diferenciada y aviso MIT de P03 incluido en el wheel. Ensayo sintético a 60 Hz de escalones ±1 Hz y salto de fase. RMSE de régimen de 0,0295 Hz. No se extrapola a 50 Hz.
