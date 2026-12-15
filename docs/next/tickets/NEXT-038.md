---
id: NEXT-038
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-017, NEXT-037]
---

# NEXT-038 Wheel limpio y CI multiplataforma

## Objetivo
Construir e instalar el wheel en entornos limpios de Windows, macOS y Linux. La prueba debe demostrar que la interfaz de línea de comandos funciona desde el paquete instalado. La prueba debe evitar que la instalación importe accidentalmente módulos desde el directorio de trabajo del repositorio.

## Alcance
Leer `pyproject.toml`, `src/openfreqbench/cli/app.py` y la decisión de procedencia. Escribir en `.github/workflows/wheel.yml` y `tests/integration/test_installed_wheel.py`. Ajustar la configuración de empaquetado cuando la prueba detecte archivos omitidos. Excluir publicaciones en registros externos.

## Trabajo
1. Preparar una matriz de sistemas y versiones de Python admitidas.
2. Construir el wheel e instalarlo en un entorno virtual sin acceso al árbol fuente.
3. Ejecutar la versión de la CLI y un ensayo mínimo con archivos temporales.

## Aceptación
- [x] Cada sistema de la matriz instala el wheel y ejecuta el ensayo.
- [x] La prueba registra la ruta del paquete instalado.
- [x] Un wheel sin un recurso necesario falla de forma visible.

## Verificación
`python -m pytest tests/integration/test_installed_wheel.py`

## Evidencia

Se construyó el wheel y se ejecutó fuera del checkout. Dos pruebas locales y seis instalaciones limpias en Ubuntu, Windows y macOS con Python 3.10 y 3.13 en [GitHub Actions](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49676443459).
