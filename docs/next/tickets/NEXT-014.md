---
id: NEXT-014
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-003, NEXT-008, NEXT-059]
---

# NEXT-014 Registrar equivalencias de P03 y perfiles históricos

## Objetivo

Definir un inventario auditable de los 36 índices del artículo y su campo auxiliar, con procedencia y condiciones de interpretación.

## Alcance

Leer `docs/next/PLAN.md` apartados 2 y 6 y como referencia P03 `src/analysis/metrics.py`. Escribir `docs/next/profiles/p03.yaml` y `tests/regression/test_p03_inventory.py`. Evitar imports de P03 y no introducir límites normativos nuevos.

## Trabajo

1. Asociar cada clave a definición, unidad, referencia, ventana, cobertura y estado de reproducción o revisión.
2. Marcar m9 como percentil 99,5 histórico, m11 y m12 para revisión dimensional, m15 a m17 como reglas locales y m30 como recuperación potencialmente censurada.
3. Separar equivalencia directa, transformación documentada y ausencia de equivalente. Describir diferencias de redondeo para m25.

## Aceptación

- [x] El perfil contiene los 36 índices y la resolución de m5 sin alias ambiguos.
- [x] Un archivo con dos m9 o unidad vacía falla en validación.
- [x] La prueba se ejecuta sin checkout externo y conserva los nombres históricos.

## Verificación

`python -m pytest -q tests/regression/test_p03_inventory.py`

## Evidencia

Se inventariaron m1 a m36 y la resolución auxiliar de m5 en profiles/p03.yaml. Tres pruebas de test_p03_inventory.py detectan identificadores repetidos y unidades vacías. No se declara conformidad normativa.
