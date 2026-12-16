---
id: NEXT-040
status: doing
priority: P1
agent: luna_review
depends_on: [NEXT-038, NEXT-039]
---

# NEXT-040 Protocolo de piloto externo

## Objetivo
Documentar un protocolo de piloto externo que permita evaluar la instalación, integración y réplica independiente. Este ticket prepara el procedimiento y sus criterios de revisión. La plantilla debe separar las observaciones del participante de las decisiones del responsable de aprobar la réplica.

## Alcance
Leer `docs/next/PLAN.md`, la documentación de la CLI y el manifiesto del paquete portable. Escribir en `docs/next/external_pilot.md` y `tests/unit/test_external_pilot_protocol.py`. Excluir contacto con terceros, envío de archivos y ejecución del piloto con participantes reales.

## Trabajo
1. Definir requisitos de entrada, consentimiento y tratamiento de datos privados.
2. Describir la instalación, la integración mínima y la verificación sin conexión.
3. Establecer una plantilla para registrar discrepancias, tiempos y decisiones del responsable.

## Aceptación
- [ ] El protocolo identifica responsables y criterios de éxito para cada etapa.
- [ ] La réplica exige comparar huellas y resultados declarados.
- [ ] Una discrepancia de versión impide declarar la réplica satisfactoria.

## Verificación
`python -m pytest tests/unit/test_external_pilot_protocol.py`

## Evidencia
Pendiente
