# Seguimiento, inmunidad y controles negativos

[Hoja de ruta](RUTA.md) · [Hito de desarrollo](V0.5.0.md) · [Resultados y huellas](evidencia/controles05/results.json)

## Evidencia y límites

Un error pequeño al comenzar un evento no basta para demostrar que el algoritmo sigue la frecuencia. Un predictor constante puede rechazar toda perturbación a frecuencia fija. Un reloj que conozca de antemano los parámetros del perfil público también puede reproducir una rampa sin medir tensión. Se mantienen los protocolos originales y se publican análisis adicionales.

### #269 · Controles negativos

En el panel histórico, un predictor fijo de 60 Hz tuvo menor RMSE medio que 16 de los 16 métodos en (0, 20] ms y que cinco en (0, 500] ms. Los RMSE medios del predictor fueron 169,42 y 575,64 mHz. Los 40 casos primarios y sus 60 bloques se ponderaron por igual dentro de cada ventana. No se volvieron a ejecutar los métodos P03. El [CSV de efectos](evidencia/controles05/panel-effects.csv) usa método menos constante. Los subgrupos de 16 perturbaciones sin cambio de frecuencia, 24 dinámicas y nueve rampas son exploratorios y las ventanas se solapan. En las nueve rampas, 10 de 16 métodos obtuvieron menor RMSE medio que el predictor fijo a 20 ms y 14 de 16 a 500 ms. El resultado agregado depende de la mezcla de condiciones. Solo N03, suplementario, conserva dos errores de ESPRIT en los bloques 14 y 47.

En dos ejecuciones de la auditoría, las 1 254 filas coincidieron en soporte, medias y errores Monte Carlo. Cinco extremos de intervalo variaron como máximo 2,28 × 10⁻¹³ mHz. El CSV enlazado contiene los 128 contrastes por grupo, ventana y método de la segunda ejecución.

Para el perfil research-v1 se añade la salida nominal y, en modo secuencial, una predicción congelada en la muestra 4 999, justo antes del corte. Si falta esa muestra, el segundo contraste queda sin resultado. Se exige el soporte original de los tres métodos con la referencia. Las comparaciones usan RMSE del candidato menos control en mHz. [Plantilla de cruces frente a los dos controles](evidencia/controles05/stream-controls.csv).

### #270 · Cuándo faltan datos

Se ejecutaron la plantilla secuencial y la constante de 60 Hz con cinco casos y 60 semillas por caso, empezando por 41000. Con impulsos, ZeroCrossing y el candidato constante entregaron todas las muestras y EKF_Freq entregó entre 51,71 % y 80,47 %. El análisis primario sigue omitiendo ambos contrastes. En el secundario se admitieron 60 de 60 bloques frente a ZeroCrossing y 0 de 60 frente a EKF_Freq. El RMSE cero de la constante en ese caso se explica por la referencia fija. Los resultados de cada pareja se refieren a instantes posiblemente diferentes.

- Constante · [primario](evidencia/controles05/constant-primary.csv) y [secundario](evidencia/controles05/constant-pairs.csv).
- Plantilla · [primario](evidencia/controles05/stream-primary.csv) y [secundario](evidencia/controles05/stream-pairs.csv).

Una comparación exige al menos 95 % de instantes comunes en cada bloque. Un único bloque insuficiente impide agregar. La eliminación selectiva puede invertir el signo incluso sobre el umbral. Se mantienen los denominadores y las diferencias sin imputar datos. Los intervalos son puntuales, con 10 000 remuestreos pareados por bloque. No se ordenan métodos que utilizan distintas intersecciones. Los CSV primarios del candidato constante coincidieron byte por byte con la ejecución previa a los diagnósticos.

### #271 · Confirmación con frecuencia variable

Se fijó [tracking-271-v1](protocols/tracking271.json) en `cb1cfd5` antes de observar la confirmación. Ocho bloques de calibración y 60 de confirmación, con semillas disjuntas, a 50 y 60 Hz. Cada bloque comparte fase, ruido, parámetros y corte aleatorio entre condiciones. Para las comparaciones estadísticas hay 60 bloques independientes, aunque se procesen 840 señales de confirmación. El estimador solo recibe tiempo y voltaje.

Para el contraste principal se promediaron las diferencias de RMSE en [150, 500) ms, primero en las seis condiciones dinámicas por nominal y luego entre nominales dentro de cada bloque. La diferencia cruces ascendentes menos frecuencia nominal fue **−747,12 mHz**, intervalo del 95 % **[−785,25, −708,94] mHz**. Se admitieron los 60 bloques. Este resultado corresponde al detector sencillo del protocolo y a las condiciones registradas. No estima desempeño de campo, de otro detector o de un instrumento.

![Error por ventana y método en condiciones sintéticas](evidencia/controles05/tracking.svg)

[Tabla por condición](evidencia/controles05/tracking-cells.csv). El cruce se detecta con muestra anterior negativa y actual no negativa, tras rearmar bajo −0,25 pu. Se interpola la raíz. El punto medio de las dos raíces marca la medición y la muestra de detección marca la emisión. La edad conserva la marca física al retener una salida. La nominal carece de marca de medida. La primera racha dentro de ±0,1 Hz debe durar 200 muestras durante los primeros 500 ms. Se informa su inicio, que se conoce 199 muestras después. Puede romperse más adelante. Los recuentos distinguen métricas disponibles de las que no aplican. Todos los resultados fuera del contraste principal son exploratorios.

## Repetición

En una copia de desarrollo instalada con Python, desde la raíz y usando directorios nuevos.

```sh
python -m scripts.tracking271 --split calibration --output calibration
python -m scripts.tracking271 --split confirmation --output confirmation
ofb new-method method.py
ofb check-method method.py
ofb benchmark method.py --workers 4 --trials 60 -o research
ofb verify-benchmark research --json
```

Para repetir el control constante, usar este archivo `constant.py` en lugar de la plantilla.

```python
import numpy as np

def estimate(t_s, v_pu):
    return np.full(t_s.shape, 60.0)
```

Con una [campaña P03](../guide/panel.md) previamente guardada y su huella externa en lugar de DIGEST.

```sh
python -m scripts.audit_nominal_panel campaign --expected-sha256 DIGEST --output audit
ofb panel compare constant.py campaign -o candidate --expected-sha256 DIGEST
ofb panel verify-candidate candidate campaign --expected-sha256 DIGEST
```

### #272 y #273 · Verificación

La prevalidación local revisa el contrato antes de gastar tiempo en la campaña. Verificar un informe no ejecuta el método. Un archivo íntegro puede contener predicciones fallidas o insuficientes. El resultado JSON separa esos estados. La verificación del panel recalculó 81 600 puntuaciones de 2 400 entradas primarias, dos ventanas y 17 métodos. Una excepción declarada con una predicción enteramente ausente no demuestra por sí sola la causa de la pérdida. Conservar la huella del manifiesto del candidato por separado. Usar la distribución original para la reproducción exacta.

### #274 · Distribución

El hito científico, el ensayo de instalación, la publicación firmada y la verificación del paquete público son etapas separadas. Consultar el [ticket de entrega](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/274).
