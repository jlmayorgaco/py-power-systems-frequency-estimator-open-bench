# Validez sin estimación en banda · #304

`IpDFT`, `FFTPeak`, `RDFT` y `WLS` entregan un valor sustituto con `valid=True` cuando carecen de una estimación propia entre 40 y 80 Hz. La política opcional `validity_policy="in-band-v1"` retira la validez de esas muestras. El valor predeterminado `legacy-v1` conserva las máscaras publicadas.

```python
EstimatorRegistry.build("FFTPeak", {"fs": 10_000, "validity_policy": "in-band-v1"})
```

La frecuencia entregada es la misma con las dos políticas, bit a bit. Junto a `valid=False` aparece el valor histórico, que es finito (la última estimación o el sustituto) y no debe puntuarse. `ZeroCrossing` ya sigue este convenio con su propia `validity_policy`. Sus valores `measured-v1` y `fresh-v1` significan otra cosa y estos cuatro métodos los rechazan.

## Criterio

| Método | `legacy-v1` | `in-band-v1` exige además |
| --- | --- | --- |
| IpDFT | Primera ventana completa | Ventana no constante, pico espectral junto a los bins de la banda y estimación en (40, 80) Hz |
| FFTPeak | Ventana completa y no constante | El mismo pico y la misma banda |
| RDFT | Alguna estimación en banda desde el último silencio | Estimación bruta de esa muestra en (40, 80) Hz y ventana no constante |
| WLS | Búfer lleno | Búsqueda terminada, ventana no constante y máximo separado de los bordes de la banda |

- **Silencio.** Una ventana de muestras idénticas no contiene oscilación. La comparación es exacta y también rechaza la continua pura. Un umbral de amplitud necesitaría la escala de la tensión, que el estimador desconoce. `RDFT` cuenta muestras iguales consecutivas.
- **Pico.** Los métodos buscan el máximo solo en los bins de la banda, de modo que un tono exterior produce un máximo en el bin extremo. Sea d la distancia en bins entre un tono aislado y el bin elegido k. Para N grande y ventana de Hann, |X[k−1]| − 2|X[k]| + |X[k+1]| es proporcional a 4(d² − 1) si |d| ≤ 1 y positivo si 1 < |d| < 2. Se exige que sea menor que −10⁻¹², el suelo que ya usaba la interpolación.
- **Borde de WLS.** La búsqueda nunca sale de la banda. Un máximo a menos de 10⁻⁴ Hz del borde, la tolerancia de la búsqueda, indica que el criterio sigue creciendo hacia fuera.

## Resultados

Cada fila es una traza determinista de 2 s a 10 kHz, evaluada desde 0,5 s como en #294. La cobertura divide por las 15 000 muestras previstas. Las tablas incluyen el soporte común y aplican el límite del 95 % de [#209](PANEL209.md). Como `in-band-v1` solo retira muestras, el soporte común de las dos políticas es el suyo y el error en él es idéntico. La política cambia qué se puntúa, sin mejorar ninguna estimación.

En los tonos nominales y desviados (0, +1 y ±2,7 Hz) la cobertura sigue siendo 1 en los cuatro métodos, con y sin las correcciones de #291 y #294. La excepción es `RDFT` predeterminado a 50 Hz. Estas son las filas con pérdida de cobertura y configuración predeterminada salvo la ventana.

| Entrada | Cobertura `legacy-v1` | RMSE, Hz | Cobertura `in-band-v1` | RMSE, Hz |
| --- | ---: | ---: | ---: | ---: |
| IpDFT, 50 Hz, N=128 | 1,000 | 9,085 | 0,243 | 5,311 |
| IpDFT, 60 Hz, N=128 | 1,000 | 7,661 | 0,305 | 13,883 |
| FFTPeak, 50 Hz, N=128 | 1,000 | 11,853 | 0,282 | 15,614 |
| FFTPeak, 50 Hz, N=256 | 1,000 | 10,000 | 0,000 | sin salida |
| FFTPeak, 60 Hz, N=128 | 1,000 | 7,196 | 0,364 | 11,923 |
| RDFT, 50 Hz, N=256 | 1,000 | 8,509 | 0,840 | 8,247 |
| RDFT, 50 Hz, N=64 | 1,000 | 15,267 | 0,180 | 13,093 |
| RDFT, 50 Hz, N=128 | 1,000 | 13,624 | 0,600 | 15,905 |
| RDFT, 60 Hz, N=64 | 1,000 | 17,122 | 0,240 | 12,158 |
| WLS, 50 Hz, N=64 | 1,000 | 18,669 | 0,068 | 18,460 |
| WLS, 50 Hz, N=128 | 1,000 | 6,128 | 0,761 | 4,236 |
| WLS, 60 Hz, N=64 | 1,000 | 19,163 | 0,102 | 8,935 |
| WLS, 50 Hz, N=128, salto 256, muestras 0 a 999 | 0,873 | 7,489 | 0,489 | 4,649 |

Todas quedan por debajo del 95 % y no admiten comparación. El RMSE puede subir al retirar muestras, porque a 60 Hz el sustituto coincide con la referencia. Con 128 muestras y 60 Hz, la parábola de `FFTPeak` supera a la interpolación de Hann con la máscara histórica (7,196 frente a 9,149 Hz). En el soporte que ambas comparten con `in-band-v1`, el 35,6 %, el orden se invierte (11,674 frente a 9,516 Hz). Con ese soporte la comparación también se retiene.

En los [registros de #291](evidencia/validez-304-ipdft291.csv) las dos políticas dan la cobertura y el RMSE ya publicados. Figuran como no comparables porque su denominador incluye las 1023 muestras de arranque.

Cobertura de `in-band-v1` sin tono en la banda. Cada par es la configuración predeterminada y la corrección opcional. `legacy-v1` marca todo como válido en estas entradas, salvo `FFTPeak` en silencio y continua y `RDFT` en silencio, continua, 300 Hz y, con ciclos enteros, 100 Hz.

| Entrada | IpDFT | FFTPeak | RDFT | WLS |
| --- | ---: | ---: | ---: | ---: |
| Silencio | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Continua | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 39 Hz | 0 / 0 | 0 / 0 | 0,382 / 0,415 | 0 / 0 |
| 85 Hz | 0 / 0 | 0 / 0 | 0,244 / 0,492 | 0 / 0 |
| 100 Hz | 0 / 0 | 0 / 0 | 0,120 / 0 | **1 / 1** |
| 300 Hz | 0 / 0 | 0 / 0 | 0 / 0 | **1 / 1** |
| Ruido blanco sin tono | 0,727 / 0,761 | 0,395 / 0,463 | 0,344 / 0,519 | 0,744 / 0,744 |

[Tabla principal](evidencia/validez-304.csv) · [Bordes](evidencia/validez-304-bordes.csv) · [Cortes](evidencia/validez-304-cortes.csv) · [Comparaciones entre métodos](evidencia/validez-304-pares.csv)

## Debilidades

- **WLS acepta tonos exteriores.** Con 20, 100, 120 y 300 Hz el máximo es un lóbulo lateral dentro de la banda y la cobertura sigue en 1. A 100 Hz entrega entre 70 y 74 Hz. Detectarlo exigiría un umbral de energía explicada, que esta política no introduce.
- **RDFT acepta parte de los tonos exteriores.** Su estimación bruta ondula y cruza la banda. `in-band-v1` comprueba cada muestra por separado.
- **El ruido sin tono pasa a menudo.** Una validez de `in-band-v1` no acredita que haya señal. Tras una caída, basta un residuo de ruido para que la ventana deje de ser constante.
- **Se pierden tonos legítimos cerca de los bordes.** El sesgo de las interpolaciones históricas saca la estimación de la banda. `IpDFT` pierde toda la cobertura a 79 y 79,5 Hz y `FFTPeak` entre 40,5 y 44 Hz. Con `hann-v1` y `hann-three-point-v1` la conservan en los doce tonos del barrido. `WLS` baja a 0,659 a 40,5 Hz, 0,795 a 41 Hz y 0,793 a 79,5 Hz, y con `real-ls-v1` queda en 1. `RDFT` con bin de 60 Hz baja a entre 0,41 y 0,55 de 40,5 a 48 Hz. Sus ciclos enteros también pierden cobertura entre 72 y 79,5 Hz.
- **Una muestra válida puede tener un error grande.** Después de un corte de 0,3 s la validez vuelve antes de renovar la ventana, entre 7 y 263 muestras tras el regreso del tono. En los 200 ms siguientes el error máximo de las muestras válidas llega a 19,68 Hz en `RDFT` y a 13,53 Hz en `WLS` con `real-ls-v1`.
- **La pérdida se detecta tarde.** El último resultado se mantiene mientras la ventana contiene parte del tono, hasta 1215 muestras en `IpDFT`.
- **`RDFT` no se recupera de una entrada no finita** hasta llamar a `reset()`. Así ocurre también con `legacy-v1`.
- **`run()` devuelve solo frecuencias.** Los corredores que lo usan no ven esta política. Hay que leer `update()` o, en `IpDFT`, `run_with_mask()`.

## Política de los resultados publicados

Ningún resultado publicado de estos cuatro métodos usa `in-band-v1`. El [catálogo](../guide/catalog.md) lo indica en cada uno.

| Resultado | Política |
| --- | --- |
| [Matriz de cobertura](../guide/coverage.md), [catálogo #238](CATALOGO238.md), [auditoría #224](AUDITORIA224.md), [piloto](pilot.md), [#291](IPDFT291.md) y [#294](VENTANAS294.md) | Máscara `legacy-v1` |
| [Estudio híbrido](validation/hybrid_experiment.md) | `FFTPeak.run()`, sin máscara del estimador |
| Panel [#209](PANEL209.md) y `legacy_sgsma` | Código ajeno a estas clases |

Las expresiones que fijan la máscara no han cambiado desde las revisiones `f5f9eb3` (matriz) y `90a2592` (catálogo #238). No se recalculó ninguna puntuación anterior.

## Reproducción

```sh
python -m scripts.validity304 --output CARPETA
python -m scripts.validity304 --identity bd6b1f3529fa127fed0c364cc13c0747c9ba9741
python -m pytest tests/test_validity304.py
```

La carpeta debe existir y no contener las tablas. La segunda orden compara las salidas predeterminadas con las de la revisión indicada en 180 trazas. Cruza las correcciones opcionales, dos o tres ventanas por método y diez señales, con igualdad bit a bit de `update()`, `valid` y `run()`. Necesita el historial de Git. Las pruebas vuelven a calcular todas las tablas salvo la de #291, que se contrasta con la evidencia publicada.

Las señales son sintéticas, con una sola frecuencia de muestreo y, fuera de los registros de #291, una sola fase inicial. No se evalúan armónicos, saltos de fase ni registros reales. Falta la revisión independiente que exige #304.
