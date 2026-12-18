# ZeroCrossing · validación de intervalos y cruces espurios

La [ruta de validación](RUTA_STREAM.md) separa dos preguntas. ¿Cuándo se
dispone de una medida? ¿Qué ocurre al descartar un cruce prematuro?
Se conservan el método histórico de P03 y el panel [209-v1](PANEL209.md).

## Contrato de validez · #253

```python
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)

z = ZeroCrossingEstimator({"validity_policy": "measured-v1"})
sample = z.update(0.8, 0.0)
print(sample.frequency_hz, sample.valid, z.decision, z.age_samples)
```

El registro usa dos polaridades, media causal de cinco muestras y banda
estricta (40, 80) Hz. Cero pertenece al lado positivo. El primer cruce fija
el origen del semiperíodo. Cada cruce siguiente actualiza ese origen incluso
si el candidato se rechaza. Las tres políticas conservan la frecuencia.

| Política | Significado de valid |
|---|---|
| `legacy-v1` (predeterminada) | Máscara histórica tras latencia estructural y primer cruce. Puede incluir la inicialización nominal. |
| `measured-v1` | Ya se aceptó al menos un intervalo. Incluye retenciones de edad arbitraria. |
| `fresh-v1` | Se aceptó un intervalo en esta muestra. |

`initialized` indica arranque, `fresh` aceptación, `held` retención y
`rejected` un intervalo descartado. La edad cuenta desde la entrega entera
`last_fresh_index`. Antes de la primera medida es `None`. Los cruces se
expresan en índices fraccionarios de la señal filtrada sobre el reloj de
entrada. Un rechazo conserva `candidate_hz` durante ese paso sin mover
`last_measured_crossing_sample`. Usar `reset()` entre registros. Se exige
frecuencia de muestreo finita positiva y ventana positiva incluso para la
política original. Las políticas nuevas rechazan tensiones no finitas.

En el tono de 59,3 Hz, la máscara antigua admite las muestras 47–118
antes de la primera medición en 119. En la muestra 2014 del salto de fase,
79,999992 Hz se acepta. Con 10⁻⁵ rad adicionales, 80,000331 Hz se rechaza
y se conserva la medida del índice 1951, con edad de 63 muestras.

## Ensayo de cruces ascendentes · #254

El experimento aislado compara la interpolación de P03 con dos factores
independientes. El primero es una media causal de cinco muestras. El segundo
exige un mínimo de 125 muestras entre cruces aceptados a 10 kHz (80 Hz,
tolerancia de redondeo de 10⁻⁹ muestras, sin límite inferior de frecuencia).
El cruce va de un valor no positivo a otro positivo. El primero fija el
origen. Un rechazo conserva el último origen aceptado. Se registra también
el intervalo desde la detección anterior. Se conservan los valores extremos.

Los [23 controles](evidencia/cruces-253-controls.csv) tienen una ventana
de error de 200 ms después del índice 2000. La asociación de eventos usa
todo el registro, incluyendo el primer cruce. Cuando hay señal limpia definida
se emparejan las detecciones con raíces interpoladas por proximidad, una a
una y con tolerancia de cinco muestras. Se descuentan dos muestras de retardo
del filtro sólo para la asociación. Los desplazamientos publicados incluyen
el retardo. Una mediana nula puede ocultar un desplazamiento local, como
las 4,81 muestras en la meseta de ceros. Consultar `events.json` para cada
decisión. Los campos sin referencia se dejan vacíos.

- La inversión de la muestra 2117 produce 4531,486 Hz en P03. El filtro
  elimina el cruce adicional y la espera mínima lo rechaza sin cambiar el origen.
- La inversión en 2090 engaña al detector con sólo la espera mínima. Acepta
  el falso cruce y descarta el correcto. El error pico alcanza 10,928 Hz.
- Un salto de +91° provoca un rechazo real y una salida de 34,34 Hz. En el
  escalón a 80,1 Hz se omite un ciclo de cada dos y aparece una lectura de
  40,05 Hz. **Mantener esta regla como experimento.**

## Panel exploratorio · 40 condiciones × 60 bloques

El valor tabulado es la media de los RMSE de los ensayos en (0, 500] ms.
El RMSE agrupado da más peso a errores extremos. Ambas medidas incluyen
retenciones. La comparación requiere al menos 95 % de soporte válido común
en cada ensayo. Cada variante entregó los 12 millones de instantes puntuados.
Sólo 20 tuvieron actualizaciones nuevas simultáneas en las seis salidas.

| Variante | Media de RMSE (Hz) | RMSE agrupado (Hz) | Nuevas | Rechazadas |
|---|---:|---:|---:|---:|
| Registro histórico | 0,406825 | 0,787980 | 144524 | 231 |
| Registro con measured-v1 | 0,406825 | 0,787980 | 144524 | 231 |
| Ascendente P03 | 150,547540 | 602,475168 | 75093 | 0 |
| Sólo media | 5,342083 | 71,944991 | 72389 | 0 |
| Sólo espera | 0,388464 | 0,722092 | 72293 | 2800 |
| Media y espera | 0,374000 | 0,711750 | 72336 | 53 |

En el arranque de los 2.400 registros, la política histórica incluye
178.611 muestras previas a la primera medición. El cambio de máscara preserva
los 19.202.400 valores numéricos. F29, F30 y F35 explican el 99,38 % de la
media de RMSE del ascendente original. El método con ambos factores mejora
el promedio en 23 de las [40 condiciones](evidencia/cruces-253-conditions.csv)
frente al registro. La diferencia media es −0,032825 Hz, con intervalo
puntual del 95 % [−0,051664, −0,013869] por remuestreo de bloques completos
([15 contrastes](evidencia/cruces-253-contrasts.csv)). Los fallos de límite
impiden generalizar esa mejora. Los datos son sintéticos y ya se habían
examinado antes del experimento.

## Reproducción

Instalar las dependencias desde el checkout. Usar P03 con el objeto Git
`1f0a249989574fd7be402192597ed5a9b46ab220`. Si ya existen las trazas de
209-v1 se puede omitir la ejecución de `ofb panel run`. Elegir salidas nuevas.

```sh
python -m pip install -e ".[dev,panel]"
python -m pytest tests/test_stream_panel.py tests/test_rising_crossings.py tests/unit/estimators/test_zcd_validity.py
ofb panel run --p03 RUTA_P03 --workers 4 -o run
python -m scripts.crossing_study --traces run/traces --output zcd253 --workers 6
python -m scripts.stream_report zcd253
```

Abrir `index.html`. Conservar las entradas, las huellas, `trials.csv` y
los NPZ con frecuencia, validez, actualización y registro de eventos. Las
filas de los arreglos siguen el orden de la tabla anterior. El primer
instante de entrega se cuenta desde el inicio del registro.
