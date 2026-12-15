---
id: NEXT-016
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-012]
---

# NEXT-016 Conservar fallos en el denominador del ensayo

## Objetivo

Añadir una política explícita de continuar tras un fallo de un estimador. Mantener la interrupción inmediata como opción predeterminada del SDK.

## Alcance

Modificar `src/openfreqbench/application/paired.py` y crear `tests/unit/application/test_trial_failures.py`. No capturar errores de configuración, interrupciones o fallos de la fuente como si fueran mediciones válidas.

## Trabajo

1. Definir TrialFailure con semilla, identidad, etapa, tipo y diagnóstico acotado. Distinguir sin arranque, hueco, excepción y salida truncada.
2. Conservar los métodos completados. Contabilizar previstos, intentados, válidos y fallidos sin rellenar cifras.
3. Probar el control de continuidad y el modo estricto con un estimador que falla a mitad del registro.

## Aceptación

- [x] Tres semillas por dos métodos y un fallo arrojan seis intentos, cinco éxitos y dos pares completos.
- [x] El método fallido carece de puntuación y queda identificable en el resultado.
- [x] En modo estricto se propaga el error original. KeyboardInterrupt nunca se absorbe.

## Verificación

`python -m pytest -q tests/unit/application/test_trial_failures.py tests/integration/test_paired_ibr.py`

## Evidencia

En tests/unit/application/test_trial_failures.py y tests/integration/test_paired_ibr.py pasaron 11 pruebas. Se ejercitaron seis intentos, cinco éxitos, dos parejas, fallo de arranque, hueco, truncamiento, interrupción y propagación de errores. Las trazas restauradas y nativas conservan contadores.
