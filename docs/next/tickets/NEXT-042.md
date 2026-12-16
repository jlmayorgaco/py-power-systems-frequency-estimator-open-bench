---
id: NEXT-042
status: doing
priority: P2
agent: luna_engine
depends_on: [NEXT-039]
---

# NEXT-042 Exportación local para publicación

## Objetivo
Añadir el comando local `ofb publish --dry-run` para preparar una exportación revisable. La operación debe mostrar qué archivos y campos serían incluidos mediante una lista explícita de elementos permitidos. La vista previa debe poder examinarse sin crear conexiones y debe identificar los motivos de cada exclusión.

## Alcance
Leer `src/openfreqbench/cli/app.py` y `src/openfreqbench/reports/reproduction_bundle.py`. Escribir en `src/openfreqbench/cli/commands/publish.py`, registrar el comando en la CLI y añadir `tests/integration/test_publish_dry_run.py`. Excluir conexiones de red y cargas a servicios externos.

## Trabajo
1. Definir la lista de campos y archivos permitidos.
2. Preparar una vista previa local con inclusiones y exclusiones justificadas.
3. Probar la presencia de rutas privadas y secretos sintéticos en la entrada.

## Aceptación
- [ ] La vista previa enumera los elementos admitidos sin subir archivos.
- [ ] Los campos desconocidos quedan excluidos por defecto.
- [ ] Una prueba de privacidad confirma que rutas y secretos sintéticos no aparecen en la exportación.

## Verificación
`python -m pytest tests/integration/test_publish_dry_run.py`

## Evidencia
Pendiente
