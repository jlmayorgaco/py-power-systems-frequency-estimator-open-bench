---
id: NEXT-047
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-005, NEXT-022]
---
# NEXT-047 Validación temporal de TFT

## Objetivo

Determinar el soporte temporal de TFT y verificar que sus estimaciones respeten el contrato de ventana y causalidad del piloto.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f2_window/tft.py` y los contratos de evaluación temporal en `src/openfreqbench/`. Escribir pruebas en `tests/regression/test_tft_window.py` y una ficha en `docs/next/validation/tft.md`. Excluir modificaciones a otros métodos y al protocolo general.

## Trabajo

1. Identificar el significado de la ventana, su avance y su instante de reporte.
2. Construir una señal estacionaria y otra con escalón conocido.
3. Medir cobertura al inicio y respuesta cerca de una frontera.
4. Registrar el soporte efectivo y cualquier requisito de muestras futuras.

## Aceptación

- [x] Asociar cada salida válida con sus índices de entrada.
- [x] Verificar la frecuencia estacionaria dentro de una tolerancia declarada.
- [x] Detectar mediante contraprueba una ventana centrada presentada como causal.
- [x] Excluir del piloto las configuraciones incompatibles con el presupuesto de retardo.

## Verificación

Ejecutar `python -m pytest tests/regression/test_tft_window.py` cuando estén disponibles las pruebas nuevas.

## Evidencia

Cinco pruebas específicas de TFT verifican soporte, régimen estacionario, escalón, causalidad y exclusión por presupuesto temporal. Se documentó el centro de la ventana frente al instante de entrega.
