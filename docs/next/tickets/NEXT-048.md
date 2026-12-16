---
id: NEXT-048
status: done
priority: P1
agent: luna_science
depends_on: [NEXT-005]
---
# NEXT-048 RLS fuera de frecuencia nominal

## Objetivo

Validar el seguimiento estacionario de RLS cuando la frecuencia difiere de la nominal. Conservar las modificaciones locales y documentar los límites observados.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f3_recursive/rls.py` y sus pruebas existentes en `tests/unit/estimators/`. Escribir casos en `tests/regression/test_rls_off_nominal.py` y corregir únicamente RLS si la evidencia justifica el cambio. Excluir reajustes de otros estimadores.

## Trabajo

1. Registrar ecuaciones, unidades y configuración usada para la medición.
2. Generar señales a 59,4 y 60,6 Hz con fases cero y π/3.
3. Añadir escalones de ambos signos y medir error por ventana.
4. Revisar las diferencias antes de modificar código y preservar las ediciones locales.

## Aceptación

- [x] Informar RMSE y sesgo para cada frecuencia y fase.
- [x] Verificar seguimiento de ambos signos del escalón.
- [x] Rechazar mediante contraprueba la salida constante de 60 Hz.
- [x] Registrar cobertura y tolerancias antes de declarar el método apto.

## Verificación

Ejecutar `python -m pytest tests/regression/test_rls_off_nominal.py` tras crear los casos.

## Evidencia

Seis pruebas con 59,4 y 60,6 Hz y fases 0 y π/3. Cobertura de 10 000 muestras, RMSE de régimen entre 0,0004596 y 0,0036906 Hz. Se mantienen los errores inmediatos de escalón y el control constante falla como corresponde.
