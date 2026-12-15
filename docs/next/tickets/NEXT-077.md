---
id: NEXT-077
status: todo
priority: P1
agent: luna_review
depends_on: [NEXT-075]
---

# NEXT-077 Corregir el análisis de tipos de las rutas generales

## Objetivo

Recuperar una comprobación mypy reproducible sin desactivar reglas ni modificar los resultados científicos.

## Alcance

Paquete src/openfreqbench y pruebas de los módulos afectados. Preservar los cambios locales de los modelos, verificando qué archivos pertenecen a otros autores.

## Trabajo

1. Inventariar errores por módulo y corregir primero los tipos compartidos. En la auditoría local se encontraron 93 errores en 53 archivos.
2. Comprobar contratos de escenarios y mediciones con pruebas negativas y positivas.
3. Revisar las rutas smoke y de análisis y volver a medir sobre todo el paquete.

## Aceptación

- [ ] La misma orden mypy que usa CI termina sin errores.
- [ ] Se conserva la suite completa con C++ y sin nuevas exclusiones.

## Verificación

`python -m mypy src/openfreqbench --ignore-missing-imports` y `python -m pytest -q tests`

## Evidencia

Pendiente. Registrar comando, resultado y limitaciones.
