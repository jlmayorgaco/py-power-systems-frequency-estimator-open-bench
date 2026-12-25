# Interpolación de IpDFT con ventana de Hann · #291

El método registrado `IpDFT` aplica una ventana de Hann y corrige el pico con la fórmula de la ventana rectangular. En un tono limpio de 60 Hz entrega 62,32 Hz. Ese cálculo se conserva como control histórico con el nombre `legacy-v1` y sigue siendo el predeterminado. La política opcional `hann-v1` usa la corrección que corresponde a la ventana.

```python
from openfreqbench.estimators.registry import EstimatorRegistry

ipdft = EstimatorRegistry.build("IpDFT", {"fs": 10000, "interpolation_policy": "hann-v1"})
```

La política se omite en `default_config()` y en la rejilla de calibración, por lo que las configuraciones publicadas conservan su contenido. Se debe declarar en cada comparación.

## Derivación del sesgo

Sea d la distancia en bins entre el tono y su bin más cercano, con 0 ≤ d ≤ 1/2, y ρ el cociente entre la magnitud del vecino mayor y la del pico. Para una ventana de Hann periódica y una exponencial compleja, la magnitud es proporcional a sinc(d)/(1 − d²). De ahí resultan

```text
ρ = (1 + d) / (2 − d)
legacy-v1   ρ / (1 + ρ) = (1 + d) / 3        sesgo = (1 − 2d) / 3 bins
hann-v1     (2ρ − 1) / (ρ + 1) = d           sesgo = 0
```

El sesgo de `legacy-v1` se aleja del bin más cercano. Vale un tercio de bin sobre el bin y se anula a media distancia. Con 10 kHz y 1024 muestras el bin mide 9,766 Hz y el sesgo máximo teórico es 3,255 Hz.

| Tono (Hz) | `legacy-v1` (Hz) | Error (Hz) |
| ---: | ---: | ---: |
| 58,5938 (bin 6) | 55,3353 | −3,2584 |
| 60,0000 | 62,3196 | +2,3196 |
| 61,0000 | 62,6533 | +1,6533 |
| 63,4766 (bin 6,5) | 63,4757 | −0,0008 |

`np.hanning` genera la ventana simétrica, con periodo de N − 1 muestras. La igualdad anterior es exacta solo para la periódica. `hann-v1` mantiene la ventana existente para que las dos políticas difieran únicamente en la interpolación. A la diferencia de ventana se suma la imagen de frecuencia negativa de una señal real. La tabla muestra el mayor error absoluto a 10 kHz en 401 tonos de 45 a 65 Hz, cada 0,05 Hz, con 16 fases iniciales por tono. Cada registro dura cuatro ventanas y aporta siete tramos. Son máximos sobre esta rejilla, sin garantía de cota.

| Ventana (muestras) | `legacy-v1` (Hz) | `hann-v1` (Hz) |
| ---: | ---: | ---: |
| 256 | 9,3423 | 1,2169 |
| 512 | 6,5195 | 0,1053 |
| 1024 (predeterminada) | 3,2543 | 0,0105 |
| 2048 | 1,6242 | 0,0024 |

[Barrido con el tono y la fase de cada máximo](evidencia/ipdft291-ventanas.csv)

## Comparación pareada

Ambas políticas reciben las mismas tensiones sintéticas de 1,2 s a 10 kHz, con ventana de 1024 muestras y semilla 291001. La corrección se dedujo analíticamente, sin ajustar parámetros con estos datos. Las fases y el ruido son nuevos. El caso de 60 Hz repite la frecuencia nominal del diagnóstico. Los desvíos son ±0,8 y ±2,7 Hz. El ruido es gaussiano blanco con la SNR indicada. Cada celda reúne 8 registros, o 32 en los desvíos.

RMSE en Hz sobre todas las muestras válidas.

| Condición | `legacy-v1` 50 Hz | `hann-v1` 50 Hz | `legacy-v1` 60 Hz | `hann-v1` 60 Hz |
| --- | ---: | ---: | ---: | ---: |
| Tono nominal | 2,47645 | 0,00757 | 2,32001 | 0,00696 |
| Tonos desviados | 2,13904 | 0,00670 | 2,08205 | 0,00629 |
| Rampa +1 Hz/s | 2,02757 | 0,07174 | 1,87210 | 0,07213 |
| Rampa −1 Hz/s | 2,94392 | 0,08612 | 2,78796 | 0,08571 |
| Ruido, 40 dB | 2,47630 | 0,00788 | 2,31991 | 0,00747 |
| Ruido, 20 dB | 2,47677 | 0,03474 | 2,31962 | 0,03628 |

La cobertura es del 91,47 % en todas las celdas (10 977 de 12 000 muestras). Las máscaras de ambas políticas coinciden muestra a muestra. Solo faltan las 1023 muestras de arranque. El error en rampa incluye el retardo de la ventana y la retención entre tramos, sin compensar. En el instante en que termina cada tramo, `hann-v1` queda a menos de 0,02 Hz de la frecuencia del centro de la ventana.

[Resumen con errores medios y máximos](evidencia/ipdft291.csv)

## Identidad de los resultados publicados

El cociente rectangular aparece en todas las revisiones de `f2_window/ipdft.py`, desde `bdf4bfb` hasta `8979d6f`. Por tanto, los resultados anteriores producidos por `f2_window.IpDFTEstimator` corresponden a `legacy-v1`. Otras implementaciones llamadas IpDFT usan fórmulas distintas.

| Resultado | Implementación |
| --- | --- |
| [Piloto](pilot.md), [catálogo #238](CATALOGO238.md) y lado local de la [auditoría #224](AUDITORIA224.md) | `IpDFT` local, `legacy-v1` |
| `legacy_sgsma/results_raw/*/*__IpDFT.json` | `TunableIpDFT` de `legacy_sgsma/estimators.py`. Fórmula compleja de tres bins (Jacobsen) con δ limitado a ±0,5. No es `legacy-v1` ni `hann-v1` |
| `IPDFT` en los paneles de P03, incluido [#209](PANEL209.md) | Código externo de P03, ajeno a estas políticas |

Ninguna puntuación anterior se recalculó. No hay resultados publicados con `hann-v1` fuera de esta nota. La clase homónima de `f5_parametric/ipdft.py` no está registrada y queda sin cambios.

## Límites

- Las entradas son sintéticas y sin armónicos, componente continua ni saltos. La comparación es descriptiva.
- Con 256 muestras caben unos 1,5 ciclos de 60 Hz. La imagen negativa domina y `hann-v1` también falla.
- Ambas políticas heredan la máscara original, que solo indica si se completó una ventana. Un registro en silencio entrega 48,83 Hz y un tono de 100 Hz entrega 60 Hz, ambos marcados como válidos. Con un tono de 39 Hz, `hann-v1` recurre a 60 Hz y `legacy-v1` entrega 42,30 Hz, también válidos.
- Falta una revisión independiente.

## Reproducción

```sh
python -m pytest tests/regression/test_ipdft_interpolation.py
python -m scripts.ipdft291 --output artifacts/ipdft291.csv
python -m scripts.ipdft291 --sweep --output artifacts/ipdft291-ventanas.csv
```

La primera orden comprueba la tabla del sesgo, la derivación, la identidad bit a bit del valor predeterminado, los máximos del barrido y los valores citados para silencio, 39 Hz y 100 Hz. La segunda genera la comparación pareada y la tercera el barrido de ventanas. La carpeta de salida debe existir.
