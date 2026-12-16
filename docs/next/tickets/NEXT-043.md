---
id: NEXT-043
status: done
priority: P2
agent: luna_engine
depends_on: [NEXT-041, NEXT-042]
---

# NEXT-043 Contrato declarativo de registro futuro

## Objetivo
Especificar un contrato API declarativo para un posible registro de experimentos. El diseño debe describir cuotas y estados de revisión sin habilitar un servicio ni ejecutar contenido de terceros. Las cuotas deben expresar sus unidades y límites para que una futura implementación pueda validarlas de manera consistente.

## Alcance
Leer `src/openfreqbench/reports/experiment_catalog.py` y `src/openfreqbench/cli/commands/publish.py`. Escribir el contrato en `docs/next/registry_api.md`, su esquema en `docs/next/registry_schema.json` y las pruebas en `tests/unit/test_registry_contract.py`. Excluir despliegue, autenticación operativa y ejecución de código ajeno.

## Trabajo
1. Describir solicitudes, respuestas e identificadores de recursos.
2. Definir cuotas declaradas y transiciones entre estados de revisión.
3. Validar ejemplos aceptados y rechazados contra el esquema.

## Aceptación
- [x] El esquema representa una entrada privada y una entrada aprobada.
- [x] Las cuotas y los estados quedan documentados con ejemplos.
- [x] Una transición inválida se rechaza en la prueba del contrato.

## Verificación
`python -m pytest tests/unit/test_registry_contract.py`

## Evidencia

Se validaron ambos ejemplos con JSON Schema 2020-12, incluidas las restricciones de revisión, cuotas y estados excluidos. Es un contrato local sin despliegue.
