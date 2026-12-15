---
id: NEXT-074
status: done
priority: P1
agent: luna_engine
depends_on: [NEXT-071]
---

# NEXT-074 Consolidar el despliegue Docker de CPU

## Objetivo

Usar un Dockerfile mantenible que instale la CLI y compile la biblioteca C++ en Linux.

## Alcance

Dockerfile raíz, `.dockerignore`, `compose.yaml`, compatibilidad con docker/, automatización y documentación.

## Trabajo

1. Excluir entornos locales y datos privados del contexto. Compilar e instalar con etapas separadas.
2. Usar un usuario sin privilegios, configuración de hilos y montajes locales. Mostrar una receta previsualizable.
3. Validar la configuración y ejecutar el flujo de ejemplo dentro del contenedor cuando el motor esté disponible.

## Aceptación

- [x] La imagen runtime contiene wheel instalado y biblioteca sin toolchain.
- [x] El usuario puede ejecutar la CLI sin cuenta ni servicios externos. Los archivos de salida quedan accesibles localmente.

## Verificación

`python -m pytest -q tests/integration/test_study_cli.py`

## Evidencia

Se construyó `openfreqbench:local` para Linux usando Docker Compose. Verificado UID 10001, CLI 0.2.0.dev0 y ejecución nativa sin compilador en runtime. `study run` produjo 192 puntuaciones para 32 semillas, `verify` validó las trazas y `report --window-ms 50` generó otra comparación sin red. No se subió ninguna imagen.
