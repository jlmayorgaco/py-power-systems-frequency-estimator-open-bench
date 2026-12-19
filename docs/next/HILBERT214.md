# Hilbert_IF ante impulsos · #214

El valor predeterminado `legacy` reproduce el estudio original. Para usar la variante causal con mediana de cinco muestras, elegir `robust_policy: median5` en [el ejemplo](../../examples/hilbert-impulses.yaml).

```sh
ofb run examples/hilbert-impulses.yaml --plots --output artifacts/hilbert-example
```

En Python se configura con `EstimatorRegistry.build("Hilbert_IF", {"fs": 10000, "robust_policy": "median5"})`. Declarar la política en cada comparación. El ejemplo ilustra el método en una realización de duración completa. La evaluación registrada se reproduce por separado.

## De dónde vienen los huecos

La ventana histórica se normaliza por el pico absoluto. Un impulso grande puede reducir la magnitud analítica normalizada por debajo del umbral de 0,1 durante muchas ventanas solapadas. Con impulsos frecuentes se puede perder el registro completo. La variante aplica la mediana antes del filtro y vuelve a calcular la escala. Se conservan las comprobaciones de amplitud, señal constante y banda admisible. Una salida inválida sigue siendo un hueco.

A 10 kHz, el primer índice posible pasa de 649 a 653 (0,4 ms adicionales de arranque). El retardo al centro aumenta dos muestras y se mantiene el salto de 16. La mediana es no lineal y puede alterar transitorios. No se desplazan las series para compensar retardos.

## Resultados

El [protocolo](protocols/hilbert214.json) se fijó en `e636e3b`. Los impulsos tienen probabilidad 0,05 por muestra y amplitud exponencial de signo aleatorio con escala de 5 pu. Cada fila usa 60 bloques. Las tres frecuencias nuevas comparten las semillas 614200 a 614259, por lo que constituyen tres ensayos correlacionados. La frecuencia primaria es 60 Hz.

| Serie | Bloques sin salida, legacy | Sin salida, median5 | Con cobertura ≥95 %, legacy / median5 | Media de RMSE observados, median5 (Hz) |
| --- | ---: | ---: | ---: | ---: |
| #214, 2 s, 60 Hz | 7 | 0 | 0 / 60 | 0,09383 |
| #238, 8001 muestras, 60 Hz | 27 | 0 | 0 / 60 | 0,08465 |
| Nueva, 60 Hz | 23 | 0 | 0 / 60 | 0,11119 |
| Nueva, 57,375 Hz | 18 | 0 | 0 / 60 | 0,10804 |
| Nueva, 50 Hz | 25 | 0 | 0 / 60 | 0,10528 |

El primer conteo considera el registro entero. La cobertura y el RMSE usan los índices 3001 a 8000 e incluyen las salidas retenidas. Se exigen al menos 4750 muestras válidas compartidas por bloque y 57 pares admisibles para comparar errores. Ningún bloque impulsivo alcanza el umbral compartido. **La evidencia respalda la recuperación de cobertura. La diferencia de precisión queda sin estimar.**

Entre los seis controles, ambas políticas rechazan el silencio y pierden cobertura en la ráfaga de 100 muestras. En el escalón de frecuencia de 60 a 63 Hz, el RMSE pasa de 0,7500 a 0,7524 Hz. Con un único impulso de ±20 pu, sube de aproximadamente 0,0006 a 0,0056 Hz. La opción queda limitada al perfil estudiado y no sustituye al control histórico.

## Reproducción

Desde un clon con las dependencias científicas, instalar el proyecto en modo editable. Para la comprobación completa se necesitan también las trazas de [#238](CATALOGO238.md). La primera orden exige una ruta de salida nueva.

```sh
python -m scripts.hilbert214 --output artifacts/stable/hilbert214
python -m scripts.check_hilbert214 --root artifacts/stable/hilbert214 --original artifacts/program/qualify238/traces --output artifacts/stable/audit214.json
```

El auditor emplea convolución FFT independiente para reconstruir las estimaciones y sus máscaras. Revisa los 306 registros, los 11 grupos, las 60 entradas históricas de E13 y sus salidas originales. La máxima discrepancia entre las dos implementaciones fue 4,13 × 10⁻¹³ Hz o menos. El auditor comprueba el cálculo sobre estas entradas sintéticas. No establece una referencia física independiente.

[Resumen](evidencia/programa/hilbert214.csv) · [Bloques y huellas](evidencia/programa/hilbert214-blocks.csv) · [Auditoría](evidencia/programa/hilbert214-audit.json)
