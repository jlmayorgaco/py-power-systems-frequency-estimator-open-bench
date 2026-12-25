# Captura de los filtros de Kalman según el arranque (#279)

**Las pérdidas del UKF ajustado se repiten con fases nuevas y son pérdidas de arranque.** A 60 Hz, con el estado inicial correcto, el UKF con ajuste y RMS no capturó 35 de 720 registros (4,9 %). Sin el ajuste no perdió ninguno. Si el estado empieza en 50 Hz, pierde 96 de 720 (13,3 %). Las señales de 50 Hz con el estado publicado de 60 Hz se capturaron todas.

Estudio sintético. Ningún estimador, valor predeterminado ni control publicado cambia, y ningún brazo se propone para uso.

## Orden del registro

Horas UTC del 25 de diciembre de 2026, según la actividad de la rama en GitHub salvo la segunda.

| Paso | Commit | Hora |
| --- | --- | --- |
| [Protocolo](protocols/capture279.json), solo | `a52c9f85835b4110e0a28efe8a3f78bb8d061500` | 19:18:55 |
| Inicio de la confirmación, reloj local | | 19:24:06 |
| Código y pruebas de las definiciones | `ff815f078a1701454a8a5feab5e3a86a46700a78` | 19:24:20 |

**El código llegó a GitHub 14 s después de empezar la ejecución**, porque un formateador detuvo el primer intento de commit. La ejecución tardó 2 548 s y no escribe nada hasta terminar. El guion usado es idéntico al de ese commit. La confirmación se ejecutó una sola vez. Antes se probó el programa con 2 bloques por estrato de las semillas de desarrollo registradas, sin cambiar después el protocolo.

## Las doce pérdidas de #212

Son las filas `UKF`, `tuned_rms` con estado `invalid` de [results.csv.gz](evidencia/kalman212/results.csv.gz), repetidas en [diagnostic.csv](evidencia/kalman212/diagnostic.csv): semillas 512619 y 512641 a 60 Hz, con pendientes de −4, 0 y +4 Hz/s, sin ruido y a 40 dB. Las doce entradas regeneradas coinciden con su huella archivada, que figura en [known.csv](evidencia/capture279/known.csv).

**Son dos sorteos, no doce casos independientes.** La pendiente empieza a los 200 ms y la frecuencia interna ya había salido de la banda a los 7,2 ms.

Un [segundo filtro](../../scripts/ukf_decimal279.py), escrito aparte con 50 dígitos y sin importar nada del paquete, da el mismo recorrido con una diferencia máxima de 1,6 × 10⁻⁶ Hz.

| Comprobación en las doce entradas | Resultado |
| --- | --- |
| Suma de pesos, media y covarianza de los puntos sigma | Error menor que 10⁻⁴⁰ |
| Varianza mínima de la innovación, con r = 0,01 | 0,0100 |
| Varianza y determinante mínimos de P | 2,9 × 10⁻⁴ y 1,3 × 10⁻³ |
| Mayor innovación normalizada al cuadrado | De 166 a 181 |
| Frecuencia interna en la ventana de puntuación | De 20 a 23,293 Hz |

| Cambio, uno cada vez | Capturadas de 12 |
| --- | ---: |
| Ninguno, filtro del paquete o de 50 dígitos | 0 |
| Frecuencia inicial verdadera | 0 |
| Fase inicial verdadera | 12 |
| Fase y frecuencia verdaderas | 12 |
| Pico verdadero durante el primer ciclo, en lugar de 1 pu | 12 |
| CKF o EKF con el mismo par q = 0,25, r = 0,01 | 0 |

Con la regla registrada **las doce son de inicialización**. Ninguna es numérica ni de seguimiento. La covarianza es válida, pero el filtro confía en un estado equivocado, como muestra la innovación. CKF y EKF pierden las mismas entradas con ese par, de modo que el fallo no es propio del UKF. Los cambios usan la verdad y sirven solo para diagnosticar.

## Diseño

Tono constante medio hercio por debajo de la nominal, 10 kHz y 0,5 s. Doce estratos (cuadrante de fase por tercio del pico entre 0,65 y 1,25 pu) de 60 bloques cada uno. Son 720 bloques independientes, compartidos entre nominales, ruidos, estados iniciales, métodos y brazos. En total, 2 880 entradas y 69 120 ensayos.

- **Brazos.** Original (q = 1, r = 0,01, amplitud publicada), RMS, ajuste y ambos. Los pares ajustados son los de #212: 0,25 y 0,01 en UKF, 1 y 0,1 en CKF y EKF.
- **Estado inicial.** Correcto es la nominal de la señal. Desplazado es la otra nominal. El publicado es 60 Hz: desplazado a 50 Hz y correcto a 60 Hz. Solo cambia la frecuencia inicial.
- **Captura.** Todas las salidas entre 200 y 500 ms son válidas y su error no pasa de 5 Hz, la mitad de la distancia entre nominales. No mide exactitud.
- **Primer resultado útil.** Inicio de las primeras 200 muestras válidas seguidas con error de hasta 0,1 Hz, desde la primera muestra.
- **Abstención.** Salidas no válidas después de los 33,3 ms de arranque obligatorio.

## Captura

40 dB, 720 bloques por celda. Todas las celdas de 50 Hz y las que no aparecen aquí dieron 720 de 720 (intervalo de Wilson del 95 %, de 0,995 a 1).

| 60 Hz | Estado | Capturados | Intervalo | Peor estrato, de 60 |
| --- | --- | ---: | --- | ---: |
| UKF, ajuste y RMS | correcto | 685 | 0,933 a 0,965 | 25 |
| UKF, ajuste y RMS | desplazado | 624 | 0,840 a 0,890 | 2 |
| UKF, ajuste | desplazado | 700 | 0,957 a 0,982 | 40 |
| CKF, ajuste y RMS | desplazado | 719 | 0,992 a 1,000 | 59 |
| EKF, ajuste y RMS | desplazado | 716 | 0,986 a 0,998 | 56 |

**La media oculta dónde falla.** Con el estado correcto, las 35 pérdidas están en un solo estrato, fase entre π/2 y π y pico entre 0,65 y 0,85 pu. Con el estado desplazado, ese estrato conserva 2 de 60. Los filtros siempre empiezan en fase 0. [Todos los estratos](evidencia/capture279/strata.csv).

Todas las pérdidas acaban por debajo de 40 Hz. En las del UKF con ambos cambios, la mediana de la frecuencia media ya es de unos 24 Hz o menos entre 10 y 20 ms, y ninguna se recupera. No dan una sola salida válida en la ventana puntuada. Las del UKF y el CKF con ambos cambios se abstienen los 466,7 ms completos. [Trayectorias](evidencia/capture279/trajectories.csv.gz).

## Hipótesis

| Hipótesis registrada, 40 dB | Diferencia e intervalo del 95 % | Resultado |
| --- | --- | --- |
| H1. El ajuste pierde captura. UKF, 60 Hz, estado correcto | −4,9 puntos, de −6,5 a −3,2 | Se cumple |
| H2. La frecuencia inicial correcta mejora la captura, 60 Hz | +8,5 puntos, de +6,4 a +10,5 | Se cumple |
| H2, 50 Hz | 0 puntos, de −0,4 a +0,4 | No demostrada |
| H3. RMS reduce el RMSE pareado, 12 celdas | Medias de −1,343 a −1,058 Hz, todos los intervalos por debajo de 0 | Se cumple en las 12 |
| H4. La frecuencia inicial correcta adelanta el primer resultado útil, 60 Hz | −1,54 ms, de −2,13 a −0,99 | Se cumple. La mediana es 0 |
| H4, 50 Hz | +0,46 ms, de −0,12 a +1,21 | No demostrada |
| H5. Invariantes en los 69 120 ensayos | 0 incumplimientos | Se cumple |

Intervalos puntuales, sin corrección por multiplicidad. [Tabla](evidencia/capture279/hypotheses.csv) · [Todos los contrastes](evidencia/capture279/contrasts.csv).

## Exactitud y tiempo

RMSE condicionado a la captura y primer resultado útil, como media / mediana / máximo. 40 dB, estado inicial correcto.

| Filtro y brazo | RMSE 50 Hz (mHz) | RMSE 60 Hz (mHz) | Útil 50 Hz (ms) | Útil 60 Hz (ms) |
| --- | ---: | ---: | ---: | ---: |
| UKF original | 1388 / 1382 / 1876 | 1103 / 1096 / 1494 | nunca | nunca |
| UKF RMS | 45,2 / 45,1 / 65,3 | 40,6 / 40,4 / 58,4 | 67,4 / 56,1 / 360,0 | 53,6 / 47,0 / 306,3 |
| UKF ajuste | 315 / 314 / 420 | 258 / 257 / 342 | nunca | nunca |
| UKF ambos | 14,3 / 14,2 / 21,7 | 14,1 / 13,9 / 22,5 | 56,4 / 53,5 / 128,3 | 49,3 / 45,9 / 111,0, faltan 35 |
| CKF original | 1388 / 1381 / 1876 | 1103 / 1096 / 1494 | nunca | nunca |
| CKF RMS | 45,2 / 45,1 / 65,3 | 40,6 / 40,4 / 58,4 | 67,2 / 56,8 / 360,0 | 53,0 / 46,4 / 306,3 |
| CKF ajuste | 410 / 408 / 544 | 334 / 333 / 441 | nunca | nunca |
| CKF ambos | 20,7 / 20,5 / 28,3 | 18,8 / 18,5 / 27,3 | 50,8 / 45,5 / 114,6 | 46,0 / 38,9 / 78,2 |
| EKF original | 1382 / 1376 / 1871 | 1098 / 1092 / 1490 | nunca | nunca |
| EKF RMS | 43,0 / 43,0 / 62,8 | 39,7 / 39,6 / 57,4 | 61,8 / 52,5 / 360,0 | 51,5 / 46,0 / 176,1 |
| EKF ajuste | 401 / 399 / 537 | 327 / 326 / 435 | nunca | nunca |
| EKF ambos | 17,1 / 17,0 / 25,3 | 16,6 / 16,5 / 26,1 | 51,9 / 49,2 / 111,0 | 47,5 / 44,0 / 78,3 |

**El UKF con ambos cambios tiene el menor RMSE a 60 Hz solo entre los registros que sobreviven.** El RMSE no incluye los 35 perdidos. Con el estado desplazado quedan 624 bloques con soporte común, menos del 95 % exigido, y sus contrastes de RMSE se retiran.

Una vez capturada la señal, el estado inicial no cambia el error: la diferencia media de RMSE entre estados es menor que 10⁻⁷ Hz en todos los contrastes no retirados. Las 24 celdas con el estado desplazado están en [pool.csv](evidencia/capture279/pool.csv). Ningún registro perdió la captura después de un resultado útil.

Que un filtro acabe capturando no garantiza salidas buenas desde el principio. Tras el arranque obligatorio, algún registro del UKF con ambos cambios entregó hasta 20,9 ms de salidas válidas con error mayor de 5 Hz.

## Qué corresponde a cada causa

- **Amplitud.** Domina la exactitud. La amplitud publicada nunca alcanza 0,1 Hz de error sostenido, ni con ajuste ni con la frecuencia inicial correcta. Tampoco causa pérdidas con los parámetros originales.
- **Ajuste.** Reduce el RMSE y hace frágil el arranque. Con q = 1 no se perdió ningún registro del UKF.
- **Inicialización.** A 60 Hz multiplica o reduce las pérdidas del filtro ajustado. Con los parámetros originales no cambia la captura.
- **Combinación.** Con el estado correcto, el ajuste solo pierde 0 registros y RMS solo pierde 0. Juntos pierden 35. RMS mantiene 1 pu durante todo el primer ciclo, mientras que la amplitud publicada empieza a corregirse con la primera muestra.

El [diagnóstico](evidencia/capture279/diagnosis.csv) de las 263 pérdidas del UKF con ambos cambios (los dos ruidos y los dos estados) asigna 259 a inicialización y 4 a seguimiento. **La etiqueta de esas 4 es discutible.** Son un único sorteo, con pico de 0,671 pu. Se pierde aunque la fase y la frecuencia iniciales sean verdaderas, pero se captura si el pico del primer ciclo es verdadero. La regla registrada no preveía un arranque erróneo de la amplitud. El pico verdadero del primer ciclo recupera las 263. La comprobación con 50 dígitos se hizo solo en 4 de ellas, como estaba registrado.

## Límites

- Tonos sintéticos, un desvío de −0,5 Hz, una frecuencia de muestreo, 0,5 s y dos niveles de ruido. No hay eventos, armónicos, continua, cambios de amplitud ni registros reales.
- El brazo RMS recibe la nominal de la señal para elegir la ventana, también cuando el estado inicial es el desplazado. Un equipo que no la conozca no tendría esa ventaja.
- No sabemos por qué las mismas fases y picos no producen pérdidas a 50 Hz.
- Los umbrales de 5 Hz, 0,1 Hz y 200 muestras son provisionales. El de 5 Hz se fijó sabiendo que el mayor error archivado de un ensayo capturado era 3,573 Hz.
- Las celdas de los dos ruidos comparten sorteos y no se suman como independientes. Sin ruido cambian dos recuentos en un registro: 623 en el UKF y 717 en el EKF, ambos con ajuste y RMS y estado desplazado.
- 0 pérdidas en 720 es compatible con una tasa de hasta el 0,5 %.
- La huella de una entrada depende del último bit del seno de cada plataforma. En el contenedor Linux de la integración continua las entradas de #212 no la reproducen. `known` la exige. `--check` y las pruebas comparan los resultados con una tolerancia.
- Las semillas son públicas y no hubo revisión independiente. Falta esa revisión antes de cerrar #279.

## Decisiones para el mantenedor

1. **¿Deben los filtros aceptar una frecuencia nominal o inicial?** A 60 Hz cambia la captura del filtro ajustado. Con los valores predeterminados no hay pérdidas que corregir.
2. **¿Merece RMS una identidad registrada?** Mejora mucho el error sin perder registros con los parámetros originales. Habría que probar antes armónicos, huecos y cambios de amplitud.
3. **¿Se descarta el par ajustado del UKF?** Con este arranque no es seguro. Corregir la fase inicial o la amplitud del primer ciclo exige otro protocolo y otras semillas. No se ha probado ninguna corrección aplicable.
4. **¿Se aceptan los umbrales?** Siguen siendo provisionales.

## Reproducción

```sh
python -m scripts.capture279 --check
python -m scripts.capture279 known --output CARPETA
python -m scripts.capture279 confirm --output CARPETA_NUEVA --workers 14
python -m scripts.capture279 tables --output CARPETA_NUEVA
python -m scripts.capture279 diagnose --output CARPETA_NUEVA
python -m pytest tests/test_capture279.py
```

La primera orden rehace las tablas desde los ensayos guardados y repite dos entradas completas y dos pérdidas de #212. Tarda unos 20 s. La confirmación completa tardó 42 minutos en un equipo compartido y la integración continua no la ejecuta. Repetirla no aporta evidencia nueva.
