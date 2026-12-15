---
id: NEXT-046
status: doing
priority: P1
agent: luna_science
depends_on: [NEXT-005, NEXT-022]
---
# NEXT-046 Contrato por bloques de IpDFT

## Objetivo

Validar la salida de IpDFT en bloques y declarar cuándo está disponible cada estimación. Evitar que la ruta escalar publique resultados sin soporte temporal suficiente.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f2_window/ipdft.py` y los contratos de causalidad en `src/openfreqbench/`. Escribir las pruebas en `tests/regression/test_ipdft_blocks.py` y documentar el contrato en `docs/next/validation/ipdft.md`. Limitar cualquier ajuste al adaptador local necesario.

## Trabajo

1. Identificar longitud de bloque, avance y muestras requeridas al inicio.
2. Registrar la marca temporal y la máscara de validez de cada salida.
3. Comparar particiones de una misma señal con fronteras distintas.
4. Rechazar explícitamente la ruta escalar cuando no pueda cumplir el contrato.

## Aceptación

- [ ] Verificar cadencia y máscara de arranque para dos particiones.
- [ ] Comprobar que ninguna salida utiliza muestras futuras fuera del presupuesto.
- [ ] Incluir una contraprueba que detecte una marca temporal adelantada.
- [ ] Documentar el rechazo escalar cuando corresponda.

## Verificación

Ejecutar `python -m pytest tests/regression/test_ipdft_blocks.py` después de incorporar las pruebas.

## Evidencia

Pendiente.
