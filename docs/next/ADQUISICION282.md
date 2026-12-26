# Errores de adquisición sobre señales dinámicas (#282)

El protocolo [acquisition-282-v1](protocols/acquisition282.json) se registró en un commit anterior al de los resultados ([alcance del prerregistro](#alcance-del-prerregistro)). Usa señales sintéticas y no acredita desempeño en campo, conformidad ni un orden entre métodos. Las magnitudes son provisionales hasta que se confirmen.

```sh
python -m scripts.acquisition282_report --split confirmation --workers 12 --output artifacts/acquisition282
python -m scripts.acquisition282_supplement --run artifacts/acquisition282 --workers 8 --output artifacts/acquisition282-suplemento
python -m pytest tests/test_acquisition282.py
```

La confirmación completa procesa 28 800 registros (60 bloques, 2 nominales, 3 señales, 4 ruidos, 20 condiciones). Tardó 112 s con 12 procesos y 166 s con 6 en el equipo de desarrollo, con manifiestos idénticos. `--blocks` permite un ensayo reducido, que queda marcado como tal.

El segundo programa se añadió tras la revisión. Comprueba que la ejecución coincide con el [manifiesto](evidencia/acquisition282/manifest.json) y genera [tablas y análisis suplementarios](evidencia/acquisition282-suplemento/). Nada de ese suplemento estaba registrado, y la evidencia original no cambia.

### Alcance del prerregistro

- El commit del protocolo lleva la hora local 02:19:15 del 25 de diciembre de 2026 y el de los resultados, 02:29:34. Ambos llegaron a GitHub en un solo envío, a las 02:32:25. Solo las marcas de tiempo locales respaldan el orden.
- Los commits originales eran `9085d9c` y `8928102`. Al trasladar la rama a la nueva historia de `main` pasaron a ser `98aa111` y `ed2a883`, con el mismo contenido en los archivos del estudio.
- La calibración, también de 60 bloques, se ejecutó antes. No se guardó su salida ni su huella, de modo que no puede comprobarse que no ajustara parámetros.
- El protocolo no designó ninguna celda ni señal como resultado principal. La primera versión de esta nota solo mostraba la rampa con ruido gaussiano, sin explicar la elección. El evento compuesto es mucho más severo en varias condiciones y ahora figura al lado.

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
| `linear` | 10 muestras (1 ms) | 11 muestras | Interpola una pérdida si la siguiente muestra recibida llega dentro del retardo. En otro caso mantiene el último valor. |

El retardo no se compensa al puntuar. La condición `repair_linear_only` mide su coste sin pérdidas. El ensayo original no midió CPU. El suplemento siguiente aísla el coste de reparación.

### Estimadores y puntuación

Se usan el detector de cruces de [tracking-271-v1](protocols/tracking271.json), una demodulación causal con ventana de Hann de tres ciclos e `IpDFT` con `hann-v1`. No se reutilizó `demod20` de 225-v1. En un tono limpio de 60 Hz tiene un RMSE de 10,8 Hz (`demod40`, 3,31 Hz, fase del primer bloque) por la componente de doble frecuencia. Ese rizado taparía los efectos medidos aquí.

Cada estimación se empareja con la del registro sin perturbar en los instantes comunes. Si faltan más del 5 % en un bloque, no hay resultado para la celda. Los intervalos son percentiles puntuales del 95 % por remuestreo de bloques. Nominales, señales y ruidos comparten sorteos y no son repeticiones independientes.

## Comprobaciones analíticas

Las 38 comprobaciones sin ruido cumplieron la tolerancia registrada del 5 % ([tabla](evidencia/acquisition282/analytic.csv)). Una deriva de 100 ppm desplaza 5 mHz a 50 Hz y 6 mHz a 60 Hz. La fluctuación añade un error de tensión de 2πfσ/√2. El retardo de 1 ms suma 2 mHz en la rampa de −2 Hz/s.

No son 38 pruebas independientes. Las seis filas de pérdida repiten un único número (0,00991334), porque las máscaras se comparten entre nominales y reparaciones. Ninguna comprobación cubre la condición combinada, los canales perdidos ni el evento compuesto.

## Resultado confirmatorio

RMS del cambio de la estimación en (0, 500] ms, media de 60 bloques, en mHz. Mide sensibilidad y no exactitud.

Rampa con ruido gaussiano:

| Condición | Cruces 50 | Cruces 60 | Hann 50 | Hann 60 | IpDFT 50 | IpDFT 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 3,13 | 4,13 | 0,18 | 0,29 | 0,12 | 0,14 |
| Fluctuación 10 µs | 29,8 | 41,3 | 1,78 | 2,86 | 1,25 | 1,43 |
| Deriva +10 ppm | 7,68 | 7,87 | 0,49 | 0,59 | 0,49 | 0,59 |
| Deriva +100 ppm | 54,3 | 60,3 | 4,88 | 5,88 | 4,87 | 5,87 |
| Deriva −100 ppm | 54,8 | 61,9 | 4,88 | 5,88 | 4,87 | 5,87 |
| Recorte 0,9 pu | 0 | 0 | 1,45 | 1,63 | 1,33 | 1,21 |
| Recorte 0,7 pu | 0 | 0 | 5,01 | 5,38 | 2,13 | 1,91 |
| 12 bits | 2,93 | 3,41 | 0,19 | 0,23 | 0,14 | 0,12 |
| 8 bits | 50,6 | 52,6 | 3,10 | 3,98 | 2,18 | 2,02 |
| Pérdida 1 %, `hold` | 19,3 | 24,2 | 1,95 | 3,00 | 1,21 | 1,45 |
| Pérdida 1 %, `linear` | 26,7 | 33,3 | 6,83 | 8,19 | 1,94 | 1,91 |
| Solo retardo de `linear` | 26,0 | 32,1 | 6,80 | 8,16 | 1,89 | 1,89 |
| Canal perdido 20 ms en el evento, `hold` | 5 000 | 5 500 | 745 | 699 | 301 | 179 |
| Canal perdido 20 ms desde +100 ms, `hold` | 4 988 | 5 504 | 704 | 658 | 601 | 601 |
| Combinada, `hold` | 66,1 | 82,4 | 5,76 | 7,48 | 5,41 | 6,33 |

Evento compuesto con ruido gaussiano:

| Condición | Cruces 50 | Cruces 60 | Hann 50 | Hann 60 | IpDFT 50 | IpDFT 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 8,98 | 9,19 | 3,33 | 4,40 | 0,83 | 0,82 |
| Fluctuación 10 µs | 44,6 | 60,1 | 4,33 | 5,97 | 1,59 | 1,71 |
| Deriva +10 ppm | 14,4 | 25,0 | 0,51 | 0,63 | 0,49 | 0,59 |
| Deriva +100 ppm | 113 | 139 | 5,14 | 6,26 | 4,88 | 5,89 |
| Deriva −100 ppm | 119 | 141 | 7,93 | 10,1 | 4,81 | 5,76 |
| Recorte 0,9 pu | 0 | 0 | 17,4 | 19,1 | 3,28 | 3,36 |
| Recorte 0,7 pu | 0,01 | 0,02 | 68,0 | 73,2 | 19,8 | 19,7 |
| 12 bits | 5,78 | 11,4 | 0,25 | 0,33 | 0,17 | 0,16 |
| 8 bits | 118 | 129 | 4,04 | 5,30 | 2,65 | 2,82 |
| Pérdida 1 %, `hold` | 16,8 | 26,9 | 2,04 | 3,07 | 1,27 | 1,46 |
| Pérdida 1 %, `linear` | 545 | 659 | 59,7 | 78,4 | 13,1 | 12,8 |
| Solo retardo de `linear` | 545 | 659 | 59,8 | 78,5 | 13,1 | 12,8 |
| Canal perdido 20 ms en el evento, `hold` | 5 875 | 6 673 | 1 470 | 1 175 | 113 | 96,5 |
| Canal perdido 20 ms desde +100 ms, `hold` | 4 988 | 5 488 | 707 | 685 | 599 | 596 |
| Combinada, `hold` | 124 | 151 | 18,1 | 20,3 | 5,62 | 6,31 |

A 60 Hz con `hann3c`, el recorte a 0,7 pu pasa de 5,38 mHz en la rampa a 73,2 en el compuesto, y el retardo de `linear` de 8,16 a 78,5. En los cruces ese retardo pasa de 32,1 a 659 mHz. Las cifras de fluctuación y de −100 ppm del compuesto dependen de una sola muestra ([sensibilidad](#sensibilidad-a-la-muestra-del-evento)).

En los cruces, parte del cambio procede de que la salida retenida se actualiza una muestra antes o después. En `linear`, casi todo el cambio procede del retardo.

El RMSE frente a la referencia puede variar mucho menos. En `hann3c` a 60 Hz, 10 µs lo aumentan 0,064 mHz (de 0,032 a 0,097). Con −100 ppm **disminuye** 5,564 mHz (de −5,569 a −5,558), porque el sesgo del reloj compensa parte del retraso ante una rampa descendente. Un RMSE menor no demuestra que el reloj sea mejor. La [tabla completa](evidencia/acquisition282/primary.csv) incluye sesgos e intervalos de las 1 440 celdas.

### Ruido AR(1) y agrupado

Las [tablas a 60 Hz](evidencia/acquisition282-suplemento/tables.md) repiten las dos anteriores con los otros ruidos. Los datos de 50 Hz están en la tabla completa.

- En `hann3c` e `IpDFT`, los resultados de fluctuación y deriva a 60 Hz cambian menos de un 1 % respecto al ruido gaussiano, en las dos señales.
- El recorte sí depende del ruido en la rampa. A 0,9 pu, `IpDFT` pasa de 1,21 mHz con ruido gaussiano a 4,38 con AR(1) y 1,20 con agrupado. En `hann3c` son 1,63, 2,46 y 1,58. En el compuesto las diferencias son menores (3,36, 3,61 y 3,39 en `IpDFT`).
- En los cruces, la rampa con +100 ppm da 60,3 mHz con ruido gaussiano, 18,1 con AR(1) y 272 con agrupado. La última media procede casi toda de un bloque ([casos de fallo](#casos-de-fallo)).

### Sensibilidad a la muestra del evento

Análisis posterior a los resultados y no registrado. El evento coincide con la muestra 3000. Si el reloj adelanta el muestreo, esa muestra se toma antes del salto. Ocurre en 30 de los 60 bloques con fluctuación y en los 60 con −100 ppm. El modelo es físicamente válido, pero el resultado depende de haber situado el evento justo en la rejilla. El [análisis suplementario](evidencia/acquisition282-suplemento/event_sample.csv) conserva el error de instante y coloca solo esa muestra después del salto.

Evento compuesto sin ruido, `hann3c`, 60 Hz, en mHz:

| Condición | Registrado | Muestra 3000 tras el salto |
| --- | ---: | ---: |
| Fluctuación 1 µs | 4,40 | 0,28 |
| Fluctuación 10 µs | 5,97 | 2,82 |
| Deriva −100 ppm | 10,1 | 6,26 |
| Deriva +100 ppm | 6,26 | 6,26 |

Al recolocar esa muestra, la cifra de 1 µs baja un 94 % en `hann3c`, un 83 % en `IpDFT` y un 55 % en los cruces. Las cifras registradas de 1 µs en el compuesto no son, por tanto, sensibilidades a la fluctuación. La misma muestra explica la diferencia entre −100 y +100 ppm en `hann3c`. No interviene en la condición combinada, cuya deriva positiva retrasa el muestreo, ni en la rampa, que es continua en el evento.

### Recuperación tras 20 ms sin canal

Tiempo máximo hasta que el cambio queda por debajo de 10 mHz durante el resto del registro, sobre los 720 registros por celda ([tabla](evidencia/acquisition282/recovery.csv)).

| Condición | Cruces 50 / 60 | Hann 50 / 60 | IpDFT 50 / 60 |
| --- | ---: | ---: | ---: |
| En el evento, `hold` | 40,2 / 33,3 ms | 59,5 / 49,7 ms | 99,5 / 99,5 ms |
| Desde +100 ms, `hold` | 40,3 / 33,5 ms | 58,6 / 49,6 ms | 143,1 / 143,1 ms |
| Desde +100 ms, `none` | sin recuperación | 60 / 50 ms | 143,1 / 143,1 ms |

En la ventana de Hann, 60 y 50 ms son su memoria. En `IpDFT` el tiempo depende además de la posición de la pérdida respecto a sus tramas.

### Casos de fallo

- **Referencia fallida de los cruces.** En el bloque 6 de la rampa con ruido agrupado a 60 Hz, los cruces sin perturbar tienen un RMSE de 14,03 Hz, frente a una mediana de 0,051 Hz entre bloques. No se investigó la causa. El bloque se conserva y su efecto sobre la media registrada es grande:

  | Condición, cruces, mHz | Media registrada | Mediana | Máximo | Media sin el bloque 6 |
  | --- | ---: | ---: | ---: | ---: |
  | Deriva +100 ppm | 271,6 | 32,2 | 14 024 | 38,6 |
  | Deriva −100 ppm | 276,0 | 31,2 | 14 025 | 43,0 |
  | Combinada | 302,2 | 61,7 | 14 024 | 69,6 |
  | Solo retardo de `linear` | 90,0 | 17,8 | 3 884 | 25,7 |

  La [tabla de dispersión](evidencia/acquisition282-suplemento/spread.csv) da media, mediana y máximo de todas las celdas puntuadas. Es la única combinación en la que el RMSE máximo sin perturbar supera diez veces la mediana.
- **Canal muerto con `hold`.** Los tres métodos informan disponibilidad del 100 % aunque solo llega el 20 % de las muestras de la ventana principal. En un tono limpio de 50 Hz los cruces conservan 50 Hz y su cambio es cero. La disponibilidad del estimador no sustituye a la máscara de observación. El error de `hann3c` (cientos de Hz) procede del redondeo de un fasor casi nulo. Su valor no es interpretable y puede variar entre plataformas. `primary.csv` marca esas filas (`dead_hold`, `hann3c`, medias de 195 a 299 Hz) como elegibles y no advierte del problema. Quien use la tabla debe excluirlas.
- **Pérdida del 1 % sin reparar.** La disponibilidad máxima es del 0,317 %. Se retiran los 60 bloques en todas las celdas de `loss_1pct_none`, `gap_late_none` y `dead_none`.
- **NaN en `IpDFT`.** Ante una trama con NaN, la clase registrada devuelve 48,8 Hz como valor válido con 1 024 muestras a 10 kHz. Ese sigue siendo el comportamiento predeterminado (`legacy-v1`). La opción `validity_policy: in-band-v1` de [#304](VALIDEZ304.md) marca la trama como no válida y conserva el valor de 48,8 Hz. El estudio usa la política predeterminada y aplica una máscara externa. La prueba describe ambos casos.

## Suplemento de coste de reparación

La prueba posterior mide solo `acquisition282.repair`. Para cada tono de 50 y 60 Hz se aplicaron las mismas pérdidas periódicas y un hueco fijo de 20 ms a 8 001 muestras. Se hizo una llamada inicial y cinco de calentamiento por método y frecuencia. Cada uno de los 30 pares alternó el orden de ejecución. Cada lote cronometrado incluyó 2 048 llamadas. La tabla da la mediana de los 30 tiempos divididos por 2 048 × 8 001.

| Frecuencia | Reparación | Tiempo transcurrido (ns/muestra) | CPU (ns/muestra) |
| --- | --- | ---: | ---: |
| 50 Hz | Último valor | 9,62 | 9,54 |
| 50 Hz | Lineal | 25,56 | 24,79 |
| 60 Hz | Último valor | 9,70 | 9,54 |
| 60 Hz | Lineal | 25,30 | 25,27 |

Se ejecutó en Windows con un Intel Core Ultra 9 185H, Python 3.13.9 y NumPy 2.5.5, junto con otras pruebas. El contador de CPU avanzó en pasos de 15,625 ms por lote. Estos valores describen el rendimiento amortizado sobre vectores locales. NumPy materializa vectores de tamaño proporcional al registro. La memoria de estado descrita arriba solo cuenta el estado causal. El retardo de diez muestras de la interpolación sigue siendo 1 ms a 10 kHz, independientemente del tiempo de cálculo.

[Mediciones por lote y entorno](evidencia/acquisition282-suplemento/repair-cost.json). Para repetir en una ruta libre se usa

```sh
python -m scripts.acquisition282_cost --batch 2048 --repeats 30 --warmups 5 --output artifacts/repair-cost.json
```

## Límites

- El evento está siempre en la rejilla de muestreo. No se estudian posiciones intermedias.
- No se ha medido el tiempo total desde la adquisición hasta la salida de cada estimador.
- Reloj con deriva constante y fluctuación blanca. No se estudian deriva térmica, saltos de sincronización, fluctuación correlacionada ni errores de etiqueta que el estimador pudiera leer.
- Ruido solo a 40 dB. Sin filtro antisolapamiento, por lo que recorte y pulsos se pliegan.
- La pérdida es independiente o de posición fija. No se modelan ráfagas aleatorias de paquetes.
- Señal monofásica a 10 kHz y tres estimadores con una configuración cada uno.
- Las semillas son públicas. La confirmación es repetible, pero no es una validación externa ciega.

El registro de escenarios no cambia. Añadir identidades alteraría la huella que exige la reproducción estricta de [#238](CATALOGO238.md).
