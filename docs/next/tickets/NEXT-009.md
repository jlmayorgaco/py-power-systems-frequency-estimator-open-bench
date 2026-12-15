---
id: NEXT-009
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-005]
---
# NEXT-009 Paridad de cruces por cero

## Objetivo

Determinar si el estimador ZCD entrega resultados equivalentes al procesar muestras individuales y bloques. Distinguir la implementación local Q1 de los métodos homónimos de P03.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f3_recursive/zero_crossing.py`, `tests/unit/estimators/test_zero_crossing.py` y `tests/regression/test_legacy_parity_zero_crossing.py`. Escribir pruebas nuevas en este último archivo y corregir el estimador local únicamente si se demuestra una diferencia dentro de su contrato. Excluir modificaciones de P03 y atribuciones de resultados entre implementaciones.

## Trabajo

1. Identificar el método, sus reglas de interpolación, estado y máscara de validez.
2. Comparar las rutas de paso y bloque con idénticas muestras y condiciones iniciales.
3. Construir señales sintéticas con cruces entre muestras, ruido y cruces espurios próximos. Usar también [-1, 1, -1, 1] a 10 kHz. La diferencia histórica de P03 (5.000 frente a 60 Hz) sirve como alerta. Q1 usa otro detector. En Q1 comparar los valores de run con update y la máscara solo donde se exponga explícitamente.
4. Registrar la primera discrepancia con índice, frecuencia y validez. Revisar por separado los siete casos históricos de P03 si existe evidencia portable.

## Aceptación

- [x] Comparar frecuencia y validez para cada muestra de las rutas equivalentes.
- [x] Cubrir al menos un cruce espurio y una frontera de bloque.
- [x] Detectar mediante contraprueba una pérdida deliberada de estado entre bloques.
- [x] Identificar explícitamente el origen de cada resultado y documentar divergencias pendientes.

## Verificación

Ejecutar `python -m pytest tests/regression/test_legacy_parity_zero_crossing.py` tras incorporar los casos de paridad.

## Evidencia

5 pruebas de paridad de Q1 en tests/regression/test_legacy_parity_zero_crossing.py. Sin diferencia de frecuencia, contraprueba del reinicio correcta. La máscara solo existe en update. No establece equivalencia con los siete casos históricos de P03.
