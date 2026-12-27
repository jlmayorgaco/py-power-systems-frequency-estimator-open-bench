# Frecuencia nominal opcional en los métodos fijos a 60 Hz (#340)

Los métodos que fijaban 60 Hz aceptan ahora `nominal_hz` en su configuración. Sin esa clave, las salidas no cambian. La familia Kalman queda fuera y va en [#341](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/341).

```python
EstimatorRegistry.build("DSOGI_FLL", {"fs": 10_000.0, "nominal_hz": 50.0})
```

**Dar la nominal no siempre ayuda.** En `EPLL` mejora los primeros 200 ms y después empeora: sobre un tono cercano a 50 Hz, el RMSE medio entre 0,8 y 1 s pasa de 0,016 a 4,34 Hz. En 16 de los 32 métodos medidos, con su configuración predeterminada, no cambia ninguna salida válida.

Toda la evidencia es sintética, a 10 kHz y con parámetros predeterminados. No ordena métodos ni acredita conformidad.

```sh
python -m scripts.inventory340 --check      # inventario
python -m scripts.inventory340 --identity   # salidas sin la clave frente a main
python -m scripts.nominal340 check          # repite 2 de los 20 bloques
python -m scripts.nominal340_posthoc        # comprobaciones posteriores
```

## Inventario

[inventory.csv](evidencia/nominal340/inventory.csv) recoge los 40 métodos: si aceptaban la nominal en `0552b7b`, dónde aparece en el código y qué queda fijo. Las columnas de código y de efecto se miden. `role` y `stays_fixed` están escritas a mano tras leer el código.

| Antes de este cambio | Métodos |
| --- | --- |
| Aceptaban `nominal_hz` | `SOGI_PLL`, `TFT`, `DynamicPhasor`, `RDFT` |
| Aceptaba otro nombre, `f_nom` | `Baseline_Passthrough` |
| Rechazaban la clave con un error | Los 8 regresores de características aleatorias |
| La ignoraban sin avisar | Los otros 27, incluidos los 6 de Kalman |

El nombre es el que ya usaban cuatro métodos y el que propone la rama de #341. En `Baseline_Passthrough` tiene prioridad sobre `f_nom`, que se conserva.

### Qué cubre en cada método

| Efecto de `nominal_hz` | Métodos |
| --- | --- |
| Frecuencia inicial y máscara de arranque | `EPLL`, `ANF`, `DSOGI_FLL`, `SOGI_FLL`, `SRF_PLL`, `DDSRF_PLL`, `ZeroCrossing`, `IZC` |
| También el término de avance del lazo | `SRF_PLL`, `DDSRF_PLL` |
| También ventanas de un ciclo o constantes de tiempo | `DDSRF_PLL`, `SOGI_FLL`, `ANF` |
| Solo el punto de partida | `RLS`, `RLS_VFF`, `TKEO_DESA2` |
| Centro del filtro | `Hilbert_IF` |
| Bin central | `Goertzel` |
| Solo el valor que entregan cuando no tienen estimación, que `FFTPeak` e `IpDFT` pueden [marcar válido](#un-relleno-válido-puede-parecer-un-acierto) | `FFTPeak`, `IpDFT`, `WLS`, `Prony`, `MUSIC`, `ESPRIT`, `Koopman_RKDPMU`, `PI_GRU` y los 8 regresores |

### Qué no cubre

- **La banda de validez y los topes de 40 a 80 Hz.** Con 50 Hz quedan asimétricos: 10 Hz por debajo y 30 por encima. Una nominal fuera de esa banda da un error, **salvo en `SOGI_PLL` y `RDFT`**. Esos dos ya aceptaban la clave sin límite y se han dejado igual: con `nominal_hz=30` y un tono de 50,4 Hz responden una frecuencia equivocada con `valid=True`. La frase del protocolo «Other values raise ValueError» no es cierta para ellos.
- Las ventanas en muestras. `smooth_win` de `TKEO_DESA2` vale 167, un ciclo de 60 Hz, y es un parámetro aparte.
- Las ganancias y las rejillas de sintonía. La nominal no entra en ninguna rejilla.
- La semianchura de 40 Hz de `Hilbert_IF`. Su banda pasa de 20–100 a 10–90 Hz.
- El retardo `round(fs/240)` de `Koopman_RKDPMU`. Puede ser un cuarto de ciclo de 60 Hz, pero el código no explica su origen.
- La suma de 60 Hz en `PI_GRU`, que pertenece a los pesos entrenados. Su nominal no lo adapta a 50 Hz.
- `RDFT` conserva su comportamiento anterior: antes de la primera estimación entrega 60 Hz, marcado como no válido, aunque reciba 50.

`ofb matrix` pasa la nominal solo a los métodos que ya la aceptaban. No se ha cambiado para no alterar sus resultados a 50 Hz.

## Las salidas predeterminadas no cambian

`--identity` ejecuta el paquete de `0552b7b` y el actual en el mismo equipo. Compara bit a bit los cinco campos de `update()`, `run()`, la latencia, los valores predeterminados y las rejillas. Usa seis registros: rampa con ruido, tonos de 50, 47 y 95 Hz, ceros y un tramo con NaN. **Coinciden los 40 métodos y 16 configuraciones opcionales.** `PI_GRU` se ejecutó sin PyTorch, así que solo se comparó su modo sustituto. La misma comparación es una prueba de la suite, que se omite si falta el historial de Git.

## Comprobación a 50 Hz

El [protocolo](protocols/nominal340.json) se envió a GitHub solo, en el commit `6267e6c` (2026-12-27 05:50:04 UTC), antes de escribir código. Hay 8 condiciones, 20 bloques pareados y 32 métodos. Los tonos se desvían hasta 1 Hz de la nominal, porque un método que responde su nominal sin medir tendría error cero en un tono exacto.

La ejecución fue única. Antes, las pruebas del código mostraron en un tono de 50 Hz que `SRF_PLL` y `DDSRF_PLL` no mejoraban al arrancar. El protocolo no se tocó. Después se movió la lectura de la clave a la clase base y `check` reprodujo los dos primeros bloques.

Métodos por etiqueta. «Mejora» y «empeora» exigen 15 de 20 bloques en el mismo sentido, sin corrección por multiplicidad y sin decir nada del tamaño.

| Condición | Ventana | Mejora | Empeora | Sin decidir | Idéntico |
| --- | --- | ---: | ---: | ---: | ---: |
| Tono, 40 dB | 0–0,2 s | 11 | 0 | 5 | 16 |
| Tono, 40 dB | 0,8–1 s | 6 | 2 | 6 | 18 |
| Tono de 0,2 pu | 0,8–1 s | 9 | 0 | 5 | 18 |
| Tono con 0,05 pu de continua | 0,8–1 s | 6 | 2 | 6 | 18 |
| Rampa de −2 Hz/s | 0,8–1 s | 8 | 1 | 4 | 19 |
| Salto de fase de 30° | 0,5–0,7 s | 5 | 3 | 5 | 19 |
| Armónicos, 5 % | 0,8–1 s | 5 | 1 | 7 | 19 |
| Escalón de 50 a 60 Hz | 0,8–1 s | 0 | 5 | 8 | 19 |
| Registro de 60 Hz declarado como 50 | 0,8–1 s | 0 | 8 | 6 | 18 |

RMSE en mHz sobre el tono de 40 dB, sin la clave / con 50 Hz. [cells.csv](evidencia/nominal340/cells.csv) contiene todas las celdas y [tables.md](evidencia/nominal340/tables.md) las que no son idénticas.

| Método | Ventana | Media | Mediana | Máximo |
| --- | --- | ---: | ---: | ---: |
| `EPLL` | 0–0,2 s | 7604 / 1419 | 7791 / 1172 | 8969 / 3444 |
| `EPLL` | 0,8–1 s | 15,5 / 4344 | 11,6 / 1949 | 85,3 / 10639 |
| `ANF` | 0–0,2 s | 27,6 / 10,0 | 28,4 / 9,6 | 42,4 / 13,1 |
| `ANF` | 0,8–1 s | 9,2 / 9,2 | 9,3 / 9,3 | 11,1 / 11,1 |
| `SOGI_FLL` | 0–0,2 s | 9912 / 526 | 10007 / 594 | 10831 / 964 |
| `SOGI_FLL` | 0,8–1 s | 9085 / 477 | 9172 / 497 | 9925 / 931 |
| `DSOGI_FLL` | 0–0,2 s | 9940 / 537 | 10059 / 615 | 10871 / 964 |
| `DSOGI_FLL` | 0,8–1 s | 9226 / 491 | 9336 / 564 | 10090 / 883 |
| `SRF_PLL` | 0–0,2 s | 1412 / 1525 | 1291 / 1203 | 7928 / 5424 |
| `SRF_PLL` | 0,8–1 s | 120 / 120 | 119 / 119 | 124 / 124 |
| `DDSRF_PLL` | 0–0,2 s | 579 / 857 | 454 / 390 | 3032 / 3776 |
| `DDSRF_PLL` | 0,8–1 s | 24,3 / 26,5 | 23,9 / 27,3 | 31,6 / 35,3 |
| `ZeroCrossing` | 0–0,2 s | 2170 / 142 | 2209 / 154 | 2549 / 240 |
| `IZC` | 0–0,2 s | 2297 / 124 | 2220 / 132 | 3696 / 336 |
| `Hilbert_IF` | 0–0,2 s | 20,0 / 17,6 | 20,4 / 17,7 | 23,6 / 21,6 |
| `Hilbert_IF` | 0,8–1 s | 20,3 / 17,8 | 20,8 / 18,0 | 24,2 / 23,4 |
| `RLS` | 0–0,2 s | 15387 / 15360 | 10781 / 10804 | 30789 / 30765 |
| `RLS` | 0,8–1 s | 10960 / 10945 | 10104 / 10083 | 30838 / 30838 |
| `RLS_VFF` | 0–0,2 s | 14595 / 14577 | 10781 / 10804 | 30789 / 30765 |
| `RLS_VFF` | 0,8–1 s | 381 / 380 | 360 / 360 | 638 / 638 |
| `TKEO_DESA2` | 0–0,2 s | 12970 / 5005 | 13189 / 4514 | 21399 / 14789 |
| `TKEO_DESA2` | 0,8–1 s | 16036 / 14073 | 17688 / 13673 | 26083 / 24463 |
| `TFT` | 0–0,2 s | 1353 / 7,5 | 1383 / 7,1 | 1743 / 14,2 |
| `TFT` | 0,8–1 s | 1352 / 7,7 | 1385 / 7,5 | 1732 / 11,6 |
| `DynamicPhasor` | 0–0,2 s | 1240 / 6,7 | 1267 / 6,7 | 1591 / 10,0 |
| `DynamicPhasor` | 0,8–1 s | 1239 / 7,9 | 1269 / 6,9 | 1581 / 13,1 |
| `RDFT` | 0–0,2 s | 13728 / 8490 | 13745 / 8385 | 13857 / 9374 |
| `RDFT` | 0,8–1 s | 13734 / 8504 | 13750 / 8410 | 13835 / 9429 |
| `SOGI_PLL` | 0–0,2 s | 2037 / 2769 | 939 / 2963 | 6802 / 4999 |
| `SOGI_PLL` | 0,8–1 s | 1732 / 36,0 | 170 / 36,1 | 6705 / 40,3 |

`TFT`, `DynamicPhasor`, `RDFT` y `SOGI_PLL` ya aceptaban la clave.

### Dónde no ayuda o empeora

- **`EPLL`** empeora a partir de 0,5 s en tono, continua, armónicos y rampa. Ver [abajo](#epll-termina-en-el-tope-de-40-hz).
- **`SOGI_FLL` y `DSOGI_FLL` ganan sobre todo porque su respuesta parte más cerca.** Su adaptación predeterminada es lenta. Con la nominal, su RMSE medio al final (477 y 491 mHz) apenas baja del que tendría responder siempre 50 Hz (541 mHz). Tras el escalón a 60 Hz, su error medio pasa de 0,63 y 0,58 a 9,65 y 9,53 Hz.
- **`Hilbert_IF`** gana 2,5 mHz en el tono y pierde 573 mHz con una continua de 0,05 pu, porque el filtro se acerca a 0 Hz.
- **`DDSRF_PLL`** pierde 2,2 mHz de media al final del tono con ruido y gana 4,3 mHz en la rampa, que no lleva ruido. Tras el salto de fase pierde 414 mHz.
- **`SOGI_PLL`** pierde 853 mHz de media en los 200 ms tras el salto de fase.
- **`RLS`** sigue con más de 10 Hz de error medio con o sin la clave. Su [error de arranque](PUNTO342.md) apenas depende de la nominal.
- **`SRF_PLL` y `ANF`** no cambian al final del tono: ya habían convergido.
- **Declarar mal la nominal cuesta.** En un registro de 60 Hz declarado como 50, ningún método mejora en ninguna ventana.

### Predicciones registradas

| Predicción | Resultado |
| --- | --- |
| P1. Los seis lazos mejoran al arrancar | **No.** Mejoran cuatro. `SRF_PLL` y `DDSRF_PLL` quedan sin decidir |
| P2. Al final, `SRF_PLL`, `EPLL` y `ANF` no cambian más de 1 mHz en la mediana y los FLL sí | **No**, por `EPLL` (+1938 mHz). El resto se cumple |
| P3. 12 métodos son idénticos en todas las celdas | Sí. También `FFTPeak`, `IpDFT`, `WLS` y `Goertzel` |
| P4. `Goertzel` no cambia en el tono | Sí. 50 y 60 Hz caen en el mismo bin con la ventana predeterminada de 512 muestras |
| P5. `Hilbert_IF` empeora con continua y mejora con armónicos | **A medias.** Con armónicos queda sin decidir |
| P6. `TKEO_DESA2` no mide en el tono débil | **No.** Entrega valores distintos de la nominal, con 13 a 17 Hz de error medio al final en las dos ramas |
| P7. Los seis lazos empeoran al arrancar con la nominal equivocada | **No**, por `SRF_PLL`, sin decidir |

**Causa en `DDSRF_PLL`.** El protocolo atribuía su cambio final a la ventana de un ciclo, frente a la frecuencia inicial y el término de avance. Con la nominal de 50 y la ventana de 167 muestras, el RMSE final coincide con el de no dar la clave (mediana de 23,9 mHz en ambos, 27,3 con 200 muestras). Se sostiene la ventana.

## Comprobaciones posteriores

Elegidas después de ver los resultados, en [una carpeta aparte](evidencia/nominal340-posterior/).

### `EPLL` termina en el tope de 40 Hz

Tono limpio de 50,5 Hz, 12 fases iniciales y 3 s. Casos con más de 10 Hz de error entre 2,8 y 3 s:

| Frecuencia inicial | 45 | 50 | 55 | 60 | 65 | 70 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Atrapados, de 12 | 12 | 6 | 0 | 1 | 0 | 0 |

Los atrapados quedan cerca de 10,4 Hz de error, lo que corresponde al tope de 40 Hz, y no se recuperan en esos 3 s. La explicación alternativa, que sea malo empezar cerca del tono, no encaja: 45 y 55 Hz están a distancias parecidas y dan resultados opuestos. Empezar por debajo del tono es lo que falla. No es exclusivo de esta opción: con 60 Hz iniciales también se pierde una fase, y en el registro de 60 Hz sin la clave el RMSE medio final es de 3,56 Hz. No se ha corregido aquí.

### Respuesta constante de 50 Hz

[static.csv](evidencia/nominal340-posterior/static.csv) compara cada método con responder siempre 50 Hz en el tono. `ANF`, `TFT` y `DynamicPhasor` son mejores en los 20 bloques, `DSOGI_FLL` en 17, `SOGI_FLL` en 15 y `EPLL` en 7.

### Un relleno válido puede parecer un acierto

[filler.csv](evidencia/nominal340-posterior/filler.csv) usa registros de 0,3 s sin nada que medir en la banda: ruido, ceros y un tono de 200 Hz. Cuenta las muestras con `valid=True` iguales bit a bit a 50 Hz al dar `nominal_hz=50`, con las políticas predeterminadas.

| Método | Registro | Válidas iguales a 50 Hz |
| --- | --- | ---: |
| `FFTPeak` | Ruido | 768 de 2489 |
| `IpDFT` | Tono de 200 Hz | 1977 de 1977 |
| `Goertzel` | Ceros / ruido | 5 de 5 / 1 de 5 |
| `TKEO_DESA2` | Los tres | 2830 de 2830 |
| `ZeroCrossing` | Ruido y 200 Hz | 2944 de 2944 |
| `IZC` | Ruido y 200 Hz | 2798 de 2798 |
| `ANF`, `SOGI_FLL`, `DSOGI_FLL`, `SRF_PLL`, `DDSRF_PLL`, `RLS`, `RLS_VFF` | Ceros | Todas |

Sin la clave, los métodos de las seis primeras filas entregan 60 Hz, también con `valid=True`. En un registro de 50 Hz eso es un error visible de 10 Hz. **La clave lo convierte en un acierto aparente.** Los recuentos con ruido dependen de la semilla.

### El bin de `Goertzel` depende de la ventana

Última salida válida sobre un tono limpio de 50,4 Hz, en [goertzel.csv](evidencia/nominal340-posterior/goertzel.csv). Solo con 512 muestras da igual declarar 50 o 60 Hz.

| `window_size` | Sin la clave | Con 50 Hz |
| ---: | ---: | ---: |
| 512 | 50,3364 | 50,3364 |
| 1024 | 50,4176 | 50,3853 |
| 2048 | 53,7109 | 50,4034 |

## Límites

- Con una nominal igual a la del registro, **un valor de relleno puede parecer un acierto, incluso con `valid=True`**. Les ocurre a los 13 métodos de [esa tabla](#un-relleno-válido-puede-parecer-un-acierto). Hay que mirar la cobertura y usar frecuencias desviadas. La columna `echo` cuenta las respuestas iguales bit a bit a la nominal, pero no detecta un lazo lento que casi no se mueve.
- No se ha probado con registros reales, otras frecuencias de muestreo, otras nominales, parámetros sintonizados ni las políticas opcionales combinadas con `nominal_hz`.
- **Una configuración que ya llevara la clave cambia de resultado.** 22 métodos la ignoraban, contando `Baseline_Passthrough`, y ahora la usan o dan un error fuera de 40 a 80 Hz. Los 8 regresores la rechazaban y ahora la aceptan.
- Un `reconfigure()` rechazado deja la instancia inservible: guarda el valor inválido y el siguiente `reset()` falla. `SOGI_FLL`, `DSOGI_FLL` y `ZeroCrossing` conservan la configuración anterior. La clase base ya se comportaba así con otras opciones y no se ha cambiado.
- El inventario incluye los cinco filtros Kalman a los que [#356](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/356) añadió la clave después de este estudio. Sus resultados están en [KALMAN341.md](KALMAN341.md). Si un método empieza o deja de leer la clave, hay que describirlo en `NOTES` y ejecutar `python -m scripts.inventory340 --build`. Una prueba falla si no se hace.
- La rampa, el salto, los armónicos y el escalón no llevan ruido.
- `PI_GRU` no se midió. Los métodos Kalman tampoco. #341 cubre cinco de los seis y **`LKF` queda sin la opción**.
- La declaración de frescura de `Goertzel` acepta la nominal como argumento. `find_declaration` la toma del estimador; quien llame directamente a `goertzel_declaration` debe pasarla.
