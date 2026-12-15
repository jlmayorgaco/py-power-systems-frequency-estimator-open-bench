---
id: NEXT-029
status: todo
priority: P1
agent: luna_science
depends_on: [NEXT-005]
---
# NEXT-029 Separación del ajuste

## Objetivo
Establecer una barrera verificable entre ajuste y evaluación. El diagnóstico EKF de P03 usa un escalón de 50 a 52 Hz y 2700 configuraciones para estudiar sensibilidad. Sus resultados no acreditan rendimiento confirmatorio.

## Alcance
Leer `src/openfreqbench/tuning/grid_search.py` y `src/openfreqbench/tuning/models.py`. Escribir `src/openfreqbench/tuning/protocol.py` y `tests/unit/tuning/test_protocol.py`. Excluir cambios al EKF y ejecución de barridos completos.

## Trabajo
1. Definir un protocolo congelado con semillas de ajuste, validación y prueba disjuntas.
2. Registrar el espacio de búsqueda, objetivo, presupuesto y huella de configuración antes de evaluar.
3. Permitir el diagnóstico de P03 con semilla 42, muestreo de 10 kHz y malla de 2700 combinaciones.
4. Rechazar reutilización de semillas y cambios del espacio congelado durante la confirmación.

## Aceptación
- [ ] La malla diagnóstica declarada contiene exactamente 2700 combinaciones.
- [ ] Dos protocolos equivalentes generan la misma huella.
- [ ] Una semilla compartida entre ajuste y prueba provoca un error y bloquea la evaluación.

## Verificación
Ejecutar `python -m pytest tests/unit/tuning/test_protocol.py`.

## Evidencia
Pendiente.
