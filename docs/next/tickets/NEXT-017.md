---
id: NEXT-017
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-011, NEXT-015]
---
# NEXT-017 CLI de recetas versionadas

## Objetivo

Permitir que una persona previsualice y ejecute una receta versionada desde Typer. La vista previa debe mostrar el protocolo efectivo, los métodos, las semillas y el destino sin iniciar estimadores ni escribir resultados.

## Alcance

Leer `src/openfreqbench/cli/app.py`, `src/openfreqbench/application/paired.py` y los contratos de `ExperimentSpec` y `TraceStore`. Escribir `src/openfreqbench/cli/recipes.py`, integrar el comando en `src/openfreqbench/cli/app.py` y crear `tests/unit/cli/test_recipes.py`. Excluir cambios de algoritmos.

## Trabajo

1. Definir comandos de previsualización y ejecución que reciban la ruta de una receta.
2. Validar versión y parámetros antes de construir las fábricas.
3. Mostrar el resumen efectivo y conectar la ejecución al caso de uso pareado y al almacén.
4. Traducir errores de entrada a mensajes claros y códigos de salida no nulos.

## Aceptación

- [x] Una receta con dos métodos y tres semillas anuncia seis evaluaciones.
- [x] La previsualización no crea archivos ni llama a los estimadores.
- [x] Una versión desconocida termina con código distinto de cero.

## Verificación

Ejecutar `python -m pytest tests/unit/cli/test_recipes.py` después de implementar las pruebas indicadas.

## Evidencia

Comprobado el flujo `ofb study init/plan/run/verify/report` desde fuentes, paquete instalado y contenedor. Las pruebas de CLI y del flujo integrado pasaron. Se conservan los comandos de suites y el ejemplo independiente. La receta v1 admite dos métodos IBR.
