---
id: NEXT-063
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-009, NEXT-045, NEXT-059]
---

# NEXT-063 Identificar pares de P03 mediante archivos de contraste

## Objetivo

Fijar casos de entrada para comparar un método Q1, su núcleo y la implementación de P03 como tres objetos diferentes.

## Alcance

Crear `tests/fixtures/p03/README.md`, `scripts/import_p03_cases.py` y `tests/regression/test_p03_contrast.py`. Trabajar con extractos redistribuibles o controles sintéticos explícitos. Mantener la procedencia externa.

## Trabajo

1. Exigir nominal, fs, vector temporal, parámetros, máscara disponible, unidades y huella de código en cada extracto. Señalar ausencias.
2. Usar una senoide de control, una rampa y un salto angular. Medir primer desacuerdo y error por región. Documentar las diferencias entre ZCD y ZeroCrossing y entre EKF y EKF_Freq.
3. Distinguir exactitud contra verdad, paridad entre motores y divergencia de definición. Registrar diferencias antes de fijar equivalencias.

## Aceptación

- [x] El informe de un par con diferentes nominales indica incompatibilidad.
- [x] La primera máscara divergente conserva índice y ambos valores.
- [x] El paquete se prueba sin instalar P03 ni tomar prestados resultados de otro método.

## Verificación

`python -m pytest -q tests/regression/test_p03_contrast.py`

## Evidencia

Ocho controles en test_p03_contrast.py para senoide, rampa y salto sintéticos. El manifiesto fija unidades y hashes. No se declara paridad de métodos históricos.
