---
id: NEXT-007
status: done
priority: P0
agent: luna_science
depends_on: [NEXT-005]
---
# NEXT-007 Revisión del filtro lineal de Kalman

## Objetivo

Corregir la divergencia estacionaria del LKF conservando su modelo y los cambios locales. Determinar qué parte del error proviene de la linealización, la predicción y la actualización de covarianza.

## Alcance

Leer `src/openfreqbench/estimators/monophasic/f1_kalman/linear_kalman.py` y `tests/unit/estimators/test_linear_kalman.py`. Escribir únicamente en esas rutas. Preservar las modificaciones del usuario. Quedan fuera la sustitución por un EKF, los registros y el ajuste global de otros métodos.

## Trabajo

1. Documentar las ecuaciones y unidades del estado, junto con la sensibilidad temporal de la medida.
2. Revisar el uso de la covarianza predicha en la ganancia y la actualización de Joseph.
3. Aplicar una corrección compatible con el modelo si la derivación la justifica. Registrar límites de identificabilidad si persisten.
4. Medir error después del transitorio con dos fases iniciales y tres frecuencias.

## Aceptación

- [x] Informar RMSE para 59,4, 60 y 60,6 Hz con fases 0 y π/3.
- [x] Obtener RMSE inferior a 0,1 Hz en los seis casos sin ruido.
- [x] Rechazar mediante contraprueba un estimador que devuelva siempre 60 Hz.
- [x] Mantener las pruebas existentes y registrar cualquier límite del modelo.

## Verificación

Ejecutar `python -m pytest tests/unit/estimators/test_linear_kalman.py` tras añadir las pruebas de frecuencia y fase.

## Evidencia

27 pruebas del filtro correctas, incluidas las contrapruebas de 60 Hz constante. RMSE a 59,4, 60 y 60,6 Hz entre 100 y 500 ms con fases 0 y π/3 de 0,000678/0,000731, 1,21e-7/1,11e-7 y 0,000730/0,000758 Hz respectivamente. H usa el tiempo transcurrido desde el reinicio y la ganancia usa P predicha. El origen fijo asume frecuencia estacionaria. Un escalón de +0,6 Hz a 0,1, 0,5 y 2 s dejó RMSE después de 100 ms de 0,170, 0,388 y 0,524 Hz. No promover el filtro para comparación dinámica.
