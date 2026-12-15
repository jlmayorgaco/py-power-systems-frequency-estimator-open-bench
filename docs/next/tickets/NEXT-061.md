---
id: NEXT-061
status: done
priority: P0
agent: luna_evidence
depends_on: [NEXT-004, NEXT-060]
---

# NEXT-061 Diagnóstico local del cambio de orden por ventana

## Objetivo

Verificar con datos del piloto si al cambiar la ventana también cambia la comparación entre EKF_Freq y ZeroCrossing. Enseñar el paso de señales a tabla y figura.

## Alcance

Ejemplo en `examples/paired_ibr.py` y `examples/paired_ibr_report.py` y prueba en `tests/integration/test_ibr_report.py`. Alcance acotado a IBR_Fault_v1 y sus parámetros por defecto. Es un diagnóstico local, previo al almacén genérico de NEXT-015 y las vistas NEXT-031 a 036.

## Trabajo

1. Ejecutar una vez por semilla. Conservar la primera traza identificada, errores por ventana y máscaras. Calcular las diferencias antes de obtener percentiles.
2. Renderizar desde los archivos verificados. Mostrar evento, tensión, referencia, métodos y diferencias en Hz con cobertura.
3. Ejecutar mil realizaciones locales con el motor candidato. Registrar alcance y separar este ejemplo de la comprobación de paridad.

## Aceptación

- [x] Es posible volver a dibujar sin biblioteca nativa ni métodos en ejecución.
- [x] Las muestras inválidas interrumpen líneas y los pares faltantes reducen la cobertura sin producir ceros.
- [x] La prueba controla signo, recuento y alteración de un registro.

## Verificación

`python -m pytest -q tests/integration/test_ibr_report.py`

## Evidencia

`python -m pytest -q tests/integration/test_ibr_report.py` dio dos pruebas correctas. La ejecución de 1.000 semillas obtuvo 1.000 pares válidos en cada ventana. Medianas EKF menos ZeroCrossing de −0,589, −0,522 y +0,779 Hz. Ver `docs/next/MOTOR.md`. Solo se varió el ruido en la señal Q1. La comparación de motores se comprobó por separado con ocho semillas.
