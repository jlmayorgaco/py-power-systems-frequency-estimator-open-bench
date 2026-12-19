# UKF, CKF y EKF · calibración pareada #212

**La estimación del pico domina el error en este ensayo.** Con los mismos parámetros, medir el pico mediante RMS del ciclo nominal anterior redujo el RMSE medio en las doce condiciones para los tres filtros. El ajuste adicional del UKF dejó 12 ensayos sin una sola salida válida. Se mantienen las configuraciones de producción.

| Filtro | Original | Solo RMS | Solo ajuste | Ajuste + RMS | Elegibles con ambos | Pico con ambos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| UKF | 1,24567 | 0,03969 | 0,28930 | 0,03354 | 708/720 | 0,11376 |
| CKF | 1,24559 | 0,03969 | 0,37350 | 0,03409 | 720/720 | 0,13359 |
| EKF_Freq | 1,24046 | 0,03790 | 0,36547 | 0,03161 | 720/720 | 0,12252 |

Media de los doce RMSE medios por condición, en Hz, con igual peso por condición. El pico es el máximo absoluto por muestra elegible, también en Hz. Comparar solo las medias ocultaría las pérdidas del UKF. Con RMS y parámetros originales los tres métodos entregaron el 100 % de las muestras puntuables. Alcanzaron el criterio de asentamiento 709, 709 y 715 veces respectivamente. Con ambos cambios lo alcanzaron todos los ensayos elegibles. Ningún brazo con rectificación histórica lo alcanzó.

![RMSE por condición y tratamiento](evidencia/kalman212/error.png)

## Por qué importa la amplitud

Para una senoide de pico A, la media de √2 |v| sobre ciclos completos es 2√2 A/π ≈ 0,9003 A. El suavizado causal conserva también ondulación. El sesgo medio medido antes del evento fue −0,09438 pu y la desviación típica media fue 0,05923 pu. Con RMS y parámetros originales fueron +0,00003 y 0,00280 pu. La ondulación del error de frecuencia del UKF pasó de 1,19435 a 0,03046 Hz. El RMS usa únicamente las L muestras previas, L = redondeo(fs/f nominal). La estimación del pico puede degradarse ante armónicos, transitorios de amplitud y ventanas que dejan de abarcar un ciclo.

Los [controles históricos](evidencia/kalman212/controls.json) a 59,5 Hz, fase cero y pico unitario reprodujeron 0,600855 y 1,164019 Hz con tolerancia absoluta de 10⁻⁶ Hz, 20 000 muestras a 10 kHz y 333 muestras de adquisición. Corregir la geometría de la covarianza en #204 cambió el resultado. La ablación evalúa el seguimiento de la amplitud en los filtros corregidos. No identifica por sí sola toda la causa del cambio histórico.

## Diseño y auditoría

[Protocolo](protocols/kalman212.json) registrado en `55b20c6`. La calibración usó 96 entradas y seis pares de parámetros por filtro. Dos ejecuciones generaron el mismo CSV. La [elección](evidencia/kalman212/selected.json) se fijó en `438c7ac` antes de evaluar. El UKF recibió q = 0,25 y r = 0,01. CKF y EKF recibieron q = 1 y r = 0,1. La varianza por paso de la innovación de frecuencia angular es q² en (rad/s)² y la de medición es r en pu². No se usan las etiquetas de verdad en el estimador. La inicialización se mantuvo a 60 Hz incluso para las señales de 50 Hz.

Se probaron 50 y 60 Hz, pendientes −4, 0 y +4 Hz/s desde 200 ms, entrada limpia y ruido gaussiano de SNR esperado 40 dB. Cada registro empieza 0,5 Hz bajo la nominal. Son 60 semillas reservadas por condición, compartidas entre condiciones, métodos y variantes. Las 720 entradas produjeron 8 640 salidas de ensayo. Las semillas de calibración y validación son disjuntas. Las condiciones de una misma semilla están correlacionadas.

El sesgo y la ondulación usan [100, 200) ms. La puntuación usa [200, 500) ms. Se exigen 2 850 de 3 000 muestras válidas y ese mismo mínimo de instantes compartidos en cada contraste. El tiempo de asentamiento mide el inicio del primer tramo de 200 muestras válidas con error ≤ 0,1 Hz en valor absoluto. No implica permanencia posterior. La mediana excluye los ensayos sin asentamiento, que se cuentan por separado.

![Contrastes e intervalos puntuales](evidencia/kalman212/contrastes.png)

Los [144 contrastes](evidencia/kalman212/pairs.csv) usan 2 000 remuestreos de bloques por celda, intervalos puntuales del 95 % y al menos 57 pares. El límite superior del intervalo RMS menos original quedó por debajo de −0,97 Hz en las 36 comparaciones. Los [contrastes entre métodos](evidencia/kalman212/exploratory_methods.csv) son exploratorios. No se ajustó por multiplicidad. El estudio no acredita conformidad IEEE ni desempeño con señales reales.

## Rechazos y diagnóstico exploratorio

En las seis condiciones de 60 Hz las semillas 512619 y 512641 dieron cero muestras válidas con UKF ajustado y RMS. Sus picos rondan 0,70 pu. Al repetir los doce casos, la frecuencia interna quedó entre 20 y 23,293 Hz durante la puntuación, fuera del rango válido de 40 a 80 Hz. Con q = 1, sin cambiar la misma señal ni el RMS, las 3 000 muestras de cada caso fueron válidas. Esta observación motivaría una prueba nueva de captura y fase inicial con otras semillas. No se reajustó con la validación.

![Primera pérdida de seguimiento antes de aplicar la máscara](evidencia/kalman212/diagnostic.png)

[Rechazos](evidencia/kalman212/diagnostic.csv) · [Resumen por celda](evidencia/kalman212/summary.csv) · [Verificación independiente](evidencia/kalman212/audit.json) · [Entorno y huellas](evidencia/kalman212/validation.json)

## Reproducción desde el repositorio

Con el paquete instalado en modo editable, NumPy y Matplotlib, usar una carpeta de estudio nueva. El control histórico requiere acceso Git a las dos revisiones. Para aislar las diferencias de redondeo entre bibliotecas se guarda [la senoide original](evidencia/kalman212/sine595.f64le.gz) en float64 little endian. Se comprueba su huella registrada y se contrasta cada muestra con la expresión analítica antes de ejecutar ambos filtros. Se conservan comprimidas las filas de [calibración](evidencia/kalman212/calibration.csv.gz) y [validación](evidencia/kalman212/results.csv.gz). El manifiesto identifica el CSV descomprimido. El verificador independiente reconstruye entradas, amplitudes, métricas, máscaras de elegibilidad y contrastes desde las trazas.

```sh
python -m scripts.controls212 --check
python -m scripts.kalman212 calibration --study artifacts/k212 --workers 10
python -m scripts.kalman212 validation --study artifacts/k212 --workers 10
python -m scripts.reduce212 --study artifacts/k212
python -m scripts.check212 --study artifacts/k212 --output artifacts/audit212.json
python -m scripts.failures212 --study artifacts/k212 --output artifacts/report212
python -m scripts.report212 --study artifacts/k212 --output artifacts/report212
```

Abrir `artifacts/report212/index.html` sin conexión. Los gráficos incluyen el ensayo 512600 con rampa positiva de 60 Hz y SNR 40 dB, las tablas, la señal de entrada, los errores y las amplitudes por filtro. Las 720 trazas completas se regeneran localmente.


### Portabilidad de los controles históricos

La referencia reproducida con Windows, Python 3.13.9 y NumPy 2.5.5 dio 0,6008550462 y 1,1640188844 Hz. La prueba estricta conserva la tolerancia de 10⁻⁶ Hz. En el [trabajo de Linux](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/50429904169/job/155600509269) la revisión anterior dio 0,6008612849 Hz con la misma entrada archivada y la misma cantidad de muestras útiles. Excede la tolerancia. No se ha aislado la causa numérica.

Se conservan las predicciones [anteriores](evidencia/kalman212/ukf-80c0a80.f64le.gz) y [corregidas](evidencia/kalman212/ukf-2f97364.f64le.gz) con NaN para las 333 muestras iniciales. En cualquier plataforma se recalculan ambos RMSE desde esos archivos con la tolerancia registrada. La tarea de Windows también ejecuta de nuevo ambas fuentes y exige los dos objetivos. En Linux, `python -m scripts.controls212 --portability` comprueba la identidad de código, configuración, entradas y máscaras, y cuantifica la diferencia de RMSE. Ese diagnóstico no valida la tolerancia. Para exigirla en cualquier entorno usar `--check`.
