---
id: NEXT-022
status: doing
priority: P1
agent: luna_engine
depends_on: [NEXT-012]
---
# NEXT-022 Declaración y validación de causalidad

## Objetivo

Comprobar las declaraciones de causalidad de cada método mediante pruebas de prefijos y bloques. La validación debe documentar qué información futura permite el protocolo y qué diferencias se observaron.

## Alcance

Leer los contratos de `EvaluationProtocol` y `src/openfreqbench/application/paired.py`. Escribir `src/openfreqbench/validation/causality.py` y `tests/unit/validation/test_causality.py`. Excluir cambios internos a los estimadores y ajustes de rendimiento.

## Trabajo

1. Definir declaraciones de modo, cadencia y presupuesto de muestras futuras.
2. Comparar salidas de prefijos con el tramo correspondiente de una señal completa.
3. Comparar procesamiento por bloques y por muestras bajo las mismas condiciones.
4. Registrar discrepancias, tolerancias y límites de la prueba.

## Aceptación

- [ ] Un método que copia la muestra actual supera prefijos de 10 y 20 muestras.
- [ ] Un método que usa la última muestra para toda la salida falla cuando cambia el sufijo.
- [ ] Una declaración con presupuesto futuro negativo se rechaza.

## Verificación

Ejecutar `python -m pytest tests/unit/validation/test_causality.py` después de implementar las pruebas indicadas.

## Evidencia

Pendiente.
