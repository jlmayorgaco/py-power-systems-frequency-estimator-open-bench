---
id: NEXT-057
status: done
priority: P2
agent: luna_engine
depends_on: [NEXT-012, NEXT-021]
---

# NEXT-057 Consumir capturas reales con referencia opcional

## Objetivo

Conectar reproducciones locales COMTRADE y CSV de OpenDSS sin asumir que contienen frecuencia de referencia fiable.

## Alcance

Consultar `src/openfreqbench/scenarios/adapters/`. Crear `src/openfreqbench/adapters/playback.py` y `tests/integration/test_playback.py` con entradas pequeñas en tmp_path. No usar archivos de terceros en CI.

## Trabajo

1. Validar canal, escalado, base de tensión, reloj y muestreo. Declarar segmento y referencia si existe.
2. Conservar la máscara de datos ausentes y las restricciones de uso. Impedir publicación automática de la captura.
3. Habilitar gráficas y comparaciones relativas sin error absoluto cuando falte una referencia trazable.

## Aceptación

- [x] Un CSV de 0,1 ms de paso identifica 10 kHz. Un tiempo duplicado se rechaza.
- [x] Sin referencia, RMSE y TVE no tienen valor numérico.
- [x] Dos instrumentos sobre la misma captura pueden producir una diferencia relativa identificada como tal.

## Verificación

`python -m pytest -q tests/integration/test_playback.py`

## Evidencia

Cuatro pruebas de CSV y COMTRADE ASCII incluyen el muestreo de 10 kHz, tiempos duplicados, referencia no disponible y comparación relativa. Las capturas quedan restringidas a uso local.
