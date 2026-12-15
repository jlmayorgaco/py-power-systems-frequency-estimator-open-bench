---
id: NEXT-020
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-012]
---
# NEXT-020 Integración de funciones Python externas

## Objetivo

Permitir evaluar una función externa con firma `estimate(t_s, v_pu)` sin editar el registro de métodos. El adaptador debe respetar el protocolo de evaluación y declarar explícitamente su modo fuera de línea.

## Alcance

Leer `src/openfreqbench/application/paired.py` y los contratos de predicción y `EvaluationProtocol`. Escribir `src/openfreqbench/adapters/python_function.py` y `tests/unit/adapters/test_python_function.py`. Excluir cambios al registro y ejecución remota.

## Trabajo

1. Definir la entrada de tiempo y tensión y el formato esperado de la predicción.
2. Adaptar la función a una fábrica de método con identidad explícita.
3. Validar forma, unidades y máscara de validez antes de puntuar.
4. Declarar el modo fuera de línea y rechazar solicitudes de causalidad en línea.

## Aceptación

- [x] Una función constante de 60 Hz devuelve una predicción para cada muestra.
- [x] Una salida de longitud distinta produce un error descriptivo.
- [x] El adaptador no recibe referencias ni modifica el registro global.

## Verificación

Ejecutar `python -m pytest tests/unit/adapters/test_python_function.py` después de implementar las pruebas indicadas.

## Evidencia

19 pruebas de test_python_function.py correctas, incluidas función de 60 Hz, máscaras, salidas inválidas, copias privadas y run_paired. Ruff y mypy dirigidos pasan. Se usa Python local de confianza y las excepciones del estimador se propagan.
