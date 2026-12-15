---
id: NEXT-037
status: todo
priority: P0
agent: luna_review
depends_on: []
---

# NEXT-037 Procedencia y licencia del paquete

## Objetivo
Resolver la procedencia del código y los datos incluidos en la distribución. El dueño del proyecto debe revisar las opciones de licencia antes de aprobar cualquier cambio legal. La revisión debe distinguir la licencia del proyecto de los permisos aplicables a datos y componentes redistribuidos.

## Alcance
Leer `pyproject.toml`, `README.md` y los avisos de licencia presentes. Escribir el inventario y la decisión en `docs/next/package_provenance.md` y, tras aprobación del dueño, ajustar los metadatos afectados. Excluir relicenciar dependencias y asumir permisos sobre materiales externos.

## Trabajo
1. Inventariar componentes, origen, versiones y condiciones de distribución.
2. Registrar dudas y opciones para revisión del dueño.
3. Aplicar únicamente la decisión aprobada y añadir `tests/unit/test_package_provenance.py` para comprobar la coherencia de los metadatos. Separar versión de distribución, versión declarada por la CLI y versión de protocolo.

## Aceptación
- [ ] Cada componente distribuido tiene procedencia y versión identificables.
- [ ] La decisión incluye responsable y fecha de revisión.
- [ ] Un componente sin permiso documentado queda señalado como bloqueo de distribución.

## Verificación
`python -m pytest tests/unit/test_package_provenance.py`

## Evidencia
Pendiente
