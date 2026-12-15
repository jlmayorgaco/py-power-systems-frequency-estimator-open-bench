---
id: NEXT-050
status: doing
priority: P1
agent: luna_science
depends_on: [NEXT-002]
---
# NEXT-050 Catálogo dinámico versionado

## Objetivo

Definir escenarios básicos reproducibles para seno, escalones y rampas. Incluir controles de frecuencia nominal de 50 y 60 Hz y referencias coherentes con la fase.

## Alcance

Leer `src/openfreqbench/scenarios/g1/`, `src/openfreqbench/scenarios/g2/` y `src/openfreqbench/scenarios/_base.py`. Escribir las definiciones versionadas en la familia correspondiente y pruebas en `tests/unit/scenarios/test_dynamic_catalog.py`. Excluir escenarios compuestos y cambios a las métricas.

## Trabajo

1. Inventariar las variantes existentes y sus unidades.
2. Definir seno, escalones de ambos signos y rampas de ambos signos.
3. Derivar la fase por segmentos y documentar las discontinuidades.
4. Verificar los controles de 50 y 60 Hz con idénticas convenciones.

## Aceptación

- [ ] Identificar cada variante mediante un nombre y una versión estables.
- [ ] Comprobar frecuencia y pendiente en interiores de cada segmento.
- [ ] Detectar una referencia constante incorrecta durante una rampa.
- [ ] Repetir la generación con la misma semilla y obtener señales idénticas.

## Verificación

Ejecutar `python -m pytest tests/unit/scenarios/test_dynamic_catalog.py` al incorporar las pruebas.

## Evidencia

Pendiente.
