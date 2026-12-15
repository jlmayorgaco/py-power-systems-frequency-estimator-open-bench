---
id: NEXT-018
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-015]
---
# NEXT-018 Reanudación por identidad

## Objetivo

Reanudar una ejecución interrumpida reutilizando únicamente ensayos completos cuya identidad y archivos coincidan con la receta. Una escritura interrumpida debe dejar un estado recuperable y verificable.

## Alcance

Leer el contrato `TraceStore` en `src/openfreqbench/io/` y `src/openfreqbench/application/paired.py`. Escribir `src/openfreqbench/application/resume.py` y `tests/unit/application/test_resume.py`. Excluir cambios de estimadores, resultados históricos y formatos ajenos al almacén.

## Trabajo

1. Definir la identidad a partir de receta, protocolo, método, semilla y huella de entrada.
2. Consultar el almacén y verificar integridad antes de considerar un ensayo reutilizable.
3. Usar escrituras atómicas y distinguir archivos temporales de resultados confirmados.
4. Programar solo los ensayos pendientes y registrar motivos de rechazo.

## Aceptación

- [x] De cinco ensayos con tres confirmados se ejecutan dos pendientes.
- [x] Un archivo truncado no se acepta como resultado completo.
- [x] Un cambio de protocolo invalida la identidad anterior.

## Verificación

Ejecutar `python -m pytest tests/unit/application/test_resume.py` después de implementar las pruebas indicadas.

## Evidencia

Cinco pruebas de reanudación con tres de cinco registros recuperados, corrupción, protocolo distinto, escritura protegida e importación desde DirectoryTraceStore. Reutilización limitada a identidades completas.
