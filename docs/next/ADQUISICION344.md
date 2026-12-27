# Evento fuera de la rejilla, ráfagas y segundo SNR (#344)

El protocolo [acquisition-282-v2](protocols/acquisition282-v2.json) repite el estudio de [#282](ADQUISICION282.md) con el evento entre dos muestras. Las señales son sintéticas. **Las magnitudes de fluctuación y deriva siguen siendo provisionales**, a falta de una fuente citada. El estudio no acredita desempeño en campo ni conformidad, y no ordena los métodos.

```sh
python -m scripts.acquisition282_v2 --split confirmation --workers 12 --output artifacts/acquisition282-v2
python -m scripts.acquisition282_v2 --check
python -m scripts.acquisition282_v2_posthoc --check
python -m pytest tests/test_acquisition282_v2.py
```

Los dos `--check` tardan entre uno y pocos minutos. El segundo repite los análisis posteriores. El primero exige la lista exacta de archivos y la huella fija del manifiesto. Además:

- **Recalcula desde las semillas** los 254 atípicos con sus intervenciones y, en `applied.csv`, los cambios de lado y las pérdidas de los 60 bloques. Repite un bloque completo (`--rerun` admite más) y lo compara con los valores por bloque, con la lista de atípicos y con los máximos de `primary.csv.gz`.
- **Reconstruye desde otras tablas** `headline.csv`, `grid_comparison.csv`, la media, la mediana y el máximo de las celdas con valores por bloque, y esas tres columnas de `outlier_effects.csv`.
- **Comprueba solo por su huella** el resto: las demás medias e intervalos de `primary.csv.gz`, el recorte y el cambio de entrada de `applied.csv`, `mean_without` en `outlier_effects.csv`, `analytic.csv` y `result.json`.

`summary.csv.gz` contiene todas las ventanas y no se publica. Su huella solo puede comprobarse repitiendo la confirmación completa, y cubre los bytes comprimidos, que pueden depender de la versión de zlib. La huella del CSV sin comprimir, calculada del archivo de esa misma ejecución, está en [summary_hash.json](evidencia/acquisition282-v2-posterior/summary_hash.json).

## Registro

- El protocolo llegó solo a GitHub a las 05:12:58 UTC del 27 de diciembre de 2026 (commit `296b51d`). El código llegó a las 05:17:25 (`fbff2d1`) y la confirmación se ejecutó a continuación, una sola vez.
- GitHub acredita el orden de los envíos, no el de redacción. El programa, de 635 líneas, llegó cuatro minutos y medio después del protocolo, y nada en el repositorio demuestra que no estuviera escrito antes.
- La confirmación usa la semilla nueva 344200 y procesa 111 720 registros en 60 bloques. Tardó 779 s con 12 procesos en un equipo compartido. Ninguna celda quedó retirada y se cumplieron las 36 comprobaciones analíticas heredadas de v1.
- Antes solo se probaron dos bloques de calibración y registros de v1. Nada se ajustó con ellos.
- Las pruebas automáticas se escribieron mientras corría la confirmación y se ejecutaron por primera vez después de ella. Su primera versión usaba 20 y 150 bloques de la semilla de calibración para comprobar los cambios de lado y las ráfagas, más de los dos que el protocolo permite antes de la confirmación. Ahora usan una semilla ajena al estudio.
- Los protocolos, programas y evidencia de v1 no cambian. En la rejilla, la cadena de v2 coincide bit a bit con la de v1.
- No hubo desviaciones del protocolo. Las funciones que imprimen las tablas de esta nota se añadieron después de la ejecución.

El evento se sitúa en la muestra 3000 (`grid`, como en v1), en 3000,5 (`mid`, posición principal) o en 3000 + u con u uniforme en cada bloque (`random`). Las tres posiciones comparten fase, ruido, fluctuación y pérdidas, por lo que se comparan por pares dentro de v2.

## Resultados registrados

Todas las celdas son del evento compuesto a 60 Hz con ruido gaussiano a 40 dB, salvo el numerador de H7, a 30 dB. La medida es el RMS del cambio de la estimación en (0, 500] ms. Mide sensibilidad y no exactitud. Las columnas en mHz dan media / mediana / máximo de 60 bloques. Los intervalos son percentiles de remuestreo de bloques, con corrección de Bonferroni para siete hipótesis.

| | Método | Cociente | Intervalo | Región registrada | Numerador, mHz | Denominador, mHz | Resultado |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| H1 | Hann | 0,081 | 0,052 a 0,150 | 0 a 0,25 | 0,29 / 0,28 / 0,39 | 3,57 / 0,35 / 17,0 | Se sostiene |
| H2 | IpDFT | 0,195 | 0,127 a 0,347 | 0 a 0,5 | 0,14 / 0,14 / 0,23 | 0,70 / 0,16 / 3,07 | Se sostiene |
| H3 | Cruces | 0,486 | 0,250 a 1,009 | 0 a 1 | 4,46 / 4,45 / 8,83 | 9,17 / 4,55 / 103 | No concluyente |
| H4 | Hann | 10,00 | 10,00 a 10,00 | 9 a 11 | 2,87 / 2,83 / 3,91 | 0,29 / 0,28 / 0,39 | Se sostiene |
| H5 | Hann | 1,000 | 1,000 a 1,000 | 0,95 a 1,05 | 6,35 / 6,35 / 6,81 | 6,35 / 6,35 / 6,80 | Se sostiene |
| H6 | Hann | 31,62 | 20,68 a 44,85 | más de 5 | 97,7 / 59,3 / 412 | 3,09 / 3,04 / 4,74 | Se sostiene |
| H7 | Hann | 1,000 | 1,000 a 1,000 | 0,9 a 1,1 | 2,87 / 2,83 / 3,90 | 2,87 / 2,83 / 3,91 | Se sostiene |

| | Comparación | Esperado | Encontrado |
| --- | --- | --- | --- |
| H1 | 1 µs, `mid` / `grid` | Cerca de 0,06 | 0,081 |
| H2 | 1 µs, `mid` / `grid` | Cerca de 0,17 | 0,195 |
| H3 | 1 µs, `mid` / `grid` | Menor que 1, con riesgo declarado | 0,486, pero el intervalo llega a 1,009 |
| H4 | 10 µs / 1 µs en `mid` | 10 | 10,00 |
| H5 | −100 / +100 ppm en `mid` | 1 | 1,000 |
| H6 | Ráfagas de 1 ms / pérdida independiente | Cerca de 16 | 31,6, el doble de lo previsto |
| H7 | 10 µs, 30 dB / 40 dB en `mid` | 1 | 1,000 |

**H4, H5 y H7 son casi identidades.** H4 multiplica por diez los mismos sorteos de fluctuación, H5 cambia el signo de la misma deriva y en H7 el mismo ruido se cancela al restar. Los cocientes de cada bloque van de 9,990 a 10,009, de 0,998 a 1,002 y de 0,998 a 1,002 ([tabla](evidencia/acquisition282-v2-posterior/block_ratios.csv)). Comprueban que la respuesta es lineal en primer orden y que ninguna muestra cambia de lado. Sus intervalos estrechos no indican precisión empírica. Solo H1, H2, H3 y H6 tienen incertidumbre de muestreo apreciable.

H1 y H2 son cocientes de medias. La mediana de los cocientes por bloque es 1,00 en ambas, porque en la mitad de los bloques la muestra del evento no cambia de lado.

H3 no queda demostrada. El [análisis posterior](evidencia/acquisition282-v2-posterior/h3.csv) muestra que la diferencia procede de tres bloques (0, 57 y 10), con cambios de 90 a 103 mHz en la rejilla. Sin ellos el cociente es 0,99. Solo 28 de los 60 bloques bajan fuera de la rejilla. Los tres son casos de la muestra del evento. Al colocarla después del salto, sus cambios bajan a entre 3 y 10 mHz.

H6 se sostiene, pero el argumento registrado (L^1,5/2, cerca de 16) se queda corto. Supone ráfagas de longitud fija. Una comprobación **posterior** con ráfagas de exactamente 10 muestras y la misma pérdida esperada da lo previsto ([tabla](evidencia/acquisition282-v2-posterior/burst_lengths.csv), intervalos puntuales del 95 %):

| Bloques | Longitud fija | Longitud geométrica |
| --- | ---: | ---: |
| Los 60 de la confirmación | 14,4 (12,9 a 15,9) | 31,6 (23,2 a 40,9) |
| 300 nuevos, semilla 344300 | 15,2 (14,2 a 16,1) | 43,4 (37,4 a 49,9) |

La diferencia procede, por tanto, de la variación de la longitud. La media con longitudes geométricas depende de pocas ráfagas largas y varía entre poblaciones.

## Sensibilidad en la rejilla y fuera de ella

Evento compuesto, ruido gaussiano a 40 dB, en mHz, media / mediana / máximo. El número junto al método es la frecuencia nominal.

- **v1 rejilla.** La media estaba registrada en v1. La mediana y el máximo son de su suplemento posterior.
- **v1 recolocada.** Análisis posterior de v1. Solo se publicó la media.
- **v2.** Las tres columnas estaban registradas en v2 como comparación secundaria, sin veredicto. Solo las celdas usadas por H1 a H5 tienen hipótesis.
- v1 y v2 usan semillas distintas y no se pueden emparejar.

| Condición | Método | v1 rejilla | v1 recolocada | v2 rejilla | v2 mitad | v2 aleatoria |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | Cruces 50 | 8,98 / 2,99 / 130 | 5,22 | 7,80 / 3,00 / 78,8 | 4,33 / 2,91 / 75,4 | 5,72 / 2,94 / 79,4 |
| Fluctuación 1 µs | Cruces 60 | 9,19 / 4,31 / 105 | 4,28 | 9,17 / 4,55 / 103 | 4,46 / 4,45 / 8,83 | 6,97 / 4,57 / 150 |
| Fluctuación 1 µs | Hann 50 | 3,33 / 0,21 / 12,6 | 0,18 | 2,69 / 0,24 / 12,8 | 0,18 / 0,18 / 0,26 | 0,18 / 0,18 / 0,26 |
| Fluctuación 1 µs | Hann 60 | 4,40 / 0,37 / 16,5 | 0,28 | 3,57 / 0,35 / 17,0 | 0,29 / 0,28 / 0,39 | 0,29 / 0,28 / 0,39 |
| Fluctuación 1 µs | IpDFT 50 | 0,83 / 0,16 / 3,11 | 0,12 | 0,72 / 0,14 / 3,24 | 0,12 / 0,11 / 0,19 | 0,12 / 0,11 / 0,19 |
| Fluctuación 1 µs | IpDFT 60 | 0,82 / 0,20 / 3,00 | 0,14 | 0,70 / 0,16 / 3,07 | 0,14 / 0,14 / 0,23 | 0,14 / 0,14 / 0,23 |
| Fluctuación 10 µs | Cruces 50 | 44,6 / 31,5 / 155 | 42,2 | 48,6 / 34,2 / 142 | 44,9 / 34,0 / 142 | 47,3 / 34,2 / 142 |
| Fluctuación 10 µs | Cruces 60 | 60,1 / 43,2 / 172 | 56,9 | 62,3 / 45,2 / 177 | 58,4 / 45,1 / 177 | 64,1 / 45,8 / 177 |
| Fluctuación 10 µs | Hann 50 | 4,33 / 2,12 / 12,4 | 1,82 | 3,83 / 2,06 / 12,6 | 1,80 / 1,78 / 2,60 | 2,63 / 1,79 / 12,9 |
| Fluctuación 10 µs | Hann 60 | 5,97 / 3,30 / 16,1 | 2,82 | 5,42 / 3,17 / 17,8 | 2,87 / 2,83 / 3,91 | 3,98 / 2,90 / 17,7 |
| Fluctuación 10 µs | IpDFT 50 | 1,59 / 1,36 / 3,44 | 1,21 | 1,56 / 1,33 / 3,60 | 1,17 / 1,14 / 1,88 | 1,33 / 1,16 / 3,60 |
| Fluctuación 10 µs | IpDFT 60 | 1,71 / 1,60 / 3,85 | 1,36 | 1,68 / 1,59 / 3,61 | 1,37 / 1,37 / 2,27 | 1,53 / 1,46 / 4,04 |
| Deriva +100 ppm | Cruces 50 | 113 / 128 / 196 | 113 | 110 / 87,7 / 231 | 114 / 93,8 / 231 | 114 / 94,1 / 231 |
| Deriva +100 ppm | Cruces 60 | 139 / 126 / 294 | 139 | 142 / 155 / 246 | 140 / 133 / 247 | 141 / 132 / 246 |
| Deriva +100 ppm | Hann 50 | 5,14 / 5,13 / 5,53 | 5,14 | 5,20 / 5,19 / 5,53 | 5,21 / 5,20 / 5,54 | 5,68 / 5,25 / 10,8 |
| Deriva +100 ppm | Hann 60 | 6,26 / 6,23 / 6,80 | 6,26 | 6,34 / 6,34 / 6,81 | 6,35 / 6,35 / 6,80 | 7,00 / 6,41 / 14,0 |
| Deriva +100 ppm | IpDFT 50 | 4,88 / 4,89 / 4,99 | 4,88 | 4,87 / 4,87 / 5,00 | 4,87 / 4,87 / 5,00 | 4,87 / 4,86 / 5,07 |
| Deriva +100 ppm | IpDFT 60 | 5,89 / 5,90 / 5,99 | 5,89 | 5,88 / 5,88 / 6,00 | 5,88 / 5,88 / 6,00 | 5,86 / 5,85 / 6,00 |
| Deriva −100 ppm | Cruces 50 | 119 / 123 / 203 | 117 | 94,4 / 80,2 / 202 | 91,1 / 75,6 / 202 | 95,7 / 79,6 / 203 |
| Deriva −100 ppm | Cruces 60 | 141 / 161 / 238 | 139 | 140 / 147 / 263 | 139 / 150 / 263 | 142 / 161 / 263 |
| Deriva −100 ppm | Hann 50 | 7,93 / 8,27 / 11,5 | 5,14 | 7,66 / 7,27 / 11,5 | 5,21 / 5,20 / 5,54 | 6,40 / 5,31 / 11,6 |
| Deriva −100 ppm | Hann 60 | 10,1 / 10,6 / 14,9 | 6,26 | 9,71 / 9,21 / 15,0 | 6,35 / 6,35 / 6,81 | 7,99 / 6,51 / 15,0 |
| Deriva −100 ppm | IpDFT 50 | 4,81 / 4,79 / 5,06 | 4,88 | 4,84 / 4,79 / 5,09 | 4,87 / 4,87 / 5,00 | 4,85 / 4,85 / 5,04 |
| Deriva −100 ppm | IpDFT 60 | 5,76 / 5,76 / 5,91 | 5,89 | 5,79 / 5,79 / 5,94 | 5,88 / 5,88 / 6,00 | 5,83 / 5,83 / 5,98 |

Las celdas limpias están en la [tabla completa](evidencia/acquisition282-v2/grid_comparison.csv).

- La rejilla de v2 repite el patrón de v1. En Hann a 60 Hz, 1 µs da 3,57 mHz de media y 0,35 de mediana (4,40 y 0,37 en v1). La media depende de los bloques en los que la muestra del evento cambia de lado, 29 de 60.
- En `mid` ninguna muestra cambia de lado con estas cuatro condiciones. En Hann e `IpDFT` la media coincide casi con la mediana. En los cruces no ocurre (4,33, 2,91 y 75,4 mHz de media, mediana y máximo a 50 Hz con 1 µs), por las causas del [apartado siguiente](#cambios-grandes-en-los-cruces). La recolocación posterior de v1 (0,28 mHz) y el evento fuera de la rejilla (0,29 mHz) dan la misma respuesta en Hann. Esa es la sensibilidad a 1 µs, y es proporcional a la fluctuación.
- `mid` elimina los cambios de lado por construcción y no representa un evento cualquiera. En `random` siguen apareciendo. Con 10 µs hubo 8 en 60 bloques (4,8 esperados), con +100 ppm 15 y con −100 ppm 24 (18 esperados en cada caso). Lo esperado con deriva depende de la duración del registro. El error del reloj en el evento es de 30 µs solo porque el registro empieza 0,3 s antes, y con un inicio más temprano habría más cambios. Por eso Hann a 60 Hz sube de 2,87 a 3,98 mHz con 10 µs, y de 6,35 a 7,99 con −100 ppm. El efecto de la muestra del evento es real. En v1 estaba sobrerrepresentado por la posición.
- Con 1 µs y posición aleatoria no hubo ningún cambio de lado (0,48 esperados). Esa columna no mide el caso raro.

### Cambios grandes en los cruces

Análisis **posterior** de la fluctuación de 1 µs con ruido gaussiano a 40 dB ([tabla](evidencia/acquisition282-v2-posterior/moved_detections.csv)). De los 360 registros, 11 superan 20 mHz. Cuatro de ellos no tienen ninguna muestra que cambie de lado. Hay tres mecanismos:

| Mecanismo | Registros | Cambio, mHz | Contraste |
| --- | --- | ---: | --- |
| Muestra del evento | Bloques 0, 10 y 57 en `grid`, a 50 y 60 Hz | 63 a 103 | Al recolocarla queda entre 2,6 y 9,7 |
| Entrega una muestra más tarde | Bloque 48 en `random`, 60 Hz | 150 | Sin esa muestra queda 4,3 |
| Otro cruce por cero | Bloque 36 en las tres posiciones y bloque 8 en `random`, 50 Hz | 75 a 79 | Sin las muestras desplazadas queda 75 a 79 |

- **Entrega.** En el bloque 48, una muestra a 10⁻⁵ pu de cero cambia de signo y la detección pasa de la muestra 3010 a la 3011. El cruce interpolado se mueve 2 µs. La lectura salta ahí de 60,1 a 70,7 Hz por el salto de fase, y una sola muestra con la lectura anterior basta para dar 150 mHz. Este bloque explica que la media de `random` a 60 Hz sea 6,97 mHz y no los 4,46 de `mid`.
- **Otro cruce.** En los bloques 36 y 8, el ruido hace que la tensión pase por cero más de una vez en pocas muestras. Con 1 µs cambia el signo de una muestra casi nula y el detector toma un cruce anterior. La detección se adelanta dos muestras y el cruce interpolado se mueve 109 a 115 µs, cien veces la fluctuación. El período medido cambia y la lectura errónea se retiene uno o dos ciclos. No depende del evento.

En los demás registros el cruce interpolado se mueve 18 µs como máximo.

## Ráfagas de pérdidas

Evento compuesto en `mid`, 60 Hz, ruido gaussiano a 40 dB. Exploratorio, salvo las dos celdas de H6. En mHz, media / mediana / máximo.

| Pérdida del 1 % | Cruces | Hann | IpDFT |
| --- | ---: | ---: | ---: |
| Independiente, `hold` | 31,0 / 7,78 / 208 | 3,09 / 3,04 / 4,74 | 1,66 / 1,62 / 2,55 |
| Independiente, `linear` | 657 / 698 / 761 | 79,0 / 81,8 / 88,0 | 14,1 / 13,7 / 19,3 |
| Ráfagas de 1 ms, `hold` | 226 / 0 / 2 220 | 97,7 / 59,3 / 412 | 48,2 / 29,7 / 246 |
| Ráfagas de 1 ms, `linear` | 695 / 702 / 1 475 | 98,7 / 84,2 / 312 | 26,4 / 16,9 / 155 |
| Ráfagas de 5 ms, `hold` | 1 056 / 0 / 10 309 | 222 / 4,01 / 1 336 | 90,6 / 4,34 / 652 |
| Ráfagas de 5 ms, `linear` | 1 423 / 712 / 8 280 | 254 / 86,2 / 1 412 | 82,9 / 16,6 / 487 |

- La pérdida esperada es del 1 % en todas las filas. La realizada fue 1,00 % (independiente), 0,97 % (1 ms) y 0,79 % (5 ms). En 15 de los 60 registros no hubo ninguna ráfaga de 5 ms, por lo que su media y su mediana difieren mucho.
- `linear` tiene 1 ms de retardo. Con pérdidas independientes ese retardo cuesta más que las pérdidas. Con ráfagas de 1 ms, en `IpDFT` la media baja de 48,2 mHz con `hold` a 26,4 con `linear`. En Hann no mejora (97,7 y 98,7), y en los cruces empeora.

## Segundo SNR

Evento compuesto en `mid`, 60 Hz, ruido gaussiano. Exploratorio, salvo las celdas de H7. En mHz, media / mediana / máximo.

| Condición | Cruces 40 dB | Cruces 30 dB | Hann 40 dB | Hann 30 dB | IpDFT 40 dB | IpDFT 30 dB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 4,46 / 4,45 / 8,83 | 11,7 / 3,20 / 164 | 0,29 / 0,28 / 0,39 | 0,29 / 0,28 / 0,39 | 0,14 / 0,14 / 0,23 | 0,14 / 0,14 / 0,23 |
| Fluctuación 10 µs | 58,4 / 45,1 / 177 | 92,8 / 57,0 / 300 | 2,87 / 2,83 / 3,91 | 2,87 / 2,83 / 3,90 | 1,37 / 1,37 / 2,27 | 1,37 / 1,37 / 2,28 |
| Deriva +100 ppm | 140 / 133 / 247 | 280 / 266 / 517 | 6,35 / 6,35 / 6,80 | 6,37 / 6,37 / 6,85 | 5,88 / 5,88 / 6,00 | 5,89 / 5,89 / 6,06 |
| 8 bits | 133 / 126 / 244 | 224 / 224 / 418 | 5,26 / 5,35 / 6,70 | 5,34 / 5,34 / 7,12 | 2,58 / 2,63 / 3,93 | 2,66 / 2,56 / 4,22 |
| Independiente, `hold` | 31,0 / 7,78 / 208 | 34,7 / 0 / 227 | 3,09 / 3,04 / 4,74 | 4,78 / 4,73 / 7,00 | 1,66 / 1,62 / 2,55 | 2,57 / 2,57 / 3,99 |
| Ráfagas de 1 ms, `hold` | 226 / 0 / 2 220 | 226 / 0 / 2 278 | 97,7 / 59,3 / 412 | 97,5 / 60,0 / 415 | 48,2 / 29,7 / 246 | 47,9 / 30,7 / 249 |
| Combinada, `hold` | 162 / 174 / 274 | 290 / 285 / 554 | 21,4 / 21,4 / 35,5 | 21,9 / 21,8 / 36,0 | 6,60 / 6,46 / 8,38 | 7,08 / 6,94 / 9,16 |

En Hann e `IpDFT`, la respuesta a fluctuación y deriva no cambia con el SNR. La pérdida independiente con `hold` sí cuesta más a 30 dB (de 3,09 a 4,78 mHz en Hann), porque también se retiene el ruido. En los cruces casi todas las medias suben a 30 dB. El nivel de 30 dB es una elección propia.

## Bloques atípicos

Todos se conservan en las medias. La definición registrada es un RMSE sin perturbar mayor que diez veces la mediana de su celda.

### Bloque 6 de v1

Análisis **posterior**. Los archivos de v1 no cambian ([datos](evidencia/acquisition282-v2-posterior/block6.json)). La causa es una detección falsa. A 251,7 ms del evento, una ráfaga de ruido coincide con el cruce descendente. La tensión sin ruido pasa de −0,161 a −0,198 pu. Con ruido pasa de −0,261, que arma el detector (umbral de −0,25), a +0,003, que lo dispara. El detector emite 111,9 Hz y, en el cruce correcto siguiente, 127,1 Hz, y retiene esos valores durante un ciclo.

| Intervención | RMSE, Hz |
| --- | ---: |
| Ninguna | 14,03 |
| Sin ruido a menos de 2 ms de la detección falsa | 0,16 |
| Sin ruido en un tramo igual, medio ciclo después | 14,03 |
| Sin el componente de ráfaga, con el fondo gaussiano | 0,048 |
| Señal sin ruido | 0,034 |
| Tono sin evento, misma fase inicial | 0,051 |
| Tono sin evento, con la fase que tiene la rampa al llegar la ráfaga | 14,08 |

Las dos últimas filas separan la causa alternativa. Quitar la rampa elimina el fallo, pero un tono con la misma fase en ese instante lo reproduce. La rampa solo aporta la alineación. De 360 fases iniciales del tono, 1 produce un valor atípico con ese ruido.

### Atípicos de v2

Hay 254 filas ([tabla registrada](evidencia/acquisition282-v2/outliers.csv)), todas del detector de cruces con ruido agrupado. 253 son a 30 dB y una a 40 dB. No son independientes. Proceden de solo 31 bloques distintos ([recuento](evidencia/acquisition282-v2-posterior/outlier_counts.json)), porque nominales, señales y posiciones comparten ruido. Hann e `IpDFT` no tienen ninguna. Las celdas principales, con ruido gaussiano, tampoco.

- **Causa registrada.** Atribuye 79 filas y deja 175 como desconocidas. La definición solo cuenta detecciones a más de 2 ms de un cruce verdadero.
- **Análisis posterior.** El detector también puede dispararse varias veces junto a un cruce correcto, con lecturas de miles de Hz. Se silenció el ruido a menos de 4 ms de toda detección falsa o repetida, y como control el mismo tramo medio ciclo después. Con esa regla el valor atípico desaparece, y no en el control, en las 79 filas anteriores y en 165 de las 175 ([tabla](evidencia/acquisition282-v2-posterior/outliers.csv)). La hipótesis se formuló después de ver los datos y la intervención es más amplia que la registrada.
- **Sin explicar.** Quedan 10 filas. Las 9 de 30 dB proceden de dos bloques, el 4 y el 17. En ellas el control también elimina el atípico, de modo que la prueba no distingue. En la de 40 dB (tono, 50 Hz, bloque 44) no hay detecciones falsas. Su RMSE es 0,301 Hz, apenas por encima del límite de 0,299, y su causa es desconocida.

La [tabla de efectos](evidencia/acquisition282-v2/outlier_effects.csv) da cada media con y sin esos bloques. A 30 dB con ruido agrupado, las medias de los cruces no describen un bloque típico.

## Límites

- Señales sintéticas, monofásicas, a 10 kHz. Tres estimadores con una configuración cada uno.
- Fluctuación blanca y deriva constante, de magnitud provisional. La fluctuación correlacionada queda fuera del alcance.
- Pérdida, longitud de ráfaga y nivel de 30 dB sin requisito citado. Las ráfagas siguen una cadena de Markov y no un registro de red.
- Las hipótesis se eligieron conociendo v1. H1, H2, H4 y H5 confirman con semillas nuevas un efecto ya visto. Las semillas son públicas.
- Un valor de la tabla solo vale para el evento compuesto con estas magnitudes. Los intervalos por remuestreo son aproximados cuando la media depende de pocos bloques, como en H3.
- `IpDFT` conserva su comportamiento predeterminado ante NaN. Aquí no recibe tramas con NaN, porque todas las pérdidas se reparan antes.
