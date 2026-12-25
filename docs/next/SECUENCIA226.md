# Seguimiento de secuencia positiva con acceso declarado a los canales (#226)

El protocolo [sequence-226-v1](protocols/sequence226.json) se envió a GitHub antes de generar o puntuar ningún registro desequilibrado. Usa señales sintéticas. No es una validación con equipos ([#208](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/208)), no acredita conformidad y no ordena métodos. Las magnitudes son elecciones propias y provisionales, sin fuente citada.

**Falta la revisión independiente que exige #226.** Una persona especialista en sistemas de potencia debe revisar cada referencia y cada intervalo sin referencia. Aquí solo hay comprobaciones numéricas.

```sh
python -m scripts.sequence226_report run --split confirmation --workers 16 --output artifacts/seq-confirmation
python -m scripts.sequence226_report publish --run artifacts/seq-confirmation
python -m scripts.sequence226_tables > docs/next/evidencia/sequence226/tables.md
python -m scripts.sequence226_plot --output docs/next/evidencia/sequence226
python -m scripts.sequence226_report --check --workers 14
python -m scripts.sequence226_posthoc --check --workers 14
python examples/three_phase_sequence.py --plot sequence.svg
```

Conviene fijar `OPENBLAS_NUM_THREADS=1` al usar varios procesos. La confirmación procesó 2 880 registros en 895 s con 16 procesos. `--check` recalcula fixtures, formas cerradas, controles, admisión de métodos y los dos primeros bloques. Con `--run` recalcula además intervalos, colas, cuadrantes y tabla registrada desde los ensayos completos, que no se guardan en el repositorio (solo su huella), y repite los 60 bloques de `near_zero_v1` para rehacer `undefined.csv`. No se ejecuta en la CI de cada PR.

### Orden del prerregistro

- Protocolo: commit `146e009b3b936e0c2b45812f7e8c808704117354`, 2026-12-25 12:41:36 −05:00, enviado a las 12:41:41 en un envío propio.
- Código: commit `b0614fe`, 12:58:12, enviado antes de empezar la confirmación a las 12:58:18. La confirmación se ejecutó una vez.
- Antes del protocolo solo se habían visto tonos equilibrados y limpios, para aplicar la regla de admisión.
- La calibración se ejecutó dos veces (4 bloques y 1 bloque) para probar el código. Su salida no se publica. Entre ambas solo se repartieron los controles entre procesos. No cambió ningún parámetro.
- Después de la confirmación se añadieron los programas de tablas y figuras. También se amplió a 1e-5 Hz la tolerancia absoluta de `--check` para los intervalos reconstruidos, porque los ensayos se guardan con seis cifras y un extremo casi nulo de `TKEO_DESA2` difería en 2e-6 Hz. Ningún resultado cambió.
- Tras la revisión del PR se añadió un [suplemento](evidencia/sequence226-suplemento/) no registrado: el experimento de amplitud y las filas sin referencia de los dos primeros bloques. Las tablas de la confirmación no cambian.

## Qué se mide

La tensión se define por sus fasores de secuencia `V0`, `V1`, `V2` en pu de la **tensión de pico** fase-neutro. Las tensiones nominales (230 V eficaces a 50 Hz y 120 V a 60 Hz) son etiquetas: ningún estimador recibe voltios. En orden abc, b retrasa 120° respecto de a. En orden acb los canales b y c llegan intercambiados y así se declara.

**La referencia es la frecuencia de secuencia positiva**: la derivada de `θ + arg V1`, sin el impulso de un salto de `arg V1`. Coincide con la portadora inyectada porque `arg V1` es constante a trozos. No es la derivada del ángulo de una fase. En `decay_0.6`, `V2` decae tras el despeje y la fase a gira 1,136 Hz por debajo de la referencia justo después, con la portadora intacta.

**Si |V1| < 0,05 pu no hay referencia.** La ventana que contiene un solo instante sin referencia se retira para todos los métodos. El umbral es una elección propia. Afecta a `near_zero_v1` durante la falta y a los controles `negative_only` y `wrong_order`.

El hueco dura de 0 a 300 ms. Inicio y despeje caen a media muestra, por lo que ninguna muestra coincide con un evento. Los fasores saltan en un intervalo de muestreo y la portadora es continua. En la rampa la frecuencia baja 2 Hz/s desde el inicio.

| Caso | Durante la falta |
| --- | --- |
| `balanced` | Sin cambio |
| `sag_abc` | Las tres fases a 0,5 pu, con salto de −20° |
| `sag_a` | Fase a a 0,5 pu. `V1` = 0,833, `V0` = `V2` = −0,167 |
| `sag_bc` | Fases b y c a 0,5 pu y ±15°, como `UnbalancedSag`. \|V0\| = 0,247, `V1` = 0,655, \|V2\| = 0,098 |
| `ratio_u` | `V1` = 0,7 y `V2` = 0,7u a 90° |
| `decay_0.6` | Como `ratio_0.6`. Tras el despeje `V2` decae con τ = 50 ms |
| `zero_0.3` | `V1` = 0,7 y `V0` = 0,21 a 90° |
| `near_zero_v1` | `V1` = 0,02 y `V2` = 0,5 |

![Formas de onda, secuencias y frecuencia a 60 Hz](evidencia/sequence226/waveforms-60.png)

La figura equivalente a [50 Hz](evidencia/sequence226/waveforms-50.png) se genera con el mismo programa.

## Tres accesos, tres pistas

| Pista | Canales | Quién entra |
| --- | ---: | --- |
| `phase_a` | 1 | 16 métodos registrados y `hann3c` |
| `front_end` | 3 | Los mismos, tras la etapa común |
| `abc` | 3 | Solo `hann3c_sv`, el mismo demodulador sobre el vector espacial |

**Ningún método registrado admite tres canales.** `DDSRF_PLL`, `DSOGI_FLL` y `SRF_PLL` leen solo la fase a, pese a sus nombres. [access.csv](evidencia/sequence226/access.csv) declara el acceso de los 40 métodos y el motivo de cada exclusión. Su columna `channels_read` se deduce de la marca `is_three_phase` de cada método. No es una lectura observada. Entran los que miden un tono limpio a 50 y 60 Hz con error máximo de 0,5 Hz. `IpDFT` usa `hann-v1` y `DSOGI_FLL` usa `normalized-v1`. El resto usa sus valores predeterminados. `hann3c` y `hann3c_sv` no están en el registro.

La etapa común [`clarke-dsc4-v1`](../../src/openfreqbench/experimental/sequence_frontend.py) aplica Clarke (escala 2/3) y cancela la secuencia negativa con un retardo de un cuarto de ciclo.

| Propiedad | 50 Hz | 60 Hz |
| --- | ---: | ---: |
| Retardo de grupo, sin compensar en la puntuación | 2,5 ms | 2,083 ms |
| Memoria | 50 muestras | 43 muestras |
| Estado | 100 escalares | 86 escalares |
| Multiplicaciones / sumas por muestra | 5 / 5 | 13 / 11 |

La salida conserva la marca de tiempo de la muestra más reciente. La versión por muestras tardó de 1,2 a 1,9 µs por muestra en tres mediciones con `sequence226_report timing`, en el equipo de desarrollo. La nominal es fija: 1 Hz por debajo de ella deja pasar un 1,57 % de la secuencia negativa a 50 Hz y un 1,31 % a 60 Hz.

## Comprobaciones

- **Inversa independiente.** Ajusta un coseno y un seno por canal y obtiene las secuencias desplazando un tercio de ciclo en aritmética real. No comparte matriz ni código con la síntesis. Los [12 fixtures](evidencia/sequence226/fixtures.csv) (equilibrado, invertido, solo negativa, solo homopolar, mezcla y mezcla con canales cambiados, a 50 y 60 Hz) cumplen 1e-9 pu.
- **Formas cerradas.** Las [10 comprobaciones](evidencia/sequence226/analytic.csv) cumplen el 5 % registrado: sesgo por retardo (5,000 y 4,167 mHz en la rampa), varianza del ruido, fuga de secuencia negativa y derivada de la fase a.
- **Causalidad.** Prefijos y cambios futuros dejan intacta la salida anterior. La versión por muestras coincide con la de bloque. Un dato no finito invalida solo las muestras que lo usan.
- **Orden acb.** Declarado correctamente, da el mismo RMSE que abc en las 11 642 celdas puntuadas. Otras 454 no tienen puntuación en ninguno de los dos órdenes. La igualdad es casi segura por construcción, porque la etapa deshace el intercambio antes de calcular. Solo comprueba que la declaración llega a todas las pistas.

## Resultados

El protocolo no designa celda principal. Registra de antemano que esta nota muestra la rampa en `settled` (200 a 300 ms de falta) y `rec_early` (20 a 200 ms tras el despeje). Son 60 bloques pareados con ruido gaussiano de 40 dB, independiente por canal. Las [tablas](evidencia/sequence226/tables.md) añaden mediana, máximo, tono y efectos por razón de secuencias.

### El mismo método con y sin la etapa común

**Este contraste no compara entradas iguales.** Mide a la vez la etapa y los dos canales añadidos. Número de métodos, de 17, cuyo RMSE baja / sube / no se distingue de cero / se retira, según intervalos puntuales del 95 %. Rampa:

| case | settled 50 | settled 60 | rec_early 50 | rec_early 60 |
| --- | ---: | ---: | ---: | ---: |
| balanced | 5 / 12 / 0 / 0 | 5 / 10 / 2 / 0 | 5 / 11 / 1 / 0 | 5 / 11 / 1 / 0 |
| sag_abc | 6 / 10 / 1 / 0 | 6 / 9 / 2 / 0 | 4 / 12 / 1 / 0 | 6 / 10 / 1 / 0 |
| sag_a | 6 / 10 / 1 / 0 | 6 / 10 / 1 / 0 | 15 / 1 / 1 / 0 | 15 / 2 / 0 / 0 |
| sag_bc | 2 / 12 / 3 / 0 | 5 / 10 / 2 / 0 | 2 / 14 / 1 / 0 | 2 / 14 / 1 / 0 |
| ratio_0 | 5 / 11 / 1 / 0 | 5 / 9 / 3 / 0 | 6 / 3 / 8 / 0 | 7 / 3 / 7 / 0 |
| ratio_0.1 | 5 / 10 / 2 / 0 | 6 / 9 / 2 / 0 | 11 / 2 / 4 / 0 | 14 / 2 / 1 / 0 |
| ratio_0.3 | 6 / 10 / 1 / 0 | 6 / 10 / 1 / 0 | 14 / 2 / 1 / 0 | 14 / 2 / 1 / 0 |
| ratio_0.6 | 6 / 10 / 1 / 0 | 6 / 10 / 1 / 0 | 14 / 2 / 1 / 0 | 15 / 0 / 2 / 0 |
| ratio_0.9 | 4 / 10 / 3 / 0 | 4 / 10 / 3 / 0 | 14 / 2 / 1 / 0 | 14 / 1 / 2 / 0 |
| decay_0.6 | 6 / 10 / 1 / 0 | 6 / 10 / 1 / 0 | 15 / 1 / 1 / 0 | 16 / 0 / 1 / 0 |
| zero_0.3 | 6 / 10 / 1 / 0 | 6 / 10 / 1 / 0 | 15 / 1 / 1 / 0 | 14 / 2 / 1 / 0 |
| near_zero_v1 | 0 / 0 / 0 / 17 | 0 / 0 / 0 / 17 | 1 / 11 / 2 / 3 | 1 / 11 / 2 / 3 |

- Tras el despeje, la etapa reduce el error de la mayoría cuando la fase a llevaba secuencia negativa u homopolar.
- En `sag_bc` lo aumenta en 14 de 17 tras el despeje. **La fase a no contiene ese hueco**: su registro es idéntico al equilibrado, y sus columnas `sag_bc` y `balanced` coinciden. Un error menor ahí significa que el método no vio la falta.
- En `sag_abc` hay un salto de `V1`. La etapa no lo elimina y empeora a la mayoría en `rec_early`.
- En la falta sostenida, con rampa, la etapa empeora a la mayoría. Con portadora constante mejora a 14 o más de 17. La diferencia es compatible con el retardo añadido.

### Con los mismos tres canales

`hann3c_sv` es el único contraste con entradas iguales y el único que aísla la etapa.

En las dos ventanas registradas para esta nota:

- **`settled` (200 a 300 ms de falta).** Con tono, la mejora media no pasa de 0,26 mHz. Con rampa, el RMSE sube entre 3,4 y 5,0 mHz, próximo al sesgo teórico del retardo.
- **`rec_early` (20 a 200 ms tras el despeje).** En `sag_abc`, que incluye un salto de `V1`, **la etapa empeora el RMSE en 31,8 mHz a 50 Hz y 49,8 mHz a 60 Hz** con rampa (33,0 y 51,7 con tono). Es su mayor coste con entradas iguales en estas ventanas. En los demás casos con rampa sube entre 0,3 y 14,4 mHz.

Fuera de la presentación registrada, y elegido después de ver los datos:

- En `transition` (20 a 200 ms de falta), con tono, la mejora llega a 4,28 mHz (`ratio_0.9`, 60 Hz).
- En `rec_onset` (primeros 20 ms tras el despeje), con rampa, `ratio_0.9` baja 29,6 mHz a 50 Hz y 22,5 a 60 Hz.

Para este demodulador, que ya rechaza la secuencia negativa, la etapa solo ayuda en transitorios con desequilibrio y tiene un coste claro ante un salto de fase. Las mejoras frente a la fase a no deben atribuirse a la etapa sin este control. No hay contraste equivalente para los métodos registrados, porque ninguno acepta tres canales.

### RMSE medio, en mHz

Cada celda es `phase_a / front_end`, salvo `hann3c_sv`, que es `abc / front_end`. Las filas no son un orden de mérito. Un guion es una celda retirada.

**Falta sostenida, 50 Hz**

| method | balanced | sag_abc | sag_a | sag_bc | ratio_0 | ratio_0.1 | ratio_0.3 | ratio_0.6 | ratio_0.9 | decay_0.6 | zero_0.3 | near_zero_v1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ANF` | 37.5 / 41.9 | 90.8 / 95.5 | 129 / 57.9 | 37.5 / 86.4 | 72.6 / 77.5 | 72.2 / 77.4 | 67.3 / 77.3 | 54.4 / 77 | 41.8 / 76.8 | 54.4 / 77 | 67.3 / 77.5 | — / — |
| `DDSRF_PLL` | 23.6 / 17.1 | 23.2 / 16.9 | 23.2 / 17.6 | 23.6 / 16.4 | 23 / 16.9 | 23.1 / 16.9 | 23.3 / 16.9 | 23.6 / 16.9 | 24 / 16.9 | 23.6 / 16.9 | 23.3 / 16.9 | — / — |
| `DSOGI_FLL` | 40.8 / 45.3 | 43.4 / 46 | 43.3 / 46.4 | 40.8 / 44.9 | 41.7 / 45.5 | 41.7 / 45.5 | 41.5 / 45.5 | 41.2 / 45.5 | 40.9 / 45.5 | 41.2 / 45.5 | 41.5 / 45.5 | — / — |
| `DynamicPhasor` | 78.7 / 83.2 | 80 / 83.3 | 80 / 84.2 | 78.7 / 82.5 | 79.2 / 83.3 | 79.2 / 83.3 | 79.1 / 83.3 | 78.9 / 83.2 | 78.7 / 83.2 | 78.9 / 83.2 | 79.1 / 83.3 | — / — |
| `ESPRIT` | 54.5 / 59.4 | 55.4 / 59.6 | 55.3 / 60.4 | 54.5 / 58.8 | 54.8 / 59.5 | 54.8 / 59.5 | 54.7 / 59.5 | 54.6 / 59.5 | 54.4 / 59.5 | 54.6 / 59.5 | 54.7 / 59.5 | — / — |
| `Hilbert_IF` | 69 / 72.3 | 76.7 / 74.9 | 76.8 / 73.7 | 69 / 72.8 | 71.8 / 73.3 | 71.8 / 73.2 | 71.4 / 73.2 | 70.5 / 73.2 | 69.5 / 73.2 | 70.5 / 73.2 | 71.4 / 73.3 | — / — |
| `IZC` | 52.7 / 50.6 | 76.1 / 59 | 74.6 / 53 | 52.7 / 54.6 | 61.3 / 54.2 | 61.9 / 54.2 | 62.4 / 54.2 | 59.4 / 54.2 | 55.4 / 54.1 | 59.4 / 54.2 | 62.4 / 54.2 | — / — |
| `IpDFT` | 164 / 168 | 164 / 169 | 164 / 169 | 164 / 168 | 164 / 168 | 164 / 168 | 164 / 168 | 164 / 168 | 164 / 168 | 164 / 168 | 164 / 168 | — / — |
| `LKF` | 393 / 421 | 269 / 299 | 369 / 421 | 393 / 414 | 386 / 417 | 415 / 417 | 472 / 417 | 548 / 417 | 606 / 417 | 548 / 417 | 472 / 417 | — / — |
| `MUSIC` | 54.5 / 59.4 | 55.4 / 59.6 | 55.3 / 60.4 | 54.5 / 58.8 | 54.8 / 59.5 | 54.8 / 59.5 | 54.7 / 59.5 | 54.6 / 59.5 | 54.4 / 59.5 | 54.6 / 59.5 | 54.7 / 59.5 | — / — |
| `Prony` | 54.7 / 58.8 | 58.4 / 60 | 58.3 / 60 | 54.7 / 58.6 | 56 / 59.3 | 55.9 / 59.3 | 55.7 / 59.2 | 55.2 / 59.2 | 54.7 / 59.2 | 55.2 / 59.2 | 55.7 / 59.3 | — / — |
| `SOGI_PLL` | 36.9 / 36.1 | 47.9 / 40 | 48 / 37.2 | 36.9 / 37.6 | 41.1 / 37.6 | 41.1 / 37.6 | 40.6 / 37.5 | 39.2 / 37.5 | 37.8 / 37.4 | 39.2 / 37.5 | 40.6 / 37.6 | — / — |
| `SRF_PLL` | 119 / 117 | 62.1 / 58.9 | 62.1 / 97.1 | 119 / 76.4 | 84.1 / 81.6 | 84.5 / 81.6 | 87.5 / 81.6 | 97.1 / 81.6 | 112 / 81.7 | 97.1 / 81.6 | 87.5 / 81.6 | — / — |
| `TFT` | 78.3 / 83.3 | 79.4 / 83.6 | 79.2 / 84.3 | 78.3 / 82.7 | 78.6 / 83.4 | 78.6 / 83.4 | 78.5 / 83.4 | 78.3 / 83.4 | 78.2 / 83.4 | 78.3 / 83.4 | 78.5 / 83.4 | — / — |
| `TKEO_DESA2` | 12700 / 16097 | 14467 / 16068 | 15198 / 13618 | 12700 / 11531 | 14464 / 11925 | 12663 / 12448 | 14606 / 11837 | 13296 / 12761 | 14102 / 12156 | 13296 / 12761 | 14606 / 11925 | — / — |
| `ZeroCrossing` | 72.5 / 49.2 | 129 / 79.3 | 140 / 56.7 | 72.5 / 68.2 | 101 / 64.8 | 97.3 / 64.7 | 92.8 / 64.7 | 82.5 / 64.5 | 73 / 64.4 | 82.5 / 64.5 | 92.8 / 64.8 | — / — |
| `hann3c` | 60.9 / 65.8 | 61.5 / 66 | 61.4 / 66.8 | 60.9 / 65.2 | 61.1 / 65.9 | 61.1 / 65.9 | 61 / 65.9 | 60.9 / 65.9 | 60.9 / 65.9 | 60.9 / 65.9 | 61 / 65.9 | — / — |
| `hann3c_sv` | 60.2 / 65.2 | 60.4 / 65.4 | 60.3 / 65.2 | 60.3 / 65.3 | 60.3 / 65.3 | 60.3 / 65.3 | 60.4 / 65.3 | 60.5 / 65.3 | 60.8 / 65.3 | 60.5 / 65.3 | 60.3 / 65.3 | — / — |

**Falta sostenida, 60 Hz**

| method | balanced | sag_abc | sag_a | sag_bc | ratio_0 | ratio_0.1 | ratio_0.3 | ratio_0.6 | ratio_0.9 | decay_0.6 | zero_0.3 | near_zero_v1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ANF` | 36.3 / 39.4 | 91.2 / 95.1 | 126 / 54.8 | 36.3 / 82.8 | 70.2 / 73.9 | 69.7 / 73.9 | 64.9 / 73.7 | 52.3 / 73.5 | 40.1 / 73.3 | 52.3 / 73.5 | 64.9 / 73.9 | — / — |
| `DDSRF_PLL` | 26 / 16 | 25.4 / 15.7 | 25.6 / 16.1 | 26 / 15.7 | 25.7 / 15.9 | 25.8 / 15.9 | 26 / 15.9 | 26.4 / 15.9 | 26.7 / 15.9 | 26.4 / 15.9 | 26 / 15.9 | — / — |
| `DSOGI_FLL` | 41.1 / 44.4 | 44 / 45.2 | 44.1 / 45.3 | 41.1 / 44.1 | 42.1 / 44.7 | 42.1 / 44.7 | 42 / 44.7 | 41.6 / 44.7 | 41.2 / 44.7 | 41.6 / 44.7 | 42 / 44.7 | — / — |
| `DynamicPhasor` | 78.4 / 82.3 | 79.4 / 82.5 | 79.4 / 83.1 | 78.4 / 81.8 | 78.8 / 82.3 | 78.8 / 82.3 | 78.7 / 82.3 | 78.6 / 82.3 | 78.4 / 82.3 | 78.6 / 82.3 | 78.7 / 82.3 | — / — |
| `ESPRIT` | 54.6 / 58.4 | 55.4 / 58.6 | 55.4 / 59.3 | 54.6 / 57.9 | 54.9 / 58.5 | 54.9 / 58.5 | 54.8 / 58.5 | 54.7 / 58.5 | 54.6 / 58.4 | 54.7 / 58.5 | 54.8 / 58.5 | — / — |
| `Hilbert_IF` | 69 / 71.3 | 75.7 / 73.4 | 75.9 / 72.4 | 69 / 71.6 | 71.5 / 72 | 71.4 / 72 | 71 / 72 | 70 / 72 | 69.1 / 72 | 70 / 72 | 71 / 72 | — / — |
| `IZC` | 55.6 / 45.8 | 82.3 / 59.6 | 91.8 / 49 | 55.6 / 52.7 | 70.3 / 51.7 | 67.4 / 51.7 | 66.3 / 51.6 | 61.2 / 51.6 | 55.5 / 51.5 | 61.2 / 51.6 | 66.3 / 51.7 | — / — |
| `IpDFT` | 163 / 167 | 163 / 167 | 163 / 168 | 163 / 166 | 163 / 167 | 163 / 167 | 163 / 167 | 163 / 167 | 163 / 167 | 163 / 167 | 163 / 167 | — / — |
| `LKF` | 390 / 393 | 270 / 274 | 370 / 391 | 390 / 385 | 383 / 387 | 412 / 387 | 469 / 387 | 544 / 387 | 602 / 387 | 544 / 387 | 469 / 387 | — / — |
| `MUSIC` | 54.6 / 58.4 | 55.5 / 58.6 | 55.6 / 59.3 | 54.6 / 57.9 | 55 / 58.5 | 54.9 / 58.5 | 54.9 / 58.5 | 54.7 / 58.5 | 54.6 / 58.5 | 54.7 / 58.5 | 54.9 / 58.5 | — / — |
| `Prony` | 54.1 / 57.7 | 56.2 / 58.2 | 56.2 / 58.6 | 54.1 / 57.3 | 54.9 / 57.8 | 54.8 / 57.8 | 54.7 / 57.8 | 54.5 / 57.8 | 54.2 / 57.8 | 54.5 / 57.8 | 54.7 / 57.8 | — / — |
| `SOGI_PLL` | 36.8 / 35.5 | 47.8 / 39.7 | 47.8 / 36.6 | 36.8 / 37.3 | 41 / 37.1 | 40.9 / 37.1 | 40.3 / 37.1 | 38.9 / 37 | 37.3 / 37 | 38.9 / 37 | 40.3 / 37.1 | — / — |
| `SRF_PLL` | 141 / 140 | 73.2 / 70.3 | 73.1 / 116 | 141 / 91.4 | 99.8 / 97.6 | 100 / 97.7 | 104 / 97.7 | 116 / 97.8 | 134 / 97.9 | 116 / 97.8 | 104 / 97.6 | — / — |
| `TFT` | 78.5 / 82.3 | 79.5 / 82.5 | 79.5 / 83.2 | 78.5 / 81.8 | 78.9 / 82.4 | 78.9 / 82.4 | 78.8 / 82.4 | 78.7 / 82.4 | 78.6 / 82.4 | 78.7 / 82.4 | 78.8 / 82.4 | — / — |
| `TKEO_DESA2` | 10054 / 9318 | 9641 / 9725 | 9420 / 10798 | 10054 / 10456 | 10676 / 9952 | 10380 / 9903 | 10586 / 9911 | 10828 / 9599 | 10383 / 9671 | 10828 / 9599 | 10586 / 9952 | — / — |
| `ZeroCrossing` | 82.9 / 52.1 | 154 / 92.7 | 162 / 61.1 | 82.9 / 75.1 | 117 / 70.9 | 114 / 70.9 | 114 / 70.8 | 103 / 70.7 | 86.1 / 70.5 | 103 / 70.7 | 114 / 70.9 | — / — |
| `hann3c` | 51.4 / 55.1 | 52.7 / 55.3 | 52.7 / 55.9 | 51.4 / 54.6 | 51.9 / 55.2 | 51.9 / 55.2 | 51.8 / 55.2 | 51.6 / 55.2 | 51.4 / 55.2 | 51.6 / 55.2 | 51.8 / 55.2 | — / — |
| `hann3c_sv` | 50.2 / 54.3 | 50.5 / 54.5 | 50.2 / 54.3 | 50.3 / 54.4 | 50.3 / 54.4 | 50.3 / 54.4 | 50.3 / 54.4 | 50.6 / 54.4 | 50.9 / 54.4 | 50.6 / 54.4 | 50.3 / 54.4 | — / — |

**Tras el despeje, 50 Hz**

| method | balanced | sag_abc | sag_a | sag_bc | ratio_0 | ratio_0.1 | ratio_0.3 | ratio_0.6 | ratio_0.9 | decay_0.6 | zero_0.3 | near_zero_v1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ANF` | 37.6 / 41.8 | 181 / 230 | 70 / 46.4 | 37.6 / 52.5 | 49.7 / 49.1 | 62.1 / 60.5 | 182 / 89 | 382 / 135 | 586 / 183 | 440 / 58.8 | 182 / 49.1 | 67.3 / 197 |
| `DDSRF_PLL` | 24.5 / 17.2 | 168 / 201 | 99.1 / 37.2 | 24.5 / 111 | 64.1 / 81.4 | 83.8 / 66.5 | 167 / 76 | 331 / 143 | 438 / 227 | 379 / 85.9 | 167 / 81.4 | 95.6 / 331 |
| `DSOGI_FLL` | 40.8 / 45.1 | 234 / 283 | 65.9 / 42.6 | 40.8 / 45.6 | 46.3 / 43.2 | 107 / 40.6 | 261 / 49.8 | 469 / 79.4 | 637 / 114 | 475 / 55.8 | 261 / 43.2 | 63.6 / 66.4 |
| `DynamicPhasor` | 78.9 / 83.6 | 848 / 627 | 210 / 95.8 | 78.9 / 98.9 | 124 / 91 | 196 / 119 | 483 / 204 | 765 / 346 | 887 / 493 | 494 / 102 | 483 / 91 | — / — |
| `ESPRIT` | 54.5 / 59.3 | 414 / 483 | 120 / 61.2 | 54.5 / 64 | 68.8 / 60.8 | 143 / 71.7 | 410 / 104 | 787 / 159 | 1102 / 215 | 545 / 72.1 | 410 / 60.8 | 112 / 557 |
| `Hilbert_IF` | 69.4 / 72.3 | 1108 / 994 | 522 / 154 | 69.4 / 284 | 272 / 239 | 429 / 317 | 937 / 482 | 1670 / 734 | 1525 / 929 | 693 / 256 | 937 / 239 | — / — |
| `IZC` | 54.7 / 51.8 | 662 / 676 | 55.4 / 51 | 54.7 / 53.3 | 54.9 / 52.3 | 175 / 75.2 | 477 / 130 | 834 / 217 | 1017 / 306 | 546 / 67.3 | 477 / 52.3 | 55.3 / 511 |
| `IpDFT` | 163 / 168 | 787 / 839 | 502 / 235 | 163 / 357 | 322 / 321 | 223 / 335 | 516 / 363 | 777 / 406 | 1014 / 450 | 681 / 317 | 516 / 321 | 482 / 2044 |
| `LKF` | 590 / 613 | 590 / 615 | 590 / 616 | 590 / 616 | 592 / 617 | 592 / 617 | 592 / 617 | 592 / 617 | 592 / 617 | 610 / 616 | 592 / 617 | 590 / 7965 |
| `MUSIC` | 54.5 / 59.3 | 534 / 637 | 121 / 62.2 | 54.5 / 113 | 69.8 / 94.3 | 131 / 82.9 | 402 / 70.4 | 783 / 112 | 1110 / 163 | 495 / 112 | 402 / 94.3 | 105 / 2723 |
| `Prony` | 54.6 / 58.8 | 471 / 520 | 141 / 66.5 | 54.6 / 101 | 81.8 / 87.3 | 101 / 106 | 307 / 146 | 595 / 208 | 812 / 278 | 497 / 92.2 | 307 / 87.3 | 136 / 774 |
| `SOGI_PLL` | 37.1 / 36.2 | 645 / 698 | 271 / 86.5 | 37.1 / 109 | 154 / 96.8 | 237 / 66.1 | 599 / 148 | 1069 / 337 | 1158 / 532 | 595 / 97.5 | 599 / 96.8 | 258 / 399 |
| `SRF_PLL` | 118 / 116 | 345 / 331 | 204 / 130 | 118 / 182 | 158 / 163 | 166 / 143 | 266 / 137 | 485 / 204 | 777 / 308 | 401 / 159 | 266 / 163 | 199 / 391 |
| `TFT` | 79.4 / 84 | 941 / 869 | 301 / 96.9 | 79.4 / 189 | 144 / 148 | 283 / 161 | 636 / 208 | 967 / 300 | 1132 / 399 | 589 / 154 | 636 / 148 | — / — |
| `TKEO_DESA2` | 12331 / 14293 | 14581 / 16197 | 14819 / 14029 | 12331 / 13762 | 14562 / 13163 | 12068 / 12637 | 14684 / 12722 | 13320 / 13268 | 14195 / 12677 | 13950 / 13617 | 14684 / 13163 | 14522 / 15196 |
| `ZeroCrossing` | 69.9 / 47.2 | 70.9 / 145 | 69.9 / 47.2 | 69.9 / 47.8 | 69.9 / 47.5 | 71.7 / 74.9 | 79.1 / 150 | 88.7 / 268 | 95.4 / 376 | 384 / 58.9 | 79.1 / 47.5 | 69.9 / 63.4 |
| `hann3c` | 62.3 / 67 | 592 / 620 | 92.6 / 69.9 | 62.3 / 77.7 | 74.1 / 73.5 | 158 / 83.5 | 474 / 111 | 920 / 160 | 1294 / 211 | 527 / 83 | 474 / 73.5 | 90.3 / 251 |
| `hann3c_sv` | 60.1 / 65.1 | 589 / 621 | 64.5 / 69.3 | 68.5 / 73.1 | 66 / 70.6 | 66.6 / 71.2 | 70.2 / 74.7 | 80.3 / 84.6 | 94.9 / 98.8 | 66.5 / 70.5 | 66 / 70.6 | 194 / 200 |

**Tras el despeje, 60 Hz**

| method | balanced | sag_abc | sag_a | sag_bc | ratio_0 | ratio_0.1 | ratio_0.3 | ratio_0.6 | ratio_0.9 | decay_0.6 | zero_0.3 | near_zero_v1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ANF` | 36.1 / 39.4 | 175 / 216 | 61.9 / 43 | 36.1 / 47.2 | 45.4 / 44.6 | 61 / 54 | 180 / 77.7 | 375 / 117 | 575 / 156 | 439 / 53.3 | 180 / 44.6 | 59.7 / 166 |
| `DDSRF_PLL` | 26.6 / 16 | 423 / 392 | 274 / 93.7 | 26.6 / 187 | 168 / 162 | 161 / 143 | 206 / 109 | 308 / 105 | 398 / 156 | 453 / 150 | 206 / 162 | 264 / 628 |
| `DSOGI_FLL` | 41 / 44.4 | 233 / 270 | 55.1 / 41.3 | 41 / 42.6 | 42.1 / 41.1 | 96.4 / 40.1 | 241 / 46.5 | 436 / 67.2 | 591 / 92.3 | 462 / 51.2 | 241 / 41.1 | 53.5 / 53.4 |
| `DynamicPhasor` | 78.9 / 82.7 | 832 / 653 | 173 / 90.8 | 78.9 / 95.9 | 111 / 89.3 | 191 / 112 | 479 / 180 | 759 / 296 | 880 / 417 | 491 / 99.2 | 479 / 89.3 | — / — |
| `ESPRIT` | 54.4 / 58.5 | 411 / 467 | 108 / 60 | 54.4 / 65.3 | 66 / 62 | 142 / 69.7 | 408 / 94.1 | 783 / 138 | 1098 / 184 | 541 / 70.7 | 408 / 62 | 102 / 368 |
| `Hilbert_IF` | 68.5 / 71.3 | 1160 / 1055 | 312 / 106 | 68.5 / 118 | 169 / 102 | 328 / 124 | 877 / 240 | 1622 / 445 | 2210 / 655 | 682 / 113 | 877 / 102 | — / — |
| `IZC` | 54.3 / 45.9 | 527 / 593 | 54.8 / 45.5 | 54.3 / 47 | 54.5 / 46.3 | 154 / 69.7 | 395 / 127 | 700 / 213 | 861 / 301 | 516 / 59.7 | 395 / 46.3 | 54.8 / 280 |
| `IpDFT` | 162 / 166 | 767 / 811 | 479 / 229 | 162 / 345 | 310 / 311 | 211 / 322 | 125 / 345 | 785 / 380 | 1019 / 416 | 692 / 307 | 125 / 311 | 460 / 1971 |
| `LKF` | 587 / 591 | 586 / 590 | 586 / 592 | 587 / 591 | 588 / 592 | 588 / 592 | 588 / 592 | 588 / 592 | 588 / 592 | 606 / 591 | 588 / 592 | 586 / 3709 |
| `MUSIC` | 54.4 / 58.5 | 553 / 761 | 133 / 61.2 | 54.4 / 116 | 70.9 / 93.6 | 124 / 75.6 | 383 / 68.2 | 740 / 96.3 | 1032 / 141 | 494 / 92.8 | 383 / 93.6 | 118 / 2552 |
| `Prony` | 53.9 / 57.7 | 431 / 465 | 104 / 61.7 | 53.9 / 82.9 | 68.8 / 74.7 | 104 / 82.1 | 323 / 101 | 627 / 145 | 869 / 197 | 503 / 80.6 | 323 / 74.7 | 98.6 / 472 |
| `SOGI_PLL` | 36.8 / 35.5 | 483 / 540 | 197 / 69.2 | 36.8 / 91.1 | 116 / 81.5 | 196 / 53.1 | 476 / 102 | 802 / 237 | 958 / 380 | 541 / 84.4 | 476 / 81.5 | 189 / 265 |
| `SRF_PLL` | 141 / 139 | 264 / 255 | 189 / 147 | 141 / 169 | 162 / 160 | 168 / 151 | 223 / 143 | 347 / 165 | 471 / 215 | 394 / 158 | 223 / 160 | 186 / 312 |
| `TFT` | 78.8 / 82.7 | 797 / 651 | 169 / 88.8 | 78.8 / 99.2 | 107 / 90.7 | 188 / 110 | 467 / 172 | 742 / 280 | 865 / 392 | 492 / 99.5 | 467 / 90.7 | — / — |
| `TKEO_DESA2` | 10128 / 10308 | 9528 / 10017 | 9915 / 11523 | 10128 / 10879 | 9828 / 10714 | 10099 / 11010 | 10517 / 10794 | 11344 / 10854 | 10066 / 10689 | 10211 / 10503 | 10517 / 10714 | 9898 / 10427 |
| `ZeroCrossing` | 82.5 / 49.1 | 82.5 / 56.7 | 82.5 / 49.1 | 82.5 / 49.1 | 82.5 / 49.1 | 82.5 / 51.1 | 82.5 / 57.4 | 82.5 / 65.4 | 82.5 / 69.6 | 372 / 57.1 | 82.5 / 49.1 | 82.5 / 50.2 |
| `hann3c` | 52.8 / 56.6 | 550 / 598 | 88 / 60.4 | 52.8 / 66.9 | 66.4 / 63.2 | 154 / 74 | 468 / 103 | 919 / 153 | 1313 / 206 | 533 / 71.3 | 468 / 63.2 | 85.3 / 196 |
| `hann3c_sv` | 50.2 / 54.3 | 549 / 598 | 55.3 / 58.9 | 58.4 / 62.1 | 55.8 / 59.7 | 56.6 / 60.4 | 61 / 64.3 | 73.7 / 75.6 | 90.9 / 91.2 | 56.5 / 59.7 | 55.8 / 59.7 | 162 / 176 |

### Razón de secuencias, colas y ángulo de despeje

- **Razón.** Durante la falta sostenida, pasar de u = 0 a u = 0,9 cambia menos de 1 mHz el RMSE con la etapa, salvo en `TKEO_DESA2`. En la fase a añade 220 mHz a `LKF` a 50 Hz. Tras el despeje, `hann3c` a 60 Hz sube 1 247 mHz en la fase a y 143 mHz con la etapa.
- **La fase a no distingue secuencias.** `ratio_0.3` y `zero_0.3` le dan el mismo registro, y todas sus cifras coinciden.
- **Colas.** En 10 de las 1 728 celdas mostradas el máximo supera cuatro medianas. Todas son de detectores de cruces tras el despeje. `IZC` con la etapa en `ratio_0.9` a 60 Hz tiene media 301, mediana 48 y máximo 1 105 mHz.
- **Ángulo de despeje.** Explica esa cola: las medianas por cuadrante son 46, 45, 1 023 y 48 mHz. Son 15 bloques por cuadrante y no se dan intervalos.

## Casos de fallo

- **Referencia casi nula.** Durante `near_zero_v1` casi todos los métodos siguen informando valores válidos, entre el 91 y el 100 % de los instantes. La máscara de un método no avisa de que la referencia no existe.
- **Entrada casi nula, no un defecto de la etapa.** En `near_zero_v1` la fase a conserva 0,52 pu y la salida de la etapa es de 0,02 pu. Tras el despeje, con rampa, el RMSE medio de `LKF` pasa de 590 a 7 965 mHz a 50 Hz y de 586 a 3 709 a 60 Hz. **La misma pérdida aparece sin la etapa**, según el experimento posterior de la tabla siguiente. A 50 Hz la cifra está además limitada: `LKF` recorta su estado a [40, 80] Hz y toca 40 Hz durante la falta en los 60 bloques. A 60 Hz baja hasta 54,6 Hz sin llegar al límite.
- `DynamicPhasor`, `Hilbert_IF` y `TFT` se retiran en `near_zero_v1` tras el despeje, en la rampa, por falta de soporte común.
- **Secuencia invertida.** En `negative_only` la fase a sigue siendo un tono perfecto y sus métodos no detectan nada. Con el orden mal declarado, la etapa selecciona la secuencia equivocada y no hay referencia en todo el registro.
- **`TKEO_DESA2` no soporta 40 dB de ruido.** Supera la admisión con tono limpio y después tiene errores medios de 9,3 a 16,2 Hz en todas las celdas mostradas. La admisión no predice la tolerancia al ruido.
- **Desfase entre canales.** Una muestra de retraso en b crea 0,0105 pu de `V2` a 50 Hz y 0,0126 a 60 Hz. Cambia menos de 1 mHz el RMSE con la etapa, salvo en `TKEO_DESA2` a 50 Hz, que falla por 10 Hz.

### Experimento posterior: amplitud de la entrada

**No registrado.** Se añadió tras la revisión, con los 60 bloques de confirmación. La tercera entrada es la fase a sin etapa, reducida a 0,02 pu solo durante la falta y con el mismo ruido. RMSE medio en `rec_early`, rampa, en mHz ([resumen](evidencia/sequence226-suplemento/amplitude.csv), [bloques](evidencia/sequence226-suplemento/amplitude_blocks.csv)):

| Método | Nominal | Fase a | Etapa común | Fase a reducida |
| --- | ---: | ---: | ---: | ---: |
| `LKF` | 50 Hz | 590 | 7 965 | 8 006 |
| `LKF` | 60 Hz | 586 | 3 709 | 3 720 |
| `IpDFT` | 50 Hz | 482 | 2 044 | 1 720 |
| `IpDFT` | 60 Hz | 460 | 1 971 | 1 663 |

En `LKF` la amplitud reproduce toda la pérdida. En `IpDFT` reproduce la mayor parte. No se probó con otros métodos.

## Límites

- Un solo extractor, con nominal fija. No representa a los PLL trifásicos publicados.
- Tres canales con ruido independiente promedian ruido. En la salida escalar la varianza baja a 0,333 (50 Hz) y 0,282 (60 Hz) de la de un canal. Parte de la mejora es ese promedio.
- **50 y 60 Hz no son comparables entre sí para la mayoría de los métodos.** De los 16 registrados, 13 no tienen parámetro `nominal_hz` y conservan la nominal de clase de 60 Hz en los registros de 50 Hz. Por ejemplo, `DDSRF_PLL` promedia sobre `round(fs/60)` muestras. Solo `DynamicPhasor`, `SOGI_PLL` y `TFT` reciben la nominal real. La etapa y los demoduladores del estudio también.
- Sin armónicos, componente continua, ganancias desiguales, transformadores ni modelo de instrumento.
- Solo 40 dB, un ángulo de `V2` y eventos siempre a media muestra.
- Los casos, portadoras y nominales comparten fase y ruido. No son repeticiones independientes. Los intervalos son puntuales, sin corrección por multiplicidad.
- El tiempo de CPU de la etapa depende del equipo y queda fuera de `--check`.
- El experimento de #209 sigue siendo monofásico. No cambian el registro de escenarios ni el de estimadores.

## Decisiones pendientes

1. Quién hace la revisión independiente de cada referencia y de cada intervalo sin referencia.
2. Fuente o requisito para el umbral de 0,05 pu y para las magnitudes de los huecos.
3. Si un estudio a 50 Hz debe exigir métodos que acepten la frecuencia nominal.
4. Si conviene registrar un estimador trifásico, que permitiría contrastes con entradas iguales en la pista `abc`.
5. Si los escenarios deben tener identidad propia en el registro. Hacerlo altera la huella que exige la reproducción estricta de [#238](CATALOGO238.md).
6. Si la etapa debe seguir en `experimental` o adaptarse a la frecuencia.
