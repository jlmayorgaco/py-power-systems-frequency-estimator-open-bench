# Validación local del 16 de diciembre de 2026

[Repetir el experimento](USO.md) · [Arquitectura](PLAN.md) · [Tablero](README.md)

## Integración en `main`

El [piloto](pilot.md) distingue 13 celdas con evidencia de entrada y 35
exploratorias. Se obtuvieron 39 resultados elegibles y 144 en la matriz completa
de diagnóstico. Los 39 comunes coinciden en señal, cobertura y puntuación.
Solo la familia de ruido gaussiano produjo tres señales distintas. El
[experimento de ventanas](study/frequency-step.md) incluye ruido independiente
por semilla y muestra un cambio medio de +0.313502 Hz en el contraste de
RMSE al pasar de un ciclo a 100 ms. La inferencia es exploratoria.

La [evaluación de aceleración](acceleration_evaluation.md) acota la ganancia
observada a este equipo y estudio. Las simulaciones nuevas de P03 mantienen
su propia procedencia. Las trazas históricas ausentes siguen sin recuperarse.

En el [diagnóstico de ruido](../guide/dev/baseline-evidence.md) hubo 36
combinaciones de método y nivel, con siete lecturas finitas por combinación.
A 10 dB, las siete lecturas de RLS alcanzaron 80 Hz frente a los 60 Hz de
referencia. El [primer ensayo híbrido](validation/hybrid_experiment.md)
cumplió la mejora objetivo en uno de los tres niveles.

### Evaluación para 0.2.0

El híbrido sigue siendo experimental. El objetivo era reducir el error
absoluto medio de frecuencia al menos un 5 % frente al mejor método
individual en cada nivel de ruido. Un valor negativo indica mayor error.

| Ensayo sintético | Registros de evaluación | 10 dB | 20 dB | 30 dB |
| --- | ---: | ---: | ---: | ---: |
| [Estacionario](validation/hybrid_adaptive.md) | 96 | −2,07 % | −11,26 % | +0,64 % |
| [Con rampas y tramos estacionarios](validation/hybrid_ramp.md) | 144 | −12,80 % | −7,67 % | −6,78 % |
| [Fusión de fase con historial](validation/hybrid_phase.md) | 1.728 | +15,29 % | +18,66 % | +24,94 % |

En la fusión de fase, los 1.728 registros fueron válidos. Frente a los
controles individuales que también aprovechan el historial, la ganancia
fue del 7,81 %, 12,68 % y 11,71 %. Frente a la misma fusión con pesos
uniformes, fue del 1,20 %, 1,52 % y 1,67 %. La estimación representa
un instante 249,95 ms anterior a su disponibilidad. La evaluación cubre
tonos y rampas suaves en ruido blanco gaussiano.

Las 240 predicciones de los dos estudios anteriores fueron válidas. Los [archivos CSV](validation/records/README.md)
permiten recalcular los resultados sin repetir las simulaciones. El
[diagnóstico posterior](validation/hybrid_diagnostic.md) separa los errores
medidos de los límites calculados con acceso a las referencias.

La [prueba de recursos](validation/resources_v1.md) incluyó 12 métodos.
Con la adquisición del PLL dentro del presupuesto se obtuvieron 288 de
288 mediciones válidas en Windows y otras 288 en Linux. La prueba inicial
aún conserva los 24 fallos del PLL en frío. La calibración de tiempos
mantuvo las diferencias entre máquinas dentro del 10 % en las tres
comparaciones documentadas. Estas cifras describen una reproducción
por software con señales sintéticas. La conformidad de una PMU física
requiere pruebas adicionales.

La revisión integrada supera Ruff en `src` y `tests` y mypy en el paquete.
Los [flujos de GitHub](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions?query=branch%3Amain)
ejecutan pruebas de Docker, ruedas instaladas y el motor nativo. El paquete
declara Apache-2.0 conforme al archivo LICENSE. El [mapa de incidencias](GITHUB.md)
separa las comprobaciones de la rama y la validación externa pendiente.

## Registro anterior del estudio IBR

Este registro conserva el diagnóstico inicial. Los fallos de herramientas,
la licencia y las tareas pendientes de aquel corte se refieren a Q1.

OpenFreqBench `0.2.0.dev0`, rama de trabajo `q1-arch-final` con cambios locales. El alcance es un estudio IBR de 60 Hz, con dos estimadores Q1 y una demostración de entrada externa. Se mantuvo P03 como referencia de lectura.

## Resultado reproducible

Se ejecutó `examples/paired_ibr.yaml` con la configuración de la [guía](USO.md), 32 ensayos, semilla maestra 42 y cuatro trabajadores nativos en Docker. Los dos métodos compartieron exactamente la misma tensión en cada ensayo. Se volvieron a comparar las 32 trazas, sus máscaras y las 192 puntuaciones entre dos ejecuciones, con resultados idénticos. Al recalcular la ventana intermedia a partir de las trazas conservamos los 64 identificadores de predicción y cambiaron los de evaluación.

| Ventana después del evento | Media de RMSE EKF menos RMSE de cruce por cero, Hz | Intervalo bootstrap del 95 %, Hz | Pares válidos |
|---|---:|---:|---:|
| Primer ciclo | −0,594 | [−0,609, −0,580] | 32/32 |
| 0 a 50 ms, reevaluación | −0,758 | [−0,767, −0,749] | 32/32 |
| 0 a 100 ms | −0,518 | [−0,525, −0,512] | 32/32 |
| 150 a 500 ms | +0,781 | [+0,777, +0,785] | 32/32 |

La media se calcula sobre las diferencias de RMSE por semilla. El informe muestra también medianas, que pueden tener otros valores. El signo cambia durante la recuperación. Solo se modificó el ruido de medición. Las ventanas se solapan y las cifras describen esta falla y estas configuraciones. El EKF muestra oscilación prefalla que requiere [diagnóstico](tickets/NEXT-045.md) antes de generalizar.

## Controles de entrega

- `python -m pytest tests` con la biblioteca C++ habilitada en Windows y en Docker Linux pasó 1.365 pruebas en cada entorno. Dos advertencias de PI-GRU indican que se ejecutó un sustituto sin PyTorch. SciPy avisó de pérdida de precisión en una prueba previa con datos casi idénticos.
- Se construyó el wheel puro y se instaló fuera del repositorio. Se probaron la versión, la receta empaquetada, la ruta Python, el informe, su reevaluación, la exportación y la comparación de un método externo.
- La imagen de ejecución cargó el motor nativo y produjo un estudio sin red. Se verificaron sus archivos en Windows. Los CSV por ventana y estadísticas de la comparación externa coincidieron en Windows y Linux. El HTML externo difiere en los finales de línea y por ello también su hash. La función de Hilbert usa muestras futuras.
- El flujo local de Docker se incorporó a [CI](../../.github/workflows/ci.yml). Las comprobaciones se ejecutaron localmente. Falta la ejecución alojada y la [matriz de compiladores](tickets/NEXT-064.md).
- El filtro lineal corregido supera seis controles estacionarios. [NEXT-007](tickets/NEXT-007.md) registra los errores que persisten en escalones. Se excluyó de la comparación dinámica.
- Pasó Ruff en los módulos y pruebas del estudio. El análisis global de `src` y `tests` registró 520 hallazgos de Ruff, 316 asociados a caracteres Unicode en docstrings o comentarios. Mypy registró 93 errores en 53 archivos del paquete. [NEXT-077](tickets/NEXT-077.md) y [NEXT-078](tickets/NEXT-078.md) conservan los criterios de corrección.
- Falta reconciliar [los metadatos de licencia](tickets/NEXT-037.md) antes de publicar. La migración de los escenarios y algoritmos de P03 y la comprobación de perfiles normativos siguen abiertas.
