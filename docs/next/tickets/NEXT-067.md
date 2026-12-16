---
id: NEXT-067
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-034, NEXT-066]
---

# NEXT-067 Completar la Figura 2 con distribución y fronteras de coste

## Objetivo

Componer la cuadrícula de 4 × 2 con los cinco paneles temporales y tres comparaciones cuantitativas.

## Alcance

Crear `src/openfreqbench/plotting/p03_dashboard.py` y `tests/integration/test_p03_dashboard.py`. Leer P03-FIGURAS.md y los módulos p20, p30 y p31.

## Trabajo

1. Panel 20 con distribución de m1 por método, familia y recuento real. Registrar explícitamente el filtro histórico de LKF2.
2. Paneles 30 y 31 de m2 en mHz y m5 en segundos contra m13 en microsegundos por muestra. Calcular dominancia en valores originales y conservar ceros aunque se dibujen con un piso.
3. Componer las posiciones originales, datos por panel, tabla de exclusiones e identificador de perfil. Separar hardware y políticas incompatibles.

## Aceptación

- [x] Un frente de Pareto calculado a mano coincide con la salida y un cero conserva su magnitud en el archivo.
- [x] Los ocho paneles permiten acceder a sus filas. No hay N fijo ni mezcla de costes de equipos diferentes.
- [x] El caso sin medidas de tiempo conserva los paneles científicos y marca los de coste como no disponibles.

## Verificación

`python -m pytest -q tests/integration/test_p03_dashboard.py`

## Evidencia

Cuatro pruebas integran ocho paneles, conservación del cero, dominancia, ausencia de medidas temporales y separación de condiciones de hardware. Son controles de la figura y sus tablas, sin atribuir resultados sintéticos al estudio original.
