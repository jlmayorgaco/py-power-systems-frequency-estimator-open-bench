---
id: NEXT-044
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-024, NEXT-060, NEXT-064, NEXT-063]
---

# NEXT-044 Decidir qué núcleos pasan a producción

## Objetivo
Validar C++ contra el mejor camino Python compatible y la referencia escalar. Considerar Numba o Rust si resuelven un límite medido. WASM responde a instalación y portabilidad, requiere otro ensayo. La evaluación debe considerar tiempo de ejecución, coste de integración y compatibilidad con el equipo disponible. El informe debe separar los tiempos de preparación de los tiempos de ejecución repetida y describir el punto de equilibrio.

## Alcance
Leer los resultados de coste de NEXT-024 y `src/openfreqbench/profiling/timing.py`. Escribir el protocolo en `docs/next/acceleration_evaluation.md` y las pruebas de análisis en `tests/unit/test_acceleration_evaluation.py`. Excluir cambios de arquitectura y dependencias obligatorias sin evidencia favorable.

## Trabajo
1. Predefinir tamaños, umbrales y memoria máxima antes de medir. Incluir una matriz corta, un barrido con estimadores externos y una carga representativa de la adquisición de P03. Registrar resultados de NEXT-060 como prueba inicial.
2. Medir calentamiento, preparación, compilación, transferencia, muestreo, estimación, métricas, persistencia y renderizado por separado y en conjunto. Comparar un trabajador y el límite previsto con seis repeticiones alternadas o más.
3. Registrar incertidumbre, limitaciones y criterio de parada para cada alternativa.

## Aceptación
- [x] Las comparaciones identifican equipo, versiones, condiciones y mejora mediana de la tarea completa. Exigir al menos 2× en la carga objetivo y memoria dentro del límite para proponer un cambio de predeterminado.
- [x] Una salida numéricamente incompatible invalida la mejora de velocidad.
- [x] Si ninguna alternativa supera el umbral acordado, se documenta el cierre sin cambios arquitectónicos.

## Verificación
`python -m pytest tests/unit/test_acceleration_evaluation.py`

## Evidencia

Se midieron 21 ejecuciones de ocho semillas contando calentamiento, persistencia y renderizado. Python 4,42382 s y C++ 0,94359 s con cuatro hilos. Las 14 comparaciones superaron la puerta de paridad. No se propone cambio global. La adquisición de 17 métodos y el adaptador externo carecen de paridad nativa. Se registró coste conjunto de simulación, no por núcleo.
