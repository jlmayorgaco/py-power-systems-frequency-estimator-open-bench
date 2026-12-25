# Sesgo de RDFT, FFTPeak y WLS según la longitud de ventana

**Decisión.** Los valores predeterminados de los tres métodos se conservan y las puntuaciones publicadas siguen correspondiendo a la misma configuración. Tres políticas opcionales corrigen las causas identificadas en #294. Ninguna sustituye al valor predeterminado sin una campaña nueva.

## Reproducción

Cada fila es una única traza determinista. La entrada es un seno unitario sin ruido, muestreado a 10 kHz durante 2 s y entregado muestra a muestra. Las estadísticas usan las salidas válidas a partir de 0,5 s. El archivo de salida no debe existir.

```sh
python -m scripts.window_bias294 --output ventanas-294.csv
python -m pytest tests/test_window_bias294.py
```

La [tabla completa](evidencia/ventanas-294.csv) contiene sesgo medio, RMSE, amplitud pico a pico, fracción válida y retardo estructural. Añade la fracción de muestras puntuadas con estimación bruta fuera de banda y el RMSE de esa estimación bruta. El código anterior es el de la revisión 591d50b.

Los tres `SPEC` declaran solo 60 Hz como frecuencia nominal y una banda de 40 a 80 Hz. El registro admite el ensayo a 50 Hz. `RDFT` recibe `nominal_hz=50`, que determina su bin. `FFTPeak` y `WLS` no tienen un parámetro nominal y se ensayan a 50 Hz sin cambios.

## Valores predeterminados

| Método | Nominal | Sesgo, Hz | RMSE, Hz | Pico a pico, Hz |
| --- | ---: | ---: | ---: | ---: |
| RDFT † | 50 Hz | 0,123 | 8,509 | 23,547 |
| FFTPeak | 50 Hz | 0,598 | 0,604 | 0,243 |
| WLS | 50 Hz | −0,040 | 0,746 | 2,092 |
| RDFT | 60 Hz | 0,000 | 11,057 | 31,503 |
| FFTPeak | 60 Hz | −0,345 | 0,345 | 0,004 |
| WLS | 60 Hz | 0,009 | 0,603 | 1,680 |

La fracción válida es 1 en los seis casos. El signo † indica un valor truncado por la banda, como se detalla más abajo. El indicador `valid` no avisa del error.

El ticket da para `WLS` a 60 Hz una media de 60,054 Hz y 1,675 Hz pico a pico. La señal es la misma. Su media usa las últimas 5.000 muestras y su amplitud las últimas 2.000. Aquí ambas usan las 15.000 muestras desde 0,5 s y resultan 60,009 y 1,680 Hz. El RMSE del ticket usa esta misma ventana y coincide.

## Sesgo y longitud

Cada celda contiene sesgo / RMSE en Hz de la salida entregada. El signo † marca las celdas con estimaciones brutas fuera de (40, 80) Hz. `RDFT` usa `phase_avg=8` y `WLS` usa `hop_size=256`.

| N | RDFT 50 Hz | RDFT 60 Hz | WLS 50 Hz | WLS 60 Hz |
| ---: | ---: | ---: | ---: | ---: |
| 64 | 1,443 / 15,267 † | −5,656 / 17,122 † | 3,513 / 18,669 | −2,929 / 19,163 |
| 128 | 2,422 / 13,624 † | 0,000 / 11,057 | −1,340 / 6,128 | 0,887 / 4,224 |
| 200 | 0,000 / 0,000 | 0,000 / 7,628 | −0,545 / 5,298 | −0,159 / 0,939 |
| 256 | 0,123 / 8,509 † | 0,000 / 11,057 | 0,173 / 1,115 | −0,033 / 2,616 |
| 400 | 0,000 / 0,000 | 0,000 / 7,628 | −0,048 / 1,333 | 0,044 / 0,934 |
| 500 | 0,000 / 7,821 | 0,000 / 0,000 | −0,023 / 0,856 | 0,018 / 0,708 |
| 512 | 0,000 / 5,554 | 0,000 / 0,991 | −0,040 / 0,746 | 0,009 / 0,603 |
| 1000 | 0,000 / 0,000 | 0,000 / 0,000 | −0,003 / 0,215 | −0,004 / 0,176 |
| 1024 | 0,000 / 0,830 | 0,000 / 0,991 | −0,006 / 0,146 | 0,001 / 0,102 |
| 2000 | 0,000 / 0,000 | 0,000 / 0,000 | 0,000 / 0,054 | −0,003 / 0,045 |
| 2048 | 0,000 / 0,830 | 0,000 / 0,991 | 0,000 / 0,002 | 0,000 / 0,011 |

Las celdas marcadas no miden el error del estimador. `FFTPeak` sustituye la estimación bruta fuera de banda por 60 Hz y `RDFT` mantiene su salida anterior. Las dos salidas conservan `valid`. A 60 Hz la sustitución de `FFTPeak` coincide con la referencia y puntúa error cero.

| Caso marcado | Fuera de banda | RMSE entregado, Hz | RMSE bruto, Hz |
| --- | ---: | ---: | ---: |
| RDFT, 50 Hz, N=64 | 82,0 % | 15,267 | 41,524 |
| RDFT, 50 Hz, N=128 | 40,0 % | 13,624 | 15,722 |
| RDFT, 50 Hz, N=256 | 16,0 % | 8,509 | 8,655 |
| FFTPeak parábola, 50 Hz, N=128 | 71,8 % | 11,853 | 76,673 |
| FFTPeak parábola, 50 Hz, N=256 | 100,0 % | 10,000 | 16,385 |
| FFTPeak tres puntos, 50 Hz, N=128 | 67,6 % | 10,685 | 21,439 |
| RDFT, 60 Hz, N=64 | 76,0 % | 17,122 | 41,062 |
| FFTPeak parábola, 60 Hz, N=128 | 63,6 % | 7,196 | 47,077 |
| FFTPeak tres puntos, 60 Hz, N=128 | 45,7 % | 9,149 | 20,125 |

`FFTPeak` no entrega estimaciones con 64 muestras porque ningún bin cae dentro de la banda.

| N | Parábola 50 Hz | Parábola 60 Hz | Tres puntos 50 Hz | Tres puntos 60 Hz |
| ---: | ---: | ---: | ---: | ---: |
| 64 | sin salida | sin salida | sin salida | sin salida |
| 128 | 10,172 / 11,853 † | 1,029 / 7,196 † | 8,899 / 10,685 † | −2,345 / 9,149 † |
| 200 | 8,273 / 8,273 | −5,476 / 7,402 | 19,412 / 19,412 | −2,504 / 9,335 |
| 256 | 10,000 / 10,000 † | 0,745 / 1,355 | 0,141 / 0,416 | 0,095 / 0,362 |
| 400 | −0,003 / 0,003 | −1,065 / 1,067 | −0,003 / 0,003 | −0,035 / 0,095 |
| 500 | 0,001 / 0,164 | 0,000 / 0,000 | 0,067 / 0,067 | −0,001 / 0,001 |
| 512 | 0,598 / 0,604 | −0,345 / 0,345 | 0,023 / 0,031 | −0,004 / 0,005 |
| 1000 | 0,000 / 0,000 | 0,000 / 0,000 | 0,000 / 0,000 | 0,000 / 0,000 |
| 1024 | −0,280 / 0,280 | −0,329 / 0,329 | −0,002 / 0,002 | −0,002 / 0,002 |
| 2000 | 0,000 / 0,000 | 0,000 / 0,000 | 0,000 / 0,000 | 0,000 / 0,000 |
| 2048 | −0,239 / 0,239 | −0,256 / 0,256 | −0,001 / 0,001 | −0,001 / 0,001 |

En el tono sin ruido, `WLS` con `real-ls-v1` queda por debajo de 0,00002 Hz de RMSE en las once longitudes y las dos frecuencias. Ese residuo no supera la tolerancia de búsqueda, 0,0001 Hz. No se extiende a señales con ruido, sobre todo con ventanas cortas. Con 64 muestras y una sola semilla se obtienen estos RMSE en Hz.

| Ruido blanco | Periodograma 50 / 60 Hz | `real-ls-v1` 50 / 60 Hz |
| --- | ---: | ---: |
| 40 dB | 18,696 / 19,153 | 0,366 / 0,275 |
| 20 dB | 18,931 / 19,122 | 3,392 / 2,874 |

## Causa en RDFT

La suma deslizante contiene el fasor del tono y su imagen de frecuencia negativa. La imagen se anula en el bin elegido cuando la ventana abarca ciclos enteros. Con 256 muestras hay 1,536 ciclos de 60 Hz y 1,28 de 50 Hz. La fase del fasor ondula y la diferencia entre muestras reproduce esa ondulación. A 50 Hz, el 16 % de las muestras puntuadas con la configuración predeterminada tiene una estimación bruta fuera de banda y repite la salida anterior. El RMSE de 8,509 Hz y los 23,547 Hz pico a pico quedan por tanto truncados por la banda. El RMSE bruto es 8,655 Hz. La longitud correcta depende de la frecuencia nominal. Con 500 muestras el RMSE es cero a 60 Hz y 7,821 Hz a 50 Hz, donde caben 2,5 ciclos.

| Opción, `phase_avg=8` | Retardo a 50 Hz | Retardo a 60 Hz | RMSE a 50 / 60 Hz |
| --- | ---: | ---: | ---: |
| Predeterminada, `window_size=256` | 256 | 256 | 8,509 / 11,057 |
| `nominal-cycles-v1`, 3 ciclos | 600 | 500 | 0 / 0 |
| `nominal-cycles-v1`, 6 ciclos | 1200 | 1000 | 0 / 0 |

El retardo es `structural_latency_samples()` en muestras de 0,1 ms. Se recomienda una ventana de ciclos enteros cuando se admita ese retardo. El valor predeterminado no cambia, porque pasar de 25,6 a 50 ms altera el compromiso temporal de los resultados publicados. La política exige un número entero de muestras y rechaza, por ejemplo, un ciclo de 60 Hz a 10 kHz.

```python
EstimatorRegistry.build("RDFT", config={
    "fs": 10_000, "nominal_hz": 60,
    "window_policy": "nominal-cycles-v1", "nominal_cycles": 3,
})
```

La igualdad solo se cumple en la frecuencia nominal. A 59,5 Hz, con 500 muestras, queda un RMSE de 0,348 Hz con `phase_avg=8`. Con `phase_avg=500` baja a 0,003 Hz, pero tras un escalón de 60 a 59,5 Hz la salida tarda 766 muestras en permanecer a menos de 0,05 Hz. El método sigue declarando 500, porque su retardo estructural no incluye `phase_avg`. Esta omisión se documenta sin modificarla.

## Causa en FFTPeak

El código ajusta una parábola a tres magnitudes lineales de un espectro con ventana de Hann. No implementa el estimador de Quinn citado en el módulo, que usa cocientes de coeficientes complejos. Para un tono aislado a d bins del máximo y N grande, las magnitudes α, β y γ de los bins k−1, k y k+1 son proporcionales a

```text
α = (1−d)(2−d)    β = 4−d²    γ = (1+d)(2+d)
```

La parábola devuelve 3d / [4(1−d²)]. Su sesgo en bins es

```text
b(d) = d(4d²−1) / [4(1−d²)]
```

Se anula en 0 y ±1/2. Dentro de ese intervalo alcanza 0,0528 bins en |d| = 0,307. Aumentar N reduce el tamaño del bin, aunque el sesgo también depende de d y no decrece de forma monótona.

| Nominal | N | d | Sesgo teórico, Hz | Sesgo medido, Hz |
| ---: | ---: | ---: | ---: | ---: |
| 50 Hz | 512 | −0,440 | 0,601 | 0,598 |
| 50 Hz | 1024 | 0,120 | −0,280 | −0,280 |
| 50 Hz | 2048 | 0,240 | −0,239 | −0,239 |
| 60 Hz | 512 | 0,072 | −0,346 | −0,345 |
| 60 Hz | 1024 | 0,144 | −0,329 | −0,329 |
| 60 Hz | 2048 | 0,288 | −0,256 | −0,256 |

La opción `interpolation_policy="hann-three-point-v1"` calcula d = 2(γ−α) / (α+2β+γ), que es exacta para esas magnitudes. Mantiene la ventana, los saltos y el retardo de N−1 muestras. Con 512 muestras el RMSE pasa de 0,604 a 0,031 Hz a 50 Hz y de 0,345 a 0,005 Hz a 60 Hz.

La corrección supone que la imagen negativa está alejada. Con 200 muestras y 50 Hz el tono ocupa el bin 1, la imagen comparte el lóbulo principal y el RMSE empeora de 8,273 a 19,412 Hz. También empeora con 200 muestras a 60 Hz, de 7,402 a 9,335 Hz, sin salidas de banda. Con 128 muestras a 60 Hz el RMSE entregado sube de 7,196 a 9,149 Hz, pero ese orden procede de la sustitución por 60 Hz. El RMSE bruto baja de 47,077 a 20,125 Hz. Ninguna de las dos opciones sirve con esa longitud. La opción no debe usarse con ventanas de menos de tres ciclos sin medir antes su error. En `run`, una señal más corta que la ventana devuelve el valor nominal con esta política. El modo histórico conserva su transformada de la señal incompleta.

## Causa en WLS

El código maximiza el periodograma de Schuster con ventana rectangular. Recorre 64 frecuencias entre 40 y 80 Hz y refina con sección áurea a ±0,635 Hz, un paso de la rejilla. No hay pesos y el refinamiento no abarca fs/N, como indica el módulo.

El periodograma equivale a los mínimos cuadrados de una exponencial compleja. Para un seno real equivale solo de forma asintótica, porque sustituye la matriz de Gram del coseno y el seno por (N/2)·I. El término omitido es la interferencia con la imagen negativa y su signo depende de la fase inicial de cada bloque. Con saltos de 256 muestras la fase cambia entre bloques y desplaza el máximo. Por eso oscila la estimación de un tono estacionario. Los ciclos enteros no bastan. Con 500 muestras a 60 Hz el RMSE es 0,708 Hz, ya que la interferencia se anula en la frecuencia del tono y no su pendiente.

La opción `criterion_policy="real-ls-v1"` maximiza la energía explicada con la matriz 2×2 completa. Usa la misma búsqueda y conserva el retardo de N muestras. La desaparición de la oscilación con la búsqueda intacta atribuye el defecto al criterio. Una prueba compara el criterio con una resolución independiente por `lstsq`.

## Casos desfavorables

RMSE a 60 Hz nominales, valor predeterminado → opción. `RDFT` usa tres ciclos.

| Entrada | RDFT | FFTPeak | WLS |
| --- | ---: | ---: | ---: |
| Tono a 61 Hz | 10,529 → 0,702 | 0,572 → 0,008 | 0,459 → 0,000 |
| Continua de 0,1 pu | 11,057 → 0,000 | 0,345 → 0,005 | 0,651 → 0,277 |
| Quinto armónico de 0,05 pu | 10,982 → 0,000 | 0,345 → 0,005 | 0,603 → 0,011 |
| Ruido blanco, 40 dB | 11,058 → 0,016 | 0,344 → 0,009 | 0,604 → 0,004 |

El modelo real de `WLS` no incluye componente continua. Con 0,1 pu conserva un error de 0,277 Hz. El ruido procede de una sola semilla y no permite inferencias estadísticas.

## Límites

Los resultados describen señales sintéticas, una sola fase inicial y una sola frecuencia de muestreo. No evalúan rampas, saltos de fase ni registros reales. Tampoco miden el coste adicional de `real-ls-v1`.

Las descripciones de los módulos `fft_peak.py` y `windowed_ls.py` se tratan en #296 y siguen sin corregir en este cambio. Quedan sin corregir tres defectos de validez anteriores a este cambio.

- `FFTPeak` entrega 60 Hz como válidos cuando la estimación bruta sale de la banda.
- `RDFT` repite su salida anterior como válida en el mismo caso.
- En `WLS`, si `hop_size` supera a `window_size`, se marcan como válidos los 60 Hz iniciales antes de resolver el primer bloque. Con ventana 128 y salto 256 ocurre entre los índices 127 y 254.

La revisión independiente que exige #294 está pendiente.
