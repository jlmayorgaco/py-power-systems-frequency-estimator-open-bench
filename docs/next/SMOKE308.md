# Canal de tensión en `ofb smoke` · #308

Los escenarios guardan la tensión como `(N, canales)`. El benchmark la pasaba sin cambios a estimadores monofásicos. Ahora reciben el primer canal (fase a) como registro 1-D, mediante `estimator_voltage()`. El contrato está en `BaseEstimator`. Un estimador con `SPEC.is_three_phase` recibe el registro completo. Ninguno de los 40 registrados lo declara, así que esa rama solo se prueba con un estimador de prueba.

La función se usa en la sintonía y en los ensayos de `ofb smoke`, en `TraceRunner` (también lo usan la suite, `ofb run` y Optuna) y en las figuras de `ofb smoke` y `ofb run`. El corredor pareado no cambia: entrega escalares desde `state.v[:, 0]` y exige `(N, 1)`. `TuningRunner` recibe el vector del llamador y tampoco cambia.

Base de la comparación: `origin/main` en `8e942bb`. Cada tabla usa una sola traza sintética determinista, salvo el 3x3, que usa 30 semillas.

## FFTPeak: de dónde salía el 0,0

`python scripts/smoke308.py fftpeak`, RMSE en Hz desde 0,1 s sobre los primeros 0,4 s de `G1_E1_1_Pure_60Hz`:

| Ventana | Bins en [40, 80) Hz | Registro `(N, 1)` | Registro `(N,)` |
| ---: | ---: | ---: | ---: |
| 64 | 0 | 0 (constante 60) | 0 (constante 60) |
| 128 | 1 | `TypeError` | 7,645093 |
| 256 | 1 | `TypeError` | 1,361210 |
| 512 | 2 | `TypeError` | 0,345058 |
| 1024 | 4 | `TypeError` | 0,327313 |
| 2048 | 8 | 0 (constante 60) | 0,206447 |

Se confirma la hipótesis del ticket para la ventana de 64. A 10 kHz sus bins distan 156,25 Hz, ninguno cae en la banda y `_fft_peak` devuelve la frecuencia nominal. **La corrección de forma no cambia esto:** en un tono nominal, la ventana de 64 sigue ganando la sintonía con 0,0. No es una medida. `run()` no expone la validez, así que `validity_policy="in-band-v1"` (#304) tampoco lo evita.

Con `(N, 1)`, el producto por la ventana de Hann daba una matriz `(ws, ws)`. En algunos casos, como la ventana de 2048 de esta tabla, el resultado era una constante sin excepción.

## Los seis métodos afectados

`python scripts/smoke308.py changed`: registro predeterminado del tono nominal, rejilla completa, una semilla de sintonía.

| Método | Antes | Después: parámetros ganadores | RMSE de sintonía, Hz | Constante 60 |
| --- | --- | --- | ---: | --- |
| DynamicPhasor | sin resultado, 16/16 fallos | `window_size=128, taylor_order=0` | 0 | **sí** |
| Goertzel | sin resultado, 4/4 | `window_size=2048` | 0,00156209 | no |
| IpDFT | sin resultado, 5/5 | `window_size=4096` | 0,119758 | no |
| TFT | sin resultado, 48/48 | `window_size=1024, taylor_order=1, n_harmonics=2` | 8,52e-15 | no |
| WLS | sin resultado, 16/16 | `window_size=1024, hop_size=64` | 0,101771 | no |
| FFTPeak | `window_size=64`, 5/6 fallos, 0,0 | `window_size=64`, sin fallos | 0 | **sí** |

- `DynamicPhasor` con `taylor_order=0` devuelve la nominal por construcción. Su victoria tampoco es una medida.
- TFT conserva 7 candidatos fallidos porque devuelven NaN.
- En un tono a la frecuencia nominal, devolver la constante nominal puntúa perfecto. Esta sintonía no separa medida de sustituto.

## Los otros 34

`python scripts/smoke308.py record` en cada revisión y `compare`: rejilla completa, 0,3 s del tono, una semilla de sintonía y dos ensayos. Parámetros, puntuación, fallos, huella de cada traza y métricas sin tiempos son **idénticos en 34 de 40 métodos**. Los seis distintos son los de la tabla anterior. En este registro corto FFTPeak pierde 4 de 6 candidatos en la base, en lugar de 5.

## Registro de tres canales

Solo `UnbalancedSag` tiene tres canales entre los 28 escenarios. `python scripts/smoke308.py three-phase`, configuración predeterminada:

| En la base | Métodos | Ahora |
| --- | --- | --- |
| NaN en todas las muestras | `EKF_Freq`, `Adaptive_EKF`, `RAEKF`, `LKF`, `CKF`, `UKF` | varía |
| Constante 60 | `Prony`, `ESPRIT`, `MUSIC`, `Hilbert_IF`, `EchoState_Reservoir`, `GRU_Regressor`, `LSTM_Regressor`, `BiLSTM_Regressor`, `TemporalCNN`, `TCN_Freq`, `Transformer_Freq`, `MLP_Window` | varía |
| Excepción | `DynamicPhasor`, `FFTPeak`, `Goertzel`, `IpDFT`, `TFT`, `WLS`, `RDFT`, `ZeroCrossing`, `Koopman_RKDPMU` | varía |

Los otros 13 dan trazas idénticas (`compare`). "Varía" indica que la salida ya no es constante, sin juzgar su exactitud. `PI_GRU` se ejecutó sin PyTorch, en modo sustituto.

**La fase a de `UnbalancedSag` no contiene ningún hueco.** En [`e20_unbalanced_sags.py`](../../src/openfreqbench/scenarios/g3/e20_unbalanced_sags.py) solo caen las fases B y C. La fase a es un tono de 60 Hz de amplitud constante con ruido de desviación 0,005. La [ficha de escenarios](validation/scenarios-040.md) ya advierte que esta proyección no permite probar la sensibilidad al hueco. Métodos que antes fallaban o daban NaN obtienen ahora puntuaciones plausibles bajo el nombre de un hueco. Por ejemplo, `python scripts/smoke308.py sag` da un `RMSE_HZ` de 0,0050 Hz para TFT, 0,0002 Hz para LKF y 0,0043 Hz para Prony. **No son evidencia de robustez ante huecos.**

Un estimador externo que lea varios canales debe declarar `SPEC.is_three_phase`. Sin esa marca recibe solo la fase a. Un registro que no sea un arreglo `(N,)` o `(N, canales)`, con no más canales que muestras, produce ahora un error.

## `quick_smoke_3x3`

```sh
python -m openfreqbench smoke examples/quick_smoke_3x3.yaml --output <dir>
```

Se conservan los resúmenes [anterior](evidencia/smoke308-3x3-antes.json) y [posterior](evidencia/smoke308-3x3-despues.json).

| Escenario · FFTPeak | Ventana | RMSE de sintonía, Hz | `RMSE_HZ` medio, Hz | Fallos |
| --- | ---: | ---: | ---: | ---: |
| Escalón, antes | 64 | 3,672226 | 0 | 5/6 |
| Escalón, después | 512 | 1,061241 | 0,344855 | 0/6 |
| Rampa, antes | 64 | 1,401413 | 0 | 5/6 |
| Rampa, después | 2048 | 0,315133 | 0,255880 | 0/6 |

`ZeroCrossing` y `Baseline_Passthrough` no cambian en parámetros, puntuación ni RMSE medio.

`RMSE_HZ` excluye la ventana del evento, desde 0,25 s antes hasta 2,5 s después. En estos registros de 2 s solo puntúa el tramo previo, a 60 Hz. Por eso `Baseline_Passthrough` marca 0, igual que la ventana de 64 anterior. El RMSE de sintonía sí cubre el evento. Los dos valores no son comparables.

El primer escenario de la receta, `G1_E1_Pure_60Hz`, no está registrado (el identificador es `G1_E1_1_Pure_60Hz`). `ofb smoke` omite sus tres pares y sale con código 0. Este cambio no lo corrige. Corregido después en #315: la receta usa el identificador registrado y un nombre desconocido detiene `ofb smoke` con código 1. Las cifras de esta sección corresponden a la receta anterior, con seis pares.

## Resultados guardados

No hemos encontrado en el repositorio ningún resultado de `ofb smoke` con FFTPeak. `results/` y `data/` solo lo nombran en la lista de métodos de un punto de control. `catalog238.csv`, `coverage.csv` y la evidencia de #304 salen de rutas que ya entregaban un vector 1-D. `results/q1_suite` tiene informes de `UnbalancedSag` para RLS, SOGI_FLL, SRF_PLL y TKEO_DESA2, cuyas trazas no cambian con esta corrección.

### Los cinco informes de TFT no son evidencia

`results/q1_suite` guarda informes de TFT para cinco escenarios, todos con `RMSE_HZ = 0.0`, `window_size=512` y `taylor_order=2`. Ninguna de las dos revisiones los reproduce. `python scripts/smoke308.py stored-tft`, una traza con la semilla 42:

| Escenario | Guardado | Base | Ahora, Hz |
| --- | ---: | --- | ---: |
| `G1_E1_Pure_60Hz` | 0 | `TypeError` | 2,4e-14 |
| `IBR_MultiEvent` | 0 | `TypeError` | 0,00323 |
| `IBR_Nightmare` | 0 | `TypeError` | 0,2867 |
| `OOBIInterference` | 0 | `TypeError` | 0,5071 |
| `UnbalancedSag` | 0 | `TypeError` | 0,00503 |

`G1_E1_Pure_60Hz` ya no está registrado y se usa `G1_E1_1_Pure_60Hz`. La causa de los ceros guardados no se ha rastreado. Esos informes no deben usarse como evidencia. Este cambio no modifica los archivos.

## Qué regenerar

Cualquier salida local de `ofb smoke`, `ofb run` o la suite obtenida con los métodos afectados o con `UnbalancedSag` debe regenerarse. La huella del punto de control de `ofb run` cubre la configuración, no la versión del código. Con `--resume`, una sesión anterior omite los pares ya completados y puede mezclar resultados de antes y después de la corrección. Use una carpeta de salida nueva o `--restart`.

## Huellas de `check212`

`scripts/check212.py` compara huellas de código con las registradas en el estudio de Kalman. En `origin/main` `ukf.py` ya difiere, así que esa identidad no coincide. Este cambio añade una segunda diferencia en `estimators/common/base.py`, por la función y el contrato nuevos.
