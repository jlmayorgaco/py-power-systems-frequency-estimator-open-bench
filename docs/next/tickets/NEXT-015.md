---
id: NEXT-015
status: done
priority: P0
agent: luna_engine
depends_on: [NEXT-013]
---

# NEXT-015 Guardar y recuperar trazas sin ejecutar métodos

## Objetivo

Implementar un almacén local de casos y ensayos que conserve la validez y permita leer predicciones para recalcular métricas.

## Alcance

Leer `src/openfreqbench/io/artifact_store.py` y `src/openfreqbench/core/checkpoint.py`. Definir el puerto en `src/openfreqbench/application/ports.py`, adaptador en `src/openfreqbench/io/trace_store.py` y pruebas en `tests/integration/test_trace_store.py`. Evitar archivos pickle y servicios remotos.

## Trabajo

1. Definir TraceStore con escritura, lectura y comprobación de integridad por identidad. Guardar datos numéricos sin objetos, referencia separada y metadatos JSON con versión.
2. Materializar la entrada una vez y mantener rutas relativas, unidades, tipos, dimensiones, semillas y SHA-256 por artefacto.
3. Escribir en temporal y confirmar por cambio de nombre. Rechazar colisiones, versiones desconocidas y rutas que escapen al paquete.

## Aceptación

- [x] Leer en un proceso nuevo desde otra carpeta conserva series, validez, huellas y estados nulos.
- [x] Alterar un byte impide reutilizar la entrada. Una escritura interrumpida queda fuera del manifiesto confirmado.
- [x] El caso de dos métodos contiene una sola copia de la señal.

## Verificación

`python -m pytest -q tests/integration/test_trace_store.py`

## Evidencia

8 pruebas correctas en `tests/integration/test_trace_store.py`. Lectura en proceso externo, NPZ sin objetos, identidad por método, huellas y confirmación atómica del directorio. La verificación local de integridad no acredita autoría.
