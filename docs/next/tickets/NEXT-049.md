---
id: NEXT-049
status: doing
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

- [ ] Registrar licencia y versión de la referencia utilizada.
- [ ] Demostrar respuesta a escalones de ambos signos.
- [ ] Detectar una sustitución deliberada por salida nominal constante.
- [ ] Mantener identificadores distintos para PLL y FLL.

## Verificación

Ejecutar `python -m pytest tests/regression/test_sogi_pll_pilot.py` después de integrar las pruebas.

## Evidencia

Pendiente.
