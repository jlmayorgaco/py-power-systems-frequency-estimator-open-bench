---
id: NEXT-039
status: done
priority: P1
agent: luna_evidence
depends_on: [NEXT-015, NEXT-035]
---

# NEXT-039 Paquete privado de reproducción

## Objetivo
Preparar un paquete portable para reproducir y verificar resultados sin conexión. Su contenido debe permanecer privado hasta que el propietario autorice una distribución específica. El manifiesto debe permitir identificar las versiones necesarias y declarar cualquier dependencia que no se incluya en el paquete.

## Alcance
Leer las interfaces de TraceStore de NEXT-015 y `src/openfreqbench/reports/report_model.py`. Escribir en `src/openfreqbench/reports/reproduction_bundle.py` y `tests/unit/reports/test_reproduction_bundle.py`. Excluir datos personales, rutas absolutas y cualquier envío externo.

## Trabajo
1. Definir un manifiesto con versiones, configuración, semillas y huellas de archivos.
2. Incluir solo los resultados autorizados y recursos necesarios para la verificación.
3. Implementar una comprobación local de integridad y documentar los requisitos de reproducción.

## Aceptación
- [x] Un paquete se verifica después de trasladarlo a otra carpeta.
- [x] El manifiesto permite identificar la configuración y las trazas incluidas.
- [x] Una modificación de un archivo invalida su huella y genera un diagnóstico.

## Verificación
`python -m pytest tests/unit/reports/test_reproduction_bundle.py`

## Evidencia

Prueba de copia, traslado, verificación y alteración de una traza. El paquete solo copia evidencias sintéticas verificadas. No transmite datos y rechaza archivos adicionales.
