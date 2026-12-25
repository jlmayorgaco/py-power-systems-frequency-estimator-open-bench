# Errores de adquisición sobre señales dinámicas (#282)

El protocolo [acquisition-282-v1](protocols/acquisition282.json) se fijó en `9085d9c`, antes de ejecutar la confirmación. Usa señales sintéticas y no acredita desempeño en campo, conformidad ni un orden entre métodos. Las magnitudes son provisionales hasta que se confirmen.

```sh
python -m scripts.acquisition282_report --split confirmation --workers 12 --output artifacts/acquisition282
python -m pytest tests/test_acquisition282.py
```

La confirmación completa procesa 28 800 registros (60 bloques, 2 nominales, 3 señales, 4 ruidos, 20 condiciones). Tardó 112 s con 12 procesos y 166 s con 6 en el equipo de desarrollo, con manifiestos idénticos. La calibración, también de 60 bloques, no ajustó parámetros. `--blocks` permite un ensayo reducido, que queda marcado como tal.

## Diseño

Se perturba solo la tensión. La cadena es deriva, fluctuación del instante de muestreo, forma de onda, ruido, recorte, cuantización, pérdida y reparación causal. La señal analítica se evalúa en el instante real, sin remuestreo. La muestra conserva su etiqueta `t_k = k/fs` y la referencia se calcula en `t_k`. El programa se detiene si una perturbación altera la referencia.

| Condición | Unidades y valores | Base |
| --- | --- | --- |
| Fluctuación gaussiana | 1 y 10 µs de desviación típica | Inferior a los ±26 µs (60 Hz) y ±31 µs (50 Hz) que producen un TVE del 1 % ([Meinberg](https://blog.meinbergglobal.com/2014/08/29/time-synchronization-requirement-synchrophasers/)) |
| Deriva constante | +10, +100 y −100 ppm desde la primera muestra | ±100 ppm en oscilación libre de relojes PTP ([IEEE 802.1, resumen de 1588v2](https://www.ieee802.org/1/files/public/docs2008/as-garner-1588v2-summary-0908.pdf)) |
| Recorte | 0,9 y 0,7 pu | Elección propia |
| Resolución | 12 y 8 bits en ±2 pu, con saturación | Elección propia |
| Pérdida independiente | 1 % de las muestras | Elección propia |
| Pérdida de canal | 20 ms centrados en el evento, 20 ms desde +100 ms y definitiva desde +100 ms | Elección propia |

Las dos fuentes citadas son secundarias. No se consultó el texto de las normas.

Las señales son un tono, la rampa de −2 Hz/s y el evento compuesto de [225-v1](RUIDO225.md), sin ruido y a 40 dB con ruido gaussiano, AR(1) o agrupado. A 60 Hz la entrada sin perturbar coincide bit a bit con la de 225-v1. Fluctuación y pérdidas usan secuencias aleatorias propias, por lo que no alteran la fase ni el ruido. El ruido acompaña al índice de muestra y no al instante real.

### Coste de la reparación

| Regla | Retardo | Memoria | Limitación |
| --- | ---: | ---: | --- |
| `none` | 0 | 0 | Se retira la estimación cuyo soporte contiene una pérdida. El detector de cruces rechaza el registro. |
| `hold` | 0 | 1 muestra | Un canal muerto parece disponible. |
| `linear` | 10 muestras (1 ms) | 11 muestras | Interpola pérdidas de hasta 10 muestras y mantiene el último valor en las mayores. |

El retardo no se compensa al puntuar. La condición `repair_linear_only` mide su coste sin pérdidas. El tiempo de CPU no se midió.

### Estimadores y puntuación

Se usan el detector de cruces de [tracking-271-v1](protocols/tracking271.json), una demodulación causal con ventana de Hann de tres ciclos e `IpDFT` con `hann-v1`. No se reutilizó `demod20` de 225-v1. En un tono limpio de 60 Hz tiene un RMSE de 10,8 Hz (`demod40`, 3,31 Hz, fase del primer bloque) por la componente de doble frecuencia. Ese rizado taparía los efectos medidos aquí.

Cada estimación se empareja con la del registro sin perturbar en los instantes comunes. Si faltan más del 5 % en un bloque, no hay resultado para la celda. Los intervalos son percentiles puntuales del 95 % por remuestreo de bloques. Nominales, señales y ruidos comparten sorteos y no son repeticiones independientes.

## Comprobaciones analíticas

Las 38 comprobaciones sin ruido cumplieron la tolerancia registrada del 5 % ([tabla](evidencia/acquisition282/analytic.csv)). Una deriva de 100 ppm desplaza 5 mHz a 50 Hz y 6 mHz a 60 Hz. La fluctuación añade un error de tensión de 2πfσ/√2. El retardo de 1 ms suma 2 mHz en la rampa de −2 Hz/s.

## Resultado confirmatorio

RMS del cambio de la estimación en (0, 500] ms, rampa con ruido gaussiano, en mHz. Mide sensibilidad y no exactitud.

| Condición | Cruces 50 | Cruces 60 | Hann 50 | Hann 60 | IpDFT 50 | IpDFT 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 3,13 | 4,13 | 0,18 | 0,29 | 0,13 | 0,14 |
| Fluctuación 10 µs | 29,8 | 41,3 | 1,78 | 2,86 | 1,25 | 1,43 |
| Deriva +10 ppm | 7,68 | 7,87 | 0,49 | 0,59 | 0,49 | 0,59 |
| Deriva +100 ppm | 54,3 | 60,3 | 4,88 | 5,88 | 4,87 | 5,87 |
| Recorte 0,9 pu | 0 | 0 | 1,45 | 1,63 | 1,33 | 1,21 |
| Recorte 0,7 pu | 0 | 0 | 5,01 | 5,38 | 2,13 | 1,91 |
| 12 bits | 2,93 | 3,41 | 0,19 | 0,23 | 0,14 | 0,12 |
| 8 bits | 50,6 | 52,6 | 3,10 | 3,99 | 2,18 | 2,03 |
| Pérdida 1 %, `hold` | 19,3 | 24,2 | 1,95 | 3,00 | 1,22 | 1,45 |
| Pérdida 1 %, `linear` | 26,7 | 33,3 | 6,83 | 8,19 | 1,95 | 1,91 |
| Solo retardo de `linear` | 26,0 | 32,1 | 6,80 | 8,16 | 1,89 | 1,89 |
| Canal perdido 20 ms, `hold` | 4 988 | 5 504 | 704 | 658 | 601 | 601 |
| Combinada, `hold` | 66,1 | 82,4 | 5,77 | 7,48 | 5,41 | 6,33 |

En los cruces, parte del cambio procede de que la salida retenida se actualiza una muestra antes o después. En `linear`, casi todo el cambio procede del retardo.

El RMSE frente a la referencia puede variar mucho menos. En `hann3c` a 60 Hz, 10 µs lo aumentan 0,064 mHz (de 0,032 a 0,097). Con −100 ppm **disminuye** 5,564 mHz (de −5,569 a −5,558), porque el sesgo del reloj compensa parte del retraso ante una rampa descendente. Un RMSE menor no demuestra que el reloj sea mejor. La [tabla completa](evidencia/acquisition282/primary.csv) incluye sesgos e intervalos de las 1 440 celdas.

### Recuperación tras 20 ms sin canal

Tiempo máximo hasta que el cambio queda por debajo de 10 mHz durante el resto del registro, sobre los 720 registros por celda ([tabla](evidencia/acquisition282/recovery.csv)).

| Condición | Cruces 50 / 60 | Hann 50 / 60 | IpDFT 50 / 60 |
| --- | ---: | ---: | ---: |
| En el evento, `hold` | 40,2 / 33,3 ms | 59,5 / 49,7 ms | 99,5 / 99,5 ms |
| Desde +100 ms, `hold` | 40,3 / 33,5 ms | 58,6 / 49,6 ms | 143,1 / 143,1 ms |
| Desde +100 ms, `none` | sin recuperación | 60 / 50 ms | 143,1 / 143,1 ms |

En la ventana de Hann, 60 y 50 ms son su memoria. En `IpDFT` el tiempo depende además de la posición de la pérdida respecto a sus tramas.

### Casos de fallo

- **Canal muerto con `hold`.** Los tres métodos informan disponibilidad del 100 % aunque solo llega el 20 % de las muestras de la ventana principal. En un tono limpio de 50 Hz los cruces conservan 50 Hz y su cambio es cero. La disponibilidad del estimador no sustituye a la máscara de observación. El error de `hann3c` (cientos de Hz) procede del redondeo de un fasor casi nulo. Su valor no es interpretable y puede variar entre plataformas.
- **Pérdida del 1 % sin reparar.** La disponibilidad no pasa del 0,3 % en la rampa con ruido gaussiano. Se retiran los 60 bloques en todas las celdas de `loss_1pct_none`, `gap_late_none` y `dead_none`.
- **NaN en `IpDFT`.** Ante una trama con NaN, la clase registrada devuelve 48,8 Hz como valor válido con 1 024 muestras a 10 kHz. El estudio aplica una máscara externa. El estimador no se modifica y la prueba describe ese comportamiento heredado.

## Límites

- Reloj con deriva constante y fluctuación blanca. No se estudian deriva térmica, saltos de sincronización, fluctuación correlacionada ni errores de etiqueta que el estimador pudiera leer.
- Ruido solo a 40 dB. Sin filtro antisolapamiento, por lo que recorte y pulsos se pliegan.
- La pérdida es independiente o de posición fija. No se modelan ráfagas aleatorias de paquetes.
- Señal monofásica a 10 kHz y tres estimadores con una configuración cada uno.
- Las semillas son públicas. La confirmación es repetible, pero no es una validación externa ciega.

El registro de escenarios no cambia. Añadir identidades alteraría la huella que exige la reproducción estricta de [#238](CATALOGO238.md).
