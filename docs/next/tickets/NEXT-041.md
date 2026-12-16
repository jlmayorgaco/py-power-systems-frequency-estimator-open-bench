---
id: NEXT-041
status: done
priority: P2
agent: luna_evidence
depends_on: [NEXT-039]
---

# NEXT-041 Catálogo estático revisado

## Objetivo
Diseñar un catálogo estático para experimentos cuya publicación haya recibido revisión manual. Cada entrada debe mostrar información autorizada y conservar su vínculo con el paquete de origen. El catálogo debe conservar la fecha y el responsable de cada aprobación para facilitar revisiones posteriores de las entradas.

## Alcance
Leer `src/openfreqbench/reports/reproduction_bundle.py` y `src/openfreqbench/reports/report_model.py`. Escribir en `src/openfreqbench/reports/experiment_catalog.py` y `tests/unit/reports/test_experiment_catalog.py`. Excluir alojamiento, ejecución de código y publicación automática.

## Trabajo
1. Definir campos públicos mínimos y estados de revisión.
2. Generar páginas estáticas únicamente para entradas aprobadas de forma explícita.
3. Validar enlaces locales y escapar texto procedente de los metadatos.

## Aceptación
- [x] Una entrada nueva permanece privada por defecto.
- [x] Una entrada aprobada muestra únicamente los campos autorizados.
- [x] Una entrada con contenido ejecutable se presenta como texto o se rechaza sin ejecutarse.

## Verificación
`python -m pytest tests/unit/reports/test_experiment_catalog.py`

## Evidencia

Una prueba comprueba el estado privado inicial, el escape de contenido ejecutable, los enlaces locales y la exclusión de la identidad del revisor.
