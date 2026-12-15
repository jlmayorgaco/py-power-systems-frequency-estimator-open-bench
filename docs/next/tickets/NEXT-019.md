---
id: NEXT-019
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-018, NEXT-016]
---
# NEXT-019 Paralelismo local determinista

## Objetivo

Ejecutar ensayos independientes con un límite explícito de trabajadores locales. El orden de finalización puede variar mientras las identidades, los resultados y los fallos conservan un orden reproducible.

## Alcance

Leer `src/openfreqbench/application/paired.py`, `src/openfreqbench/application/resume.py` y el contrato de fallos estructurados. Escribir `src/openfreqbench/application/parallel.py` y `tests/unit/application/test_parallel.py`. Excluir servicios distribuidos y cambios a los métodos.

## Trabajo

1. Distribuir por caso y semilla, con todos sus métodos. Limitar trabajadores, casos en vuelo y subprocesos de bibliotecas numéricas. Comparar hilos para bloques nativos y procesos para trabajo Python según memoria y coste real.
2. Asignar semillas antes de lanzar tareas y aislar el estado de cada estimador.
3. Recoger resultados y fallos por identidad en orden estable.
4. Comprobar equivalencia con ejecución secuencial, incluyendo fábricas de bloque y reanudación. Crear el adaptador en cada proceso, evitando transportar punteros o cierres nativos.

## Aceptación

- [x] Cuatro semillas con dos trabajadores producen las mismas identidades que una ejecución secuencial.
- [x] Un límite de cero trabajadores provoca un error.
- [x] Un fallo individual conserva su identidad y no elimina resultados independientes.

## Verificación

Ejecutar `python -m pytest tests/unit/application/test_parallel.py` después de implementar las pruebas indicadas.

## Evidencia

Seis pruebas con cuatro semillas, orden estable, límite en vuelo, fallo aislado y reanudación por huella de señal. El ejecutor utiliza hilos para bloques y no acelera código Python sujeto al GIL.
