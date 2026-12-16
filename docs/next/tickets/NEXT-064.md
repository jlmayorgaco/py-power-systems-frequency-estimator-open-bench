---
id: NEXT-064
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-060]
---

# NEXT-064 Validar la biblioteca opcional en integración continua

## Objetivo

Comprobar ABI, memoria y precisión en instalaciones con y sin compilador antes de distribuir binarios.

## Alcance

Escribir `.github/workflows/native-kernels.yml`, `tests/integration/test_native_abi.py` y `docs/next/native-support.md`. Usar `scripts/build_native.py` y `tests/integration/test_native.py`. No publicar paquetes.

## Trabajo

1. Usar MSVC o clang en Windows, g++ en Linux y clang++ en macOS con una matriz de Python que cubra los extremos soportados.
2. Compilar en cada job, indicar OFB_NATIVE_LIBRARY explícitamente y fallar por símbolos ausentes, ABI distinta o ejecución omitida. Comprobar la suite ordinaria sin binario.
3. Añadir una compilación de diagnóstico con sanitizadores donde esté disponible y guardar versiones de compilador, flags, registro de pruebas y hashes.

## Aceptación

- [x] El trabajo nativo falla al pasar una ruta inexistente. Un export de versión incorrecto produce error controlado.
- [x] El trabajo base instala el wheel puro, ejecuta el ejemplo y lee el CSV sin carga de DLL.
- [x] Probar entradas no contiguas, reinicios y límites de longitud con FP estricto.

## Verificación

`python -m pytest -q tests/integration/test_native.py tests/integration/test_native_abi.py`

## Evidencia

Trece pruebas locales de ABI con DLL. La [matriz nativa](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49683924814) pasó en Linux, Windows y macOS con Python 3.10 y 3.13, junto con los sanitizadores y la ruta de instalación sin binarios.
