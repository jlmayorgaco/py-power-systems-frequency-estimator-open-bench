---
id: NEXT-070
status: doing
priority: P2
agent: luna_science
depends_on: [NEXT-057, NEXT-058]
---

# NEXT-070 Distinguir simulación dinámica y sustitución sintética en IEEE 39

## Objetivo

Importar las cuatro clases de evento de andes_ieee39.py con su origen explícito.

## Alcance

Escribir `src/openfreqbench/adapters/ieee39.py` y `tests/integration/test_ieee39_import.py`. Usar fixtures locales con metadatos, sin instalar ANDES en CI base.

## Trabajo

1. Definir evento, barras, tiempo, semilla, versión de red, origen y variables disponibles. Distinguir frecuencia de barra de tensión instantánea.
2. Separar andes_dynamic y synthetic_fallback en identidades y filtros. Conservar el motivo del fallo si se usó sustitución.
3. Validar unidades y capacidad de evaluación sin inventar referencias o formas de onda.

## Aceptación

- [ ] Los dos orígenes jamás se agregan por defecto.
- [ ] Una frecuencia de barra sin voltaje no entra en un método que requiere muestras de tensión.
- [ ] Cada uno de los cuatro eventos mantiene su identidad.

## Verificación

`python -m pytest -q tests/integration/test_ieee39_import.py`

## Evidencia

Pendiente. Registrar comando, resultado y limitaciones.
