---
id: NEXT-062
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-008, NEXT-014, NEXT-059]
---

# NEXT-062 Congelar la matriz histórica y su alternativa corregida

## Objetivo

Comparar agregados de P03 con filas identificables y separar reproducción histórica de correcciones.

## Alcance

Leer P03-FIGURAS.md y P03-CATALOGO.md. Crear `docs/next/profiles/phase2.yaml`, `scripts/check_phase2.py` y `tests/regression/test_phase2_matrix.py`. Utilizar datos sintéticos en CI, sin importar P03.

## Trabajo

1. Distinguir la selección en phase2-paper-grade.yaml del catálogo completo. Generar las claves de 14 escenarios por 17 métodos por 30 semillas sucesivas desde 20260609.
2. Validar la unicidad del cruce, informar faltantes y separar las 510 filas IBR_Multi_Event por etiqueta. Registrar parámetros y huellas cuando estén disponibles.
3. Importar métricas declaradas sin inferir trazas. Exportar diferencias original menos revisada solo con identidad de entrada demostrada y marcar cada imposibilidad.

## Aceptación

- [x] El inventario describe 7.140 posiciones y 510 afectadas sin declarar 7.140 trazas disponibles.
- [x] Una fila duplicada, una semilla ausente y un par de distinto voltaje se detectan independientemente.
- [x] El informe distingue referencia corregida, dato inalterado y caso que necesita nueva simulación.

## Verificación

`python -m pytest -q tests/regression/test_phase2_matrix.py`

## Evidencia

Seis pruebas sobre 7.140 claves previstas y 510 casos IBR. Se detectan duplicados, ausencias y diferencias de voltaje. Se exige la misma huella para exportar diferencias. El inventario no acredita trazas de los 7.140 ensayos.
