---
id: NEXT-056
status: done
priority: P2
agent: luna_science
depends_on: [NEXT-054, NEXT-055]
---

# NEXT-056 Trazar requisitos y propuestas de perfiles PMU

## Objetivo

Crear un catálogo de criterios de ensayo que distinga requisitos documentados de hipótesis de investigación y muestre cobertura por requisito.

## Alcance

Crear `docs/next/profiles/pmu.md`, `src/openfreqbench/application/requirements.py` y `tests/unit/application/test_requirements.py`. Consultar únicamente fuentes autorizadas y evitar redistribuir normas.

## Trabajo

1. Definir campos para edición, cláusula, tipo de ensayo, clase, tasa, magnitud, tolerancia y evidencia. Registrar la procedencia de cada cifra.
2. Separar requisito verificado, propuesta de investigación, pendiente y no aplicable. Vincular el evaluador a protocolos versionados.
3. Crear fixtures de investigación con umbrales ilustrativos y remitir cada perfil normativo a revisión metrológica antes de habilitarlo.

## Aceptación

- [x] Falta de edición o cláusula impide habilitar una regla normativa.
- [x] Una propuesta de investigación permanece marcada aunque todos los casos cumplan sus umbrales.
- [x] El informe separa comprobación de software y certificación de equipo físico.

## Verificación

`python -m pytest -q tests/unit/application/test_requirements.py`

## Evidencia

Seis pruebas verifican procedencia de cada límite, edición y cláusula requeridas, revisión metrológica y estados de propuesta e indeterminación. Ningún perfil se activa como norma validada y la certificación del equipo queda sin evaluar.
