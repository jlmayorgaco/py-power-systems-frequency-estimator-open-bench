# Perfil del motor emparejado

El perfil usa señales sintéticas de #209. La carga corta utiliza F34, bloque 0, 8.001 muestras a 10 kHz, float64. La carga de ocho condiciones usa F01–F08, bloque 0, dos consumidores de las tensiones. La carga de 60 bloques usa F34, bloques 0–59. TKEO conserva Hz float64, validez bool y decisiones uint8. El método de descomposición Prony usa el prefijo causal del corredor original. La generación completa incluye 2.700 registros y 16 métodos, con cinco controles suplementarios.

## Reproducción

Desde la raíz, en PowerShell, con un entorno que incluya las dependencias de panel y el checkout P03 fijado por #209.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$py = '.\build\v224\Scripts\python.exe'
$paper = '../paper-P03-sgsma-frequency-estimators-benchmark'
& $py -B -m pytest tests/test_profile232.py -q
& $py -B scripts/profile232.py --output artifacts/profile232/new-micro --paper-repo $paper
& $py -B scripts/profile232.py --output artifacts/profile232/new-methods --paper-repo $paper --method-profile
& $py -B scripts/profile232.py --output artifacts/profile232/new-replay --replay artifacts/209/run --replay-only
```

Para generar una campaña completa desde cero, añadir `--full` a la ejecución con `--paper-repo`. Requiere espacio para las trazas y el informe. Cada salida debe ser nueva. El perfil de métodos mide una primera llamada por método, con JIT incluido. Las etapas del informe separan lectura y reconstrucción verificadas, puntuación, intervalos y efectos, persistencia y otros costes residuales, figuras y HTML. La generación completa se cronometra conjuntamente con su persistencia. La primera muestra corta incluye comprobación de paridad y no representa arranque del intérprete.

## Observaciones locales

Windows 11, Intel64 Family 6 Model 170, 22 CPU lógicas, Python 3.13.9, NumPy 2.5.5, OpenBLAS 0.3.34, un hilo BLAS. Se ejecutaron cinco repeticiones calientes con orden rotatorio. Había otros procesos activos. Las cifras son exploratorias.

| Carga | Mediana | Mínimo–máximo |
|---|---:|---:|
| TKEO escalar | 26,45 ms | 25,73–29,85 ms |
| TKEO por bloque | 21,40 ms | 17,67–24,74 ms |
| 60 bloques, 1 trabajador | 1,505 s | 1,382–1,832 s |
| 60 bloques, 2 trabajadores | 1,599 s | 1,512–1,662 s |
| 60 bloques, 4 trabajadores | 1,203 s | 1,170–1,501 s |
| Ocho entradas, dos adquisiciones | 14,82 ms | 11,81–23,94 ms |
| Ocho entradas, una adquisición | 7,00 ms | 5,82–9,13 ms |

Los resultados iniciales de trabajadores incluyen creación y cierre de procesos. Se verificaron valores, máscaras y estado antes de comparar. Dos trabajadores perdieron frente a uno en esta sesión. La primera medición de reutilización medía acceso a una lista ya preparada y se descartó. Los tiempos de preparación corregidos proceden de cinco pares nuevos. No se infiere rendimiento para otros métodos.

La campaña histórica registra progreso sin marcas de tiempo, por lo que no permite reconstruir su duración ni desglosar sus predicciones. El informe de reproducción verifica los archivos existentes y conserva los fallos históricos. La memoria registrada corresponde al proceso padre y excluye los trabajadores. Las tablas y resultados locales se guardan en `artifacts/profile232`.

## Informe completo observado

La reproducción de los 2.700 registros tardó aproximadamente 134,5 s en las etapas medidas. La lectura y reconstrucción verificadas ocupó 79,70 s, la puntuación 10,76 s, los intervalos y efectos 6,09 s, la persistencia y otros costes 6,10 s, las figuras 11,12 s y HTML 0,70 s. La campaña conservó dos fallos históricos. Se trata de una sola ejecución bajo carga. El detalle está en `artifacts/profile232/replay-stages.json`.

En una primera llamada a F34, bloque 0, ESPRIT ocupó 16,23 s, Prony 9,48 s, Koopman 7,24 s, RA-EKF 6,16 s, UKF 3,27 s y EKF 2,86 s. Incluyen compilación y efectos del orden de ejecución. La tabla completa está en `artifacts/profile232/first-methods.csv`. Los métodos con prefijo compartido se benefician de la caché del corredor cuando corresponde. Estas cifras orientan la investigación y requieren mediciones calientes por método antes de decidir una aceleración.
