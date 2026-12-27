# Retención limitada y calentamiento común en `ofb smoke` · #345

La política opcional `measured-support-v2` corrige dos huecos de [`measured-support-v1`](SELECCION314.md): un valor retenido solo cuenta durante 0,25 s, y todos los candidatos de una rejilla se puntúan después de la ventana más larga. El valor predeterminado sigue siendo `legacy-v1`, y `measured-support-v1` no cambia.

```yaml
benchmark:
  selection_policy: measured-support-v2
```

**No es mejor en todos los casos.** El calentamiento largo oculta el arranque lento a la sintonía. En `RLS` el nuevo ganador es mejor al final del registro y mucho peor al principio: su `RMSE_HZ` pasa de 0,34 a 3,97 Hz en el tono y de 0,52 a 9,46 Hz en el escalón ([detalle](#el-coste-en-rls)).

## Regla

El [protocolo](protocols/selection345.json) llegó a GitHub en un envío propio el 27 de diciembre de 2026 a las 04:24:28 UTC (commit `2ae27eb`), antes de escribir la regla y de ejecutar ningún candidato. Al rebasar la rama ese commit cambió de identificador. El original consta en la actividad de la rama. Las constantes no han cambiado.

Se mantienen la cobertura del 95 %, la prueba de respuesta y la puntuación de v1. Cambian dos puntos:

1. **Retención.** Una muestra no válida que repite el valor anterior tiene soporte si la última muestra válida está a 0,25 s o menos. Repetir el valor no renueva el plazo.
2. **Calentamiento.** Es el mayor entre `metrics.warm_up_s` y la latencia más larga que declara un candidato de la rejilla. Es el mismo para todos.

Si después quedan menos de 0,1 s de registro, el par termina en `no_window` y no se culpa a ningún candidato. El informe usa el [esquema 2.4](../result_schema.md) e indica el calentamiento.

El plazo de 0,25 s sale del bloque más largo de las rejillas, 2048 muestras de `Goertzel` a 10 kHz (0,2048 s). Un plazo menor descartaría un método por el tamaño de su bloque.

## Resultados

`python -m scripts.selection345 run CARPETA`: rejilla completa, una semilla, 10 kHz, registros sintéticos deterministas. Los ganadores de `legacy-v1` y v1 vienen de la tabla congelada de #314, salvo los de `PI_GRU`, cuya rejilla cambió después.

| Caso | Métodos con rejilla | Igual que v1 | Cambia | Igual que `legacy-v1` | Cambia |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tono de 60 Hz, 1 s | 39 | 34 | 5 | 32 | 7 |
| Escalón de 60 a 61 Hz, 1 s | 39 | 36 | 3 | 37 | 2 |
| Tono de 60 Hz, 5 s, seis métodos | 6 | 5 | 1 | 3 | 3 |

`PI_GRU` queda sin resultado con v1 y con v2, y cuenta como igual.

Todos los ganadores que cambian entre v1 y v2. `RMSE_HZ` y `DYN_RMSE_HZ` son los del ensayo posterior, con las ventanas de #332. Las tres últimas columnas miden el error de `run()` desde el calentamiento de v2 hasta el final, las mismas muestras para los dos ganadores.

| Caso · método | v1 → v2 | `RMSE_HZ` | `DYN_RMSE_HZ` | RMSE común | Mediana común | Máximo común |
| --- | --- | --- | --- | --- | --- | --- |
| Tono · FFTPeak | ventana 1024 → 2048 | 0,329 → 0,256 | | 0,329 → 0,256 | 0,329 → 0,256 | 0,329 → 0,256 |
| Tono · Goertzel | ventana 1024 → 2048 | 0,00695 → 0,00178 | | 0,00695 → 0,00168 | 0,00661 → 0,00146 | 0,00951 → 0,00221 |
| Tono · IpDFT | ventana 256 → 4096 | 0,977 → 0,124 | | 0,971 → 0,124 | 0,926 → 0,124 | 1,301 → 0,124 |
| Tono · RLS | `decim` 50 → 10 | 0,341 → **3,970** | | 0,223 → 0,097 | 0,208 → 0,024 | 0,328 → 0,308 |
| Tono · RLS_VFF | `decim` 20 → 50 | 0,077 → **0,094** | | 0,0192 → 0,0160 | 0,0176 → 0,0141 | 0,0292 → 0,0263 |
| Escalón · FFTPeak | ventana 512 → 2048 | 0,346 → 0,256 | 0,503 → 0,245 | 0,565 → 0,538 | 0,570 → 0,256 | 1,345 → 1,256 |
| Escalón · IpDFT | ventana 256 → 2048 | 0,986 → 0,690 | 1,433 → 0,525 | 1,555 → 0,306 | 1,492 → 0,097 | 2,100 → 0,690 |
| Escalón · RLS | `decim` 50 → 10 | 0,523 → **9,459** | 0,763 → **1,016** | 0,924 → 0,436 | 0,864 → 0,112 | 1,328 → 1,323 |
| Tono de 5 s · IpDFT | ventana 2048 → 4096 | 0,690 → 0,124 | | 0,690 → 0,124 | 0,690 → 0,124 | 0,690 → 0,124 |

En negrita, lo que empeora. Un tono sin evento no tiene `DYN_RMSE_HZ`.

- **Cambio de `RMSE_HZ`:** en el tono, media +0,543 Hz, mediana −0,005 Hz, máximo +3,63 Hz. En el escalón, media +2,85 Hz, mediana −0,090 Hz, máximo +8,94 Hz. `RLS` domina las dos medias.
- **Cambio de `DYN_RMSE_HZ` en el escalón, tres pares:** media −0,304 Hz, mediana −0,258 Hz, máximo +0,254 Hz (`RLS`).
- **Cambio del RMSE común:** en el tono, media −0,211 y mediana −0,073 Hz. En el escalón, media −0,588 y mediana −0,488 Hz. Ninguno empeora, pero ese tramo es el que v2 optimiza, así que era lo esperable.
- **Frente a `legacy-v1`** la pérdida de `IpDFT` en el escalón desaparece: v2 elige la misma ventana de 2048. También cambian `DynamicPhasor`, `FFTPeak` y `PI_GRU`, que ganaban sin medir, y `WLS` y `EchoState_Reservoir`, con el mismo error. `RLS` cambia en los dos casos y `RLS_VFF` en el tono. La [tabla completa](evidencia/selection345/ganadores.csv) tiene los valores.

### El coste en `RLS`

La rejilla de `RLS` y la de `RLS_VFF` declaran hasta 5000 muestras de latencia. El calentamiento pasa a 0,5 s, la mitad del registro, y en el escalón coincide con el evento. La sintonía no ve el arranque ni el tramo previo. `RMSE_HZ` se calcula desde 0,1 s y sí lo ve. El arranque lento de `RLS` se midió aparte en [#342](PUNTO342.md).

La política no cambia las métricas. Para que la sintonía y el informe cubran el mismo tramo hay que subir también `metrics.warm_up_s`, y usar registros más largos. **Con `RLS` y `RLS_VFF` en registros de 1 s no recomendamos v2.**

### Causa

Cada cambio se comparó con una alternativa: v1 con `metrics.warm_up_s` igual al calentamiento de v2. Da el mismo ganador y la misma puntuación en los nueve pares, sin diferencias en ningún candidato. Con la validez predeterminada, **todos los cambios vienen del calentamiento** y ninguno del límite de retención.

### Expectativas registradas

| | Resultado |
| --- | --- |
| E1. Una estimación congelada con `valid=False` se descarta | Se cumple |
| E2. `Goertzel` conserva todas las ventanas | Se cumple |
| E3. Nadie se descarta por llenar tarde la ventana | Se cumple |
| E4. `IpDFT` mejora en el escalón frente a v1 | Se cumple |
| E5. El límite de retención no cambia ganadores | Se cumple |
| E6. `RDFT` con `in-band-v1` sigue con soporte 1,000 | Se cumple: el hueco sigue abierto |
| E7. Cinco sustitutos siguen ganando en el tono | Se cumple: huecos abiertos |
| E8. `RLS` y `RLS_VFF` se puntúan solo tras el evento | Se cumple |

El empeoramiento de `RMSE_HZ` en `RLS` no estaba entre las expectativas.

### `quick_smoke_3x3`

`python -m scripts.selection345 recipe SALIDA.csv`, 5 semillas de sintonía y 30 ensayos. `ZeroCrossing` y `Baseline_Passthrough` no cambian. `FFTPeak`, media / mediana / máximo:

| Registro | v1 → v2 | `RMSE_HZ` v1 | `RMSE_HZ` v2 | `DYN_RMSE_HZ` v1 | `DYN_RMSE_HZ` v2 |
| --- | --- | --- | --- | --- | --- |
| Tono | 1024 → 2048 | 0,329 / 0,329 / 0,329 | 0,256 / 0,256 / 0,256 | | |
| Escalón | 512 → 512 | 0,345 / 0,345 / 0,345 | igual | 0,980 / 0,989 / 1,005 | igual |
| Rampa | 1024 → 2048 | 0,329 / 0,329 / 0,329 | 0,256 / 0,256 / 0,256 | 0,391 / 0,392 / 0,414 | 0,252 / 0,263 / 0,274 |

## Lo que v2 no detecta

Están fijados como limitaciones en `test_selection_bounded.py`. Los sustitutos son estimadores de prueba.

- **Valor congelado que se declara válido.** El límite solo actúa sobre muestras no válidas. Limitar también las válidas descartaría a un método exacto en un tono constante.
- **Refresco periódico.** Declarar válido el mismo valor antiguo cada 0,25 s basta para ganar en el tono.
- **`RDFT` con `in-band-v1`.** Las ocho combinaciones de #314 siguen con soporte 1,000. La retirada más larga dura 60 muestras (6 ms), muy por debajo de 0,25 s. `python -m scripts.selection345 held SALIDA.csv` revisa las 92.
- **Respuesta débil, NaN durante la prueba y banda muerta.** Son los huecos de #314.
- **Latencia mal declarada.** El calentamiento confía en `structural_latency_samples()`. Una ventana no declarada se descarta como en v1. Una exagerada acorta el tramo de todos los candidatos.
- **Eventos dentro del calentamiento.** No se puntúan.
- **Otras rutas.** `TuningRunner` y `OptunaTuner` no usan esta política.

## Las políticas anteriores no cambian

`python -m scripts.selection345 identity SALIDA.json` en `main` (`91e2018`) y en esta rama, y `same` para comparar: bits de la puntuación, etapa, tipo y mensaje de fallo, en un escalón de 0,3 s. Los 20 584 resultados son idénticos. La rama se comparó ya rebasada sobre `8e1bcf3`, así que la comparación incluye también lo que `main` cambió entre las dos revisiones.

**Por qué son 39 métodos y 20 584 resultados.** De los 40 registrados, `Baseline_Passthrough` no tiene rejilla ni candidatos. Las 39 rejillas suman 10 292 candidatos, y cada uno se ejecuta con las dos políticas: 2 × 10 292 = 20 584. Los 20 703 de #314 cuentan otra cosa, candidatos por caso con una política: 10 304 en el tono, 10 304 en el escalón y 95 en el tono de 5 s. La rejilla bajó de 10 304 a 10 292 porque #331 redujo `PI_GRU` de 16 a 4 candidatos. #314 también contaba 39 métodos con rejilla. Los 40 eran los de su comparación de informes.

Es un solo registro, más corto que los del estudio. En la integración continua, una prueba compara el primer y el último candidato de cada rejilla con una implementación independiente de las reglas anteriores.

## Comprobaciones

- `python scripts/mutants345.py` altera la regla de 16 formas. Las pruebas detectan las 16. En la primera pasada sobrevivió una, tomar la última ventana en lugar de la más larga, y se añadió el caso que faltaba.
- `ofb smoke --dynamic` añade a la tabla la media, la mediana y el máximo de `DYN_RMSE_HZ`, o `no value` sin evento. La tabla predeterminada es idéntica a la de `main`, y los archivos no cambian.

## Coste y límites

Tiempo de procesador de la rejilla completa con v2, 12 procesos y otras tareas en marcha: 15 774 s en el tono, 15 147 s en el escalón y 44 s en el tono de 5 s. No medimos v1 en las mismas condiciones, así que no damos una razón. En #314, v1 costó 14 621 s, 14 663 s y 39 s.

Siguen descartados, con v2, los candidatos sin medida (`DynamicPhasor` de orden 0, `FFTPeak` de 64, `PI_GRU`) y los que estiman fuera de banda: 601 de `UKF` en cada caso, y de `Adaptive_EKF`, `CKF` y `EKF_Freq` 28, 6 y 6 en el tono y 29, 6 y 8 en el escalón. Son las mismas cifras que con v1.

El calentamiento deja sin puntuar una mediana del 10 % del registro de 1 s y un máximo del 50 % (`RLS` y `RLS_VFF`). Un registro de 0,5 s ya no admite ventanas de más de 4000 muestras.

Todo es sintético y determinista, con una sola frecuencia de muestreo y una semilla de sintonía salvo en la receta. `PI_GRU` se ejecutó sin PyTorch, en modo sustituto, y termina sin resultado.

**Desviaciones.** La primera ejecución del estudio completo terminó con código 1 a los 32 minutos, sin mensaje ni tablas. No conocemos la causa. Se repitió por grupos de métodos (`--methods` y `merge`), con el mismo protocolo. El cambio de `RMSE_HZ` no figuraba en el resumen registrado y se añadió después de ver los resultados.

## Reproducción

```sh
python -m scripts.selection345 run CARPETA --jobs 12
python -m scripts.selection345 run docs/next/evidencia/selection345 --check --methods FFTPeak Goertzel IpDFT
python -m scripts.selection345 summary docs/next/evidencia/selection345
python scripts/mutants345.py
```

[Ganadores](evidencia/selection345/ganadores.csv) · [Descartes](evidencia/selection345/descartes.csv) · [Causas](evidencia/selection345/causas.csv) · [Tiempos](evidencia/selection345/tiempos.csv) · [Receta](evidencia/selection345/receta-3x3.csv) · [Retención](evidencia/selection345/retencion.csv) · [Identidad](evidencia/selection345/identidad.csv)
