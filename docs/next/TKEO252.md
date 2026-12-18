# TKEO 252-v1 · El tamaño de bloque forma parte de la prueba

La [ruta de validación](RUTA_STREAM.md) exige separar la corrección de flujo
de la exactitud de la estimación. `TKEOBackwardV1` recupera en flujo la salida
del control P03 en bloque completo. Conserva el algoritmo histórico y el
registro de 40 métodos, incluido el TKEO centrado. Se importa explícitamente.

```python
import numpy as np
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    FRESH, TKEOBackwardV1,
)

estimator = TKEOBackwardV1()
t = np.arange(4001) / 10000
voltage = np.cos(2 * np.pi * 59.3 * t + 0.37)
hz, initialized, codes = estimator.process_block(voltage[:64])
frequency, ready, decision = estimator.update(float(voltage[64]))
fresh = codes == FRESH
state = estimator.snapshot()
```

El perfil fija 10 kHz, inicio a 60 Hz y media exponencial de peso 0,01.
El estado conserva cuatro muestras, frecuencia, índice del último candidato
aceptado y contadores. `reset()` empieza un registro nuevo. Una entrada
inválida rechaza el bloque entero. Las decisiones distinguen inicio (0),
aceptación (1), energía (2), dominio del arco coseno (3) y banda (4).
La inicialización se activa con el primer candidato aceptado y persiste
incluso si la señal desaparece. Sólo el código 1 indica información nueva.

Para un tono de frecuencia angular digital ω, el cociente de energías de la
primera diferencia y la señal vale 4 sin²(ω/2). De ahí se recupera cos(ω).
La diferencia centrada produce 4 sin²(ω), que requiere dividir el ángulo
por dos en la banda estudiada. Las dos variantes tienen distintos umbrales
y suavizado. Se preserva la aritmética exponencial de P03 en retenciones.
Una variación de un bit en la frecuencia no identifica un candidato nuevo.

## Reproducción desde el checkout

Usar una copia de P03 que contenga `1f0a249989574fd7be402192597ed5a9b46ab220`
y las trazas verificadas de [209-v1](PANEL209.md). Si faltan, generarlas con
`ofb panel run --p03 RUTA_P03 --workers 4 -o run`. Elegir un destino nuevo.

```sh
python -m pip install -e ".[dev,panel]"
python -m pytest tests/test_stream_panel.py tests/unit/estimators/test_tkeo_backward.py
python -m scripts.tkeo_study --paper-repo RUTA_P03 --traces run/traces --output tkeo252 --workers 6
python -m scripts.stream_report tkeo252
```

Abrir `index.html`. Se generan gráficas SVG, PNG y PDF. `trials.csv`
incluye errores absolutos, duración por encima de 0,5 Hz, ausencias,
edad y actualizaciones. El TKEO centrado cuenta los candidatos internos
antes del promedio de 167 muestras. El control histórico aporta únicamente
salidas numéricas. `traces.csv` vincula cada NPZ a su huella. Conservar también
las entradas de 209-v1, que contienen los tiempos, tensión, referencia y P03 completo.

## Resultados observados

- En los [15 controles cortos](evidencia/tkeo-252-controls.csv), particiones
  de 1, 2, 3, 4, 64, 257 y aleatorias dieron iguales valores, máscaras,
  decisiones y estado final. Los tests cubren además bloques vacíos y reinicio.
  El tono de 59,3 Hz reproduce las 3.998 discrepancias del escalar histórico.
  En la falla compuesta, los bloques de 64 pierden cuatro aceptaciones y se
  separan hasta 0,290411 Hz. Los bloques de 257 coinciden en esa señal.
- En las [40 condiciones](evidencia/tkeo-252-conditions.csv) con 60 bloques,
  cada flujo tuvo las 5.000 entregas posteriores disponibles. El resultado
  nuevo igualó exactamente al control P03 completo en los 2.400 registros.
  Las particiones escalares, 64 y 257 conservaron ese resultado. Con el
  algoritmo histórico hubo diferencias mayores que 10⁻⁸ Hz en 2.400, 2.395
  y 2.283 registros, respectivamente.
- El RMSE medio fue 17,7065 Hz para la diferencia hacia atrás y 10,6643 Hz
  para la centrada. Sólo el 3,7593 % y el 0,9259 % de los instantes,
  respectivamente, aportaron candidatos nuevos. Hubo 9.161 aceptaciones
  simultáneas en 12 millones de instantes. En 297 ensayos no hubo ninguna. La versión escalar histórica
  repite 60 Hz sin estimar. Obtiene 0,5756 Hz de RMSE medio porque 16 de
  las 40 referencias son constantes a 60 Hz. Este control negativo ilustra
  por qué el error debe ir acompañado de cobertura y frescura.
- Los [contrastes](evidencia/tkeo-252-contrasts.csv) usan bloques completos.
  El de TKEO nuevo frente a P03 completo es cero en todos los bloques.
  La paridad de ejecución queda verificada en estas entradas. La respuesta
  al ruido sigue siendo inadecuada para recomendar el algoritmo como referencia
  de precisión o para alegar cumplimiento normativo.
