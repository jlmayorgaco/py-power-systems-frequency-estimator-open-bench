# Límite inferior y arranque RMS de los filtros de Kalman (#341)

**Con el UKF ajustado, subir el límite inferior de 20 a 30 Hz eliminó todas las pérdidas a 60 Hz y no causó ninguna.** Recuperó los 27 registros perdidos de 720 al empezar en la nominal y los 99 perdidos al empezar 10 Hz por debajo. A 50 Hz no había pérdidas que recuperar. El estudio respalda un límite más alto a 60 Hz, no que deba ser proporcional a la nominal.

**El arranque RMS es un intercambio.** Recupera los mismos registros, pero pierde otros 22 de 720 a 60 Hz con el inicio bajo. Con los parámetros predeterminados también pierde registros si la tensión empieza en cero. Con 30 ms de silencio son 8 de 120 a 50 Hz y 16 de 120 a 60 Hz, y con 20 ms es peor a 60 Hz. El filtro publicado no pierde ninguno.

Estudio sintético. Las opciones están desactivadas de fábrica y ningún valor predeterminado cambia. El par de ruido ajustado del UKF sigue sin adoptarse.

## Opciones

Las leen UKF, CKF, EKF_Freq, Adaptive_EKF y RAEKF. No figuran en `default_config()` ni en la rejilla de ajuste.

| Clave | Valor predeterminado | Efecto |
| --- | --- | --- |
| `nominal_hz` | 60 | Fija la espera de dos ciclos, la ventana RMS, el límite proporcional y la frecuencia inicial si no se da otra. |
| `initial_hz` | `nominal_hz` | Cambia solo la frecuencia inicial. |
| `floor_policy` | `legacy-v1`, 20 Hz | `nominal-scaled-v1` usa la mitad de la nominal, sin pasar de 30 Hz: 25 Hz a 50 Hz y 30 Hz desde 60 Hz. |
| `amplitude_policy` | `legacy-v1` | `rms-start-v1` guarda el primer ciclo sin actualizar el estado. Después usa el pico RMS del ciclo anterior. |

`nominal_hz` y `initial_hz` deben estar entre 40 y 80 Hz. La primera se lee con la misma función que en los [demás métodos](NOMINAL340.md). `rms-start-v1` exige al menos cuatro muestras por ciclo nominal. LKF queda fuera porque no usa el límite de 20 Hz e **ignora las cuatro claves sin avisar**. Una clave mal escrita también se acepta en silencio, como en todos los estimadores.

```python
EstimatorRegistry.build("UKF", {"nominal_hz": 50.0, "floor_policy": "nominal-scaled-v1"})
```

**Las opciones no llegan a `ofb matrix`, a las recetas de estudios pareados ni al adaptador nativo**, que parten de `default_config()`. La búsqueda de parámetros tampoco las propone. La matriz solo transmite `nominal_hz` si figura en los valores predeterminados, así que sus ensayos de 50 Hz siguen iniciando estos filtros en 60 Hz. `ofb run` y `ofb smoke` sí pasan al filtro los `params` escritos en la receta.

### Tope de 30 Hz, añadido tras la confirmación

**La revisión encontró que el límite podía entrar en la banda válida.** El protocolo lo fijaba en la mitad de la nominal. Con una nominal de 80 Hz eran 40 Hz, justo el mínimo válido, y un filtro atascado daba una frecuencia falsa como válida. Con un tono de 30 Hz ocurría en los cinco filtros durante toda la cola. Con una señal de 78 Hz tras 100 ms de silencio, 3 de 48 registros seguían así hasta 683 ms ([tabla](evidencia/kalman341-posterior/locks.csv)).

El límite se detiene ahora 10 Hz por debajo de la banda. Es la separación que ya se había confirmado a 60 Hz. En la [tabla posterior](evidencia/kalman341-posterior/band.csv), con nominal de 80 Hz y tonos de 5 a 33 Hz, 30 Hz no añade salidas válidas a las que ya da el límite de 20 Hz. Con 35 Hz, la oscilación sí llega a la banda en Adaptive_EKF y RAEKF. RAEKF con el par ajustado da hasta un 23 % de salidas válidas incluso con 20 Hz. Es un comportamiento anterior.

Los tres registros de 78 Hz siguen perdidos, pero su cola ya no es válida. Antes de bloquearse aún entregan hasta 81,3 ms de salidas válidas erróneas. Las pruebas cubren nominales de 50, 60, 70, 79 y 80 Hz.

**Las tablas registradas no cambian**, porque a 50 y 60 Hz el límite es el mismo. `--check` las reproduce con el código corregido. Por encima de 60 Hz la opción no se ha confirmado.

### Elección de la proporción

La mitad se eligió con los datos de #279 y no se buscó otra proporción. **La proporcionalidad por sí sola no basta:** un tercio de la nominal deja los 20 Hz actuales a 60 Hz y en #279 perdía registros a 50 Hz.

## Orden del registro

Horas UTC del 27 de diciembre de 2026. Las dos primeras son de la actividad de la rama en GitHub y las otras del reloj local.

| Paso | Hora |
| --- | --- |
| [Protocolo](protocols/kalman341.json) solo, `ddac56d` | 04:24:12 |
| Código y pruebas, `11a46a1` | 05:31:02 |
| Inicio de la confirmación | 05:31:11 |
| Fin | 06:11:40 |

Se ejecutó una vez, con 40 320 ensayos sobre 2 880 entradas distintas. Ninguna aparece en #279. Antes se probó el programa con un bloque por estrato de las semillas de desarrollo, sin cambiar después el protocolo.

## Diseño

Tonos de 0,5 s a 10 kHz y 40 dB, con desvío uniforme de ±2 Hz respecto a la nominal. Usa los 12 estratos de fase y pico de #279, con 60 bloques nuevos en cada uno. El filtro empieza 10 Hz por debajo de la nominal, en ella o 10 Hz por encima.

El brazo de referencia es el que perdía registros en #279: UKF con q = 0,25 y r = 0,01, límite de 20 Hz, 1 pu durante el primer ciclo y RMS del ciclo anterior después. Captura significa que todas las salidas entre 200 y 500 ms son válidas y con error de hasta 5 Hz. **Los umbrales de 5 Hz, 0,1 Hz y 200 muestras son provisionales.**

## Capturas ganadas y perdidas

Perdidos de 720. Entre paréntesis, los que la referencia sí capturaba.

| Nominal e inicio | Referencia | Límite | RMS | Ambos |
| --- | ---: | ---: | ---: | ---: |
| 60 Hz, por debajo | 99 | 0 (0) | 22 (22) | 0 (0) |
| 60 Hz, en la nominal | 27 | 0 (0) | 0 (0) | 0 (0) |
| 60 Hz, por encima | 0 | 0 (0) | 0 (0) | 0 (0) |
| 50 Hz, los tres inicios | 0 | 0 (0) | 0 (0) | 0 (0) |

Cero de 720 es compatible con una tasa de hasta el 0,53 % (Wilson, 95 %). La media oculta los estratos: con el inicio bajo, la referencia captura 2 de 60 en el peor. RMS captura 45 de 60 en el suyo.

## Hipótesis

| Hipótesis registrada | Resultado |
| --- | --- |
| H1. El límite gana capturas a 60 Hz | Se cumple: +13,8 puntos (de +11,2 a +16,3) desde abajo y +3,8 (de +2,3 a +5,2) desde la nominal |
| H2. RMS gana capturas a 60 Hz | Se cumple: +10,7 (de +7,8 a +13,6) y +3,8 (de +2,3 a +5,2) |
| H3. Sin capturas perdidas | Se cumple con el límite y con ambos. **No se cumple con RMS** |
| H4. Sin cambio de error en los ya capturados | Se cumple en las tres opciones. Todos los intervalos quedan a menos de 0,001 mHz de cero |
| H5. RMS retrasa el primer resultado útil un ciclo como máximo | Se cumple: +2,08 ms a 50 Hz y +4,85 ms a 60 Hz desde la nominal |
| H6. Empezar por encima captura más que en la nominal, 60 Hz | Se cumple: +3,8 puntos |
| H7. Límite frente a RMS, inicio bajo a 60 Hz | El límite captura más: +3,1 puntos (de +1,7 a +4,4) |
| H8. Con los parámetros predeterminados no se pierde nada | **No se cumple.** RMS pierde 1 de 120 en Adaptive_EKF a 60 Hz. Las otras 89 celdas no pierden |

Con la regla registrada, el límite queda **respaldado** y RMS como **intercambio**. RMS permanece en el paquete porque H2 se cumple y ninguna celda primaria empeora en conjunto. Los intervalos son puntuales, sin corrección por multiplicidad. [Tabla](evidencia/kalman341/hypotheses.csv) · [Contrastes](evidencia/kalman341/contrasts.csv).

**H6 impide recomendar la frecuencia inicial correcta como regla.** A 60 Hz, el inicio 10 Hz demasiado alto no perdió ninguno y la nominal perdió 27. Con el límite proporcional, los tres inicios capturan todo.

## Coste en error y tiempo

Media / mediana / máximo, inicio en la nominal. El RMSE solo incluye registros capturados.

| UKF ajustado | RMSE 50 Hz (mHz) | RMSE 60 Hz (mHz) | Útil 50 Hz (ms) | Útil 60 Hz (ms) |
| --- | ---: | ---: | ---: | ---: |
| Referencia | 16,7 / 16,2 / 31,7 | 15,6 / 15,4 / 26,6 | 58,6 / 50,9 / 126,0 | 50,0 / 44,4 / 104,3, faltan 27 |
| Límite | 16,7 / 16,2 / 31,7 | 15,4 / 15,2 / 26,6 | 55,5 / 50,9 / 108,5 | 50,2 / 45,6 / 100,8 |
| RMS | 16,7 / 16,2 / 31,7 | 15,4 / 15,2 / 26,6 | 60,6 / 46,7 / 111,1 | 56,2 / 42,1 / 100,7 |
| Ambos | 16,7 / 16,2 / 31,7 | 15,4 / 15,2 / 26,6 | 60,2 / 46,7 / 102,9 | 55,6 / 42,1 / 98,8 |

**El retraso de RMS crece cuando el inicio está lejos.** Desde los inicios bajo y alto es de 14,1 a 17,6 ms de media, con un máximo de 61,9 ms. Tras la espera obligatoria, RMS también entrega más tiempo de salidas válidas erróneas en el peor registro a 60 Hz desde arriba: 19,3 ms frente a 3,4 ms. A 50 Hz desde arriba, el límite sube ese máximo de 10,6 a 16,9 ms.

**El peor caso es el silencio inicial con los parámetros predeterminados.** Con ambas opciones, el máximo de salidas válidas erróneas sube de 14,5 a 67,6 ms a 60 Hz y de 8,6 a 36,2 ms a 50 Hz.

**El límite nuevo deja de seguir frecuencias internas inferiores.** Con nominal de 60 Hz, un tono de 22 o 27 Hz se lee como 30,0 Hz, marcado como no válido.

## Parámetros predeterminados

120 registros por celda, cinco filtros, dos nominales y tres inicios. Los filtros publicados no perdieron ninguno, así que no hay capturas que ganar. El límite no cambia el RMSE medio ni pierde registros.

RMS reduce mucho el error. En el UKF desde la nominal pasa de 1 378 / 1 379 / 1 895 a 58 / 53 / 111 mHz a 50 Hz, y de 1 097 / 1 103 / 1 507 a 49 / 45 / 83 mHz a 60 Hz. Esa mejora viene de sustituir la regla de amplitud durante todo el registro, no solo del arranque. [Todas las celdas](evidencia/kalman341/pool.csv).

## Condiciones difíciles

Descriptivo, UKF, inicio en la nominal, 120 registros por celda. Perdidos a 50 / 60 Hz.

| Condición | Referencia ajustada | Límite | RMS | Ambos | Publicado | Predeterminado con ambos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ruido de 20 dB | 0 / 5 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Continua de 0,1 pu | 3 / 1 | 0 / 0 | 0 / 0 | 0 / 0 | 120 / 120 | 38 / 23 |
| Tercer armónico del 10 % | 0 / 4 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Hueco al 50 % a los 100 ms | 0 / 4 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Tensión cero durante 30 ms | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | **8 / 16** |
| Señal unos 7 Hz por debajo | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

Capturar no es medir bien. Con continua, los brazos ajustados conservan un RMSE medio de 1,0 a 1,2 Hz y ninguno alcanza el criterio de 0,1 Hz. Los fallos del publicado con continua son errores de más de 5 Hz, no necesariamente pérdidas de seguimiento.

**Los registros perdidos con tensión inicial cero acaban pegados al límite nuevo, 25 o 30 Hz.** El límite proporcional no evita ese bloqueo.

## Análisis posterior

**Nada de esta sección estaba registrado.** Se hizo con los resultados conocidos y, salvo la separación por opción, lo pidió la revisión. Las [tablas](evidencia/kalman341-posterior) se generan con [este guion](../../scripts/kalman341_posthoc.py).

### Silencio inicial

En los registros de la condición registrada, el límite solo pierde 0 / 0 y RMS solo pierde 8 / 16. La causa es la opción RMS.

**Los 30 ms registrados son un punto, no el peor caso.** Con registros nuevos de 800 ms y 48 por celda, el filtro publicado y el límite solo no pierden ninguno. RMS y ambas opciones pierden lo mismo:

| Silencio (ms) | 20 | 30 | 50 | 100 |
| --- | ---: | ---: | ---: | ---: |
| 50 Hz, perdidos de 48 | 3 | 3 | 2 | 4 |
| 60 Hz, perdidos de 48 | 15 | 8 | 1 | 4 |

Con señal y nominal cercanas a 80 Hz no se perdió ninguno en estos sorteos. Los tres registros de la revisión muestran que puede ocurrir. No se ha probado el mecanismo ni un remedio. [Tabla](evidencia/kalman341-posterior/silence.csv).

### Qué significa el resultado del límite

UKF ajustado, brazo de referencia con otros límites fijos, los mismos 720 registros. Perdidos con el inicio bajo / en la nominal.

| Límite (Hz) | 16,67 | 18 | 20 | 22 | 23 | 24 | 25 | 27 | 30 | 35 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 60 Hz | – | – | 99 / 27 | 42 / 13 | 3 / 3 | 0 / 0 | – | 0 / 0 | 0 / 0 | 0 / 0 |
| 50 Hz | 116 / 90 | 31 / 19 | 0 / 0 | – | – | – | 0 / 0 | – | – | – |

**Cualquier límite fijo desde 24 Hz hace lo mismo a 60 Hz.** Un valor fijo de 25 Hz también conservaría todas las capturas a 50 Hz. Por eso estos datos no demuestran que haga falta un límite proporcional. En las celdas registradas de 50 Hz no se perdió nada y no pueden comprobarlo. Que 18 Hz falle a 50 Hz y 22 Hz a 60 Hz es compatible con un umbral que crece con la nominal, pero son solo dos nominales. [Tabla](evidencia/kalman341-posterior/floors.csv).

### Otros filtros

El par ajustado del UKF en los cinco filtros, 60 Hz, inicio bajo, 240 registros. Perdidos, y entre paréntesis los que la referencia capturaba.

| Filtro | Referencia | Límite | RMS | Ambos |
| --- | ---: | ---: | ---: | ---: |
| UKF | 36 | 0 (0) | 5 (5) | 0 (0) |
| CKF | 30 | 0 (0) | 6 (6) | 0 (0) |
| EKF_Freq | 31 | 0 (0) | 5 (5) | 0 (0) |
| Adaptive_EKF y RAEKF | 0 | 0 (0) | 0 (0) | 0 (0) |

El intercambio de RMS no es propio del UKF. [Tabla](evidencia/kalman341-posterior/filters.csv).

## Sin probar

- **Detección de un filtro atascado y reinicio.** Fuera de este trabajo por decisión registrada.
- Una nominal mal indicada y nominales por encima de 60 Hz, salvo las comprobaciones posteriores.
- CKF y EKF con sus propios pares ajustados. Las ganancias de captura registradas son solo del UKF.
- Otras frecuencias de muestreo, escalones o rampas de frecuencia y registros reales.
- Coste de cálculo. `rms-start-v1` suma la ventana en cada muestra.

## Valores predeterminados intactos

`--identity` compara con la revisión `91e2018` las salidas de los 40 estimadores registrados en cuatro señales: 160 huellas idénticas bit a bit. Incluye frecuencia, validez, fase, amplitud, `reset()` y `run()`. PI_GRU se comparó en su modo sin PyTorch, porque el entorno no lo tiene. La comparación está fijada a esa revisión. Un cambio deliberado de un valor predeterminado tendrá que mover `BASELINE`.

## Reproducción

```sh
python -m scripts.kalman341 --identity
python -m scripts.kalman341 --check
python -m scripts.kalman341_posthoc --check
python -m scripts.kalman341 confirm --output CARPETA_NUEVA --workers 14
python -m pytest tests/test_kalman341.py tests/unit/estimators/test_kalman_start.py
```

`--check` rehace las tablas desde los ensayos guardados y repite 24 sorteos elegidos al azar con una semilla fija. La confirmación tardó 40 minutos en un equipo compartido. Repetirla no aporta evidencia nueva.
