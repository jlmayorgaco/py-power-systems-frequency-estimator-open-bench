# Selección de candidatos en `ofb smoke` · #314

> **Lectura histórica.** Esta página conserva las tablas anteriores a #332. Sus columnas de RMSE dinámico incluían el arranque, incluso sin evento. La opción `--historical-windows` reconstruye esas columnas desde las trazas solo para verificar las tablas guardadas. Los informes nuevos excluyen el arranque. En un tono sin evento la métrica dinámica queda sin valor. Para reproducir la rejilla y todos los resultados originales, incluida la arquitectura de PI_GRU, se necesita la revisión `2a195e6`.

La sintonía ordena los candidatos por RMSE sobre todo el registro, midan o no. En un tono nominal, un candidato que devuelve la frecuencia nominal obtiene 0,0 y gana ([#308](SMOKE308.md)). La política opcional `measured-support-v1` descarta a los dos candidatos que ganaban así, `FFTPeak` de 64 muestras y `DynamicPhasor` de orden 0. No impide todas las sustituciones ([huecos](#lo-que-no-detecta)). El valor predeterminado `legacy-v1` conserva la selección anterior.

```yaml
benchmark:
  selection_policy: measured-support-v1
```

**La política también tiene un coste.** Descarta ventanas largas que sí miden cuando el registro es corto. En `IpDFT` el nuevo ganador es peor que el anterior ([detalle](#ventanas-largas)).

## Regla

El [protocolo](protocols/selection314.json) fijó la regla, las tres constantes, los casos y los efectos esperados en un commit propio, antes de ejecutar ningún candidato con ella. Las constantes no han cambiado.

**Ese orden no se puede comprobar desde GitHub.** Los dos commits llegaron en el mismo envío, y al rebasar la rama el del protocolo recibió una fecha de confirmación 15 s anterior a la del código. Solo lo respalda el registro local de Git: el commit original `e46082d`, del 25 de diciembre de 2026 a las 08:47:59 (UTC−5), contiene el mismo archivo.

1. **Soporte.** Cada candidato se ejecuta muestra a muestra con `update()`, con la `validity_policy` configurada. Una muestra tiene soporte si es válida y finita, o si repite bit a bit el valor de una muestra anterior con soporte.
2. **Cobertura.** Tras el calentamiento debe tener soporte al menos el 95 % de las muestras, en cada semilla de sintonía. El límite es el de [#209](PANEL209.md). Si no, es un ensayo fallido con etapa `support`.
3. **Prueba de respuesta.** En la primera semilla se repite el registro leído en el instante 0,95 t, lo que baja un 5 % todas sus frecuencias (60 Hz pasa a 57 Hz). Si ninguna muestra con soporte cambia más de 10⁻⁹ Hz, el candidato falla con etapa `probe`.
4. **Puntuación.** RMSE sobre las muestras con soporte.

Los fallos usan los registros de #303. Si no queda ningún candidato, el par termina en `no_result`. El informe pasa al [esquema 2.2](../result_schema.md) y nombra la política.

**Hacen falta los dos criterios.** `FFTPeak` con ventana de 64 ya se declara no válido, y lo detecta la cobertura. `DynamicPhasor` de orden 0 se declara válido con cobertura completa, y solo lo detecta la prueba de respuesta.

**Los valores retenidos cuentan.** `Goertzel` marca como válida solo la última muestra de cada bloque. Exigir `valid=True` en todas lo descartaría con cualquier ventana. Un valor retenido se puntúa con su error, lo que penaliza la retención cuando la frecuencia cambia. **En un tono constante no la penaliza**, y la regla no limita cuánto puede durar. El protocolo afirma que retener no da ventaja. Esa afirmación es falsa en ese caso.

## Resultados

`python -m scripts.selection314 run CARPETA`: rejilla completa, una semilla, configuración predeterminada, 10 kHz y calentamiento de 0,1 s. Son registros sintéticos deterministas, uno por caso. De los 40 métodos, 39 tienen rejilla. `Baseline_Passthrough` no la tiene y no cambia.

| Caso | Igual | Cambia de parámetros | Sin resultado |
| --- | ---: | ---: | ---: |
| Tono de 60 Hz, 1 s | 31 | 7 | 1 |
| Escalón de 60 a 61 Hz, 1 s | 36 | 2 | 1 |
| Tono de 60 Hz, 5 s, los seis métodos de #308 | 2 | 4 | |

Cambios en los registros de 1 s. Los RMSE de sintonía de las dos políticas usan muestras distintas y no son comparables entre sí.

| Caso · método | `legacy-v1` | RMSE, Hz | `measured-support-v1` | RMSE, Hz |
| --- | --- | ---: | --- | ---: |
| Tono · DynamicPhasor | ventana 128, **orden 0** | 0 | ventana 1024, orden 1 | 0 |
| Tono · FFTPeak | **ventana 64** | 0 | ventana 1024 | 0,3286 |
| Tono · PI_GRU | **ventana 100, sustituto** | 0 | `no_result` | |
| Tono · Goertzel | ventana 2048 | 0,00158 | ventana 1024 | 0,00684 |
| Tono · IpDFT | ventana 4096 | 0,1002 | ventana 256 | 0,9752 |
| Tono · RLS | `win_smooth=50` | 0,3268 | `win_smooth=5` | 0,3503 |
| Tono · WLS | salto 64 | 0,1013 | salto 512 | 0,1014 |
| Tono · EchoState_Reservoir | ventana 1024, salto 256 | 0,000562 | ventana 512, salto 128 | 0,000563 |
| Escalón · FFTPeak | ventana 2048 | 0,5059 | ventana 512 | 0,5442 |
| Escalón · IpDFT | ventana 2048 | 0,4121 | ventana 256 | 1,3852 |
| Escalón · PI_GRU | **ventana 100, sustituto** | 0,7454 | `no_result` | |

- En negrita, los ganadores que no medían. `PI_GRU` se ejecutó sin PyTorch, en modo sustituto. No lo habíamos previsto en el protocolo.
- `DynamicPhasor` de orden 1 mide y acierta exactamente en este tono. La política no lo descarta por ser exacto.
- En `WLS` y `EchoState_Reservoir` no falla ningún candidato. El orden cambia porque ya no se puntúa la frecuencia nominal que entregan mientras se llena la ventana.
- Varios métodos empatan cerca de 10⁻¹⁴ Hz en el tono. Ahí el ganador depende del redondeo y puede variar entre plataformas.

### Candidatos descartados

`python -m scripts.selection314 explain docs/next/evidencia`. Cifras para el tono y el escalón de 1 s.

| Causa | Métodos (tono / escalón) | ¿Responde a la entrada? |
| --- | --- | --- |
| Sin medida, `probe` | DynamicPhasor 4 / 4 | no |
| Sin medida, `support` | FFTPeak 1 / 1, PI_GRU 16 / 16 | no |
| Arranque de 2000 muestras o más | RLS_VFF 90 / 90, RLS 12 / 12, Hilbert_IF 5 / 5, IpDFT 2 / 2, FFTPeak 1 / 1, Goertzel 1 / 1 | sí |
| Estimación fuera de 40 a 80 Hz | UKF 601 / 601, Adaptive_EKF 28 / 29, EKF_Freq 6 / 8, CKF 6 / 6 | sí |

Los del último grupo tienen un RMSE `legacy-v1` superior a 10 Hz y ninguno habría ganado.

### Ventanas largas

Con 1 s de registro y 0,1 s de calentamiento falla todo candidato que tarda más de 0,145 s en dar su primera medida. Con 5 s, el límite es 0,345 s. El protocolo lo preveía para las ventanas de 2048 y 4096 muestras. No mencionaba que afecta también a `RLS`, `RLS_VFF` e `Hilbert_IF`.

Estos candidatos miden, y algunos superaban al nuevo ganador en la puntuación `legacy-v1`: dos de `IpDFT` en cada caso, uno de `FFTPeak` en cada caso, y uno de `Goertzel` y otro de `RLS` en el tono. Parte de esa ventaja era ficticia: `FFTPeak` con 2048 muestras entrega la nominal en el 11,6 % del tramo puntuado. En `IpDFT` la pérdida es real. En el escalón, el `DYN_RMSE_HZ` del ensayo posterior sube de 0,554 a 1,383 Hz.

Para admitir ventanas largas hay que aumentar `metrics.warm_up_s`. Así todos los candidatos se puntúan sobre casi el mismo tramo.

### `quick_smoke_3x3`

`python -m scripts.selection314 recipe SALIDA.csv`, con las 5 semillas de sintonía y los 30 ensayos de la receta. `ZeroCrossing` y `Baseline_Passthrough` no cambian.

| FFTPeak | `legacy-v1` | `RMSE_HZ` | `DYN_RMSE_HZ` | `measured-support-v1` | `RMSE_HZ` | `DYN_RMSE_HZ` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tono | 64 | 0 | 0 | 1024 | 0,3286 | 0,3286 |
| Escalón | 512 | 0,3449 | 0,9466 | 512 | 0,3449 | 0,9466 |
| Rampa | 2048 | 0,2559 | 0,2527 | 1024 | 0,3285 | 0,3880 |

En la rampa el resultado empeora: la ventana de 2048 queda justo por debajo del 95 % de cobertura.

## Coste

Tiempo de procesador de la rejilla completa, sumado sobre los métodos, con 18 procesos en paralelo y otras tareas en marcha. Es orientativo.

| Caso | `legacy-v1` | `measured-support-v1` | Razón |
| --- | ---: | ---: | ---: |
| Tono, 1 s | 7562 s | 14 621 s | 1,93 |
| Escalón, 1 s | 7576 s | 14 663 s | 1,94 |
| Tono, 5 s, seis métodos | 7 s | 39 s | 5,27 |

UKF supone la mayor parte de los dos primeros. Los métodos con `run()` por bloques pagan más, porque ahora se ejecutan muestra a muestra. La prueba de respuesta se hace una sola vez, así que con más semillas su peso relativo baja.

## `legacy-v1` no cambia

Comparado con `origin/main`. El protocolo cita `c94145e`. Esa rama se reescribió después sin cambiar el contenido, y el mismo árbol es ahora `8b23bd3`. Los cambios posteriores de `main` hasta `13c04c6` no tocan estimadores, escenarios, métricas ni corredores.

- `python -m scripts.selection314 legacy SALIDA.json` en cada revisión: puntuación completa, etapa, tipo y mensaje de fallo de los 20 703 candidatos de los tres casos. Los dos archivos son idénticos byte a byte.
- `python scripts/smoke308.py record` en cada revisión y `compare`: parámetros, puntuación, fallos, huella de cada traza y métricas sin tiempos, en un tono de 0,3 s y en `UnbalancedSag`. Idénticos en los 40 métodos.
- Sin la política, los informes conservan sus claves y su versión de esquema. Lo comprueba una prueba.

## Lo que no detecta

Los casos de respuesta débil, estimación congelada, NaN y banda muerta usan estimadores de prueba y están fijados en `test_selection_policy.py`. No hemos encontrado un método registrado que gane por ellos.

- **Respuesta débil.** Basta un cambio mayor que 10⁻⁹ Hz en una muestra. Un estimador que devuelve 60 Hz más una millonésima parte de la tensión pasa y gana. Un umbral mayor exigiría decidir cuánta sensibilidad es suficiente.
- **Sustitución parcial.** `Goertzel` devuelve la nominal con `valid=True` cuando un bloque no da estimación en banda. La política confía en ese indicador. `validity_policy: in-band-v1` retira esas muestras en `IpDFT`, `FFTPeak` y `WLS`, pero la retención las recupera en `RDFT` (punto siguiente).
- **Validez retirada en `RDFT`.** Con `in-band-v1`, `RDFT` sigue entregando su último valor mientras lo declara no válido. La regla lo cuenta como retenido y anula la retirada ([tabla](#rdft-con-in-band-v1)).
- **Estimación congelada.** Un estimador que mide una vez, redondea el resultado y lo repite con `valid=False` obtiene cobertura 1 y RMSE 0 en el tono nominal, y gana a uno que mide siempre. En el escalón pierde.
- **NaN durante la prueba de respuesta.** Cuenta como un cambio. Un estimador que devuelve 60 Hz cerca de la nominal y NaN lejos de ella pasa y gana en el tono.
- **Banda muerta.** Un estimador que devuelve la nominal salvo que mida una desviación mayor de 2 Hz también pasa y gana, porque la prueba desplaza el tono 3 Hz.
- **Métodos que siempre se declaran válidos.** La cobertura no aporta nada y solo queda la prueba de respuesta.
- **Entradas sin tono.** El ruido también cambia al modificar la escala de tiempo, y un candidato que solo sigue ruido pasa. Con una tensión constante ocurre lo contrario: la señal no cambia y se descartan todos. Hay una prueba de cada caso.
- **Tono cerca de 40 Hz.** Por debajo de 42,1 Hz la prueba lo saca de la banda. No se ha ensayado.
- **Exactitud.** La política comprueba que hay medida, no que sea buena.
- **Los ensayos posteriores a la sintonía.** Siguen usando `run()`, que incluye la nominal durante el arranque.
- **Otras rutas.** `TuningRunner` y `OptunaTuner` no usan esta política.

### `RDFT` con `in-band-v1`

`python -m scripts.selection314 held` compara la fracción de muestras válidas con la de muestras con soporte tras el calentamiento. Revisa los cuatro métodos de #304, las ventanas de sus rejillas más 64 y 128, y cuatro registros predeterminados: 92 combinaciones. Solo difieren estas ocho, todas de `RDFT`:

| Registro | Ventana | Válidas | Con soporte |
| --- | ---: | ---: | ---: |
| Tono de 60 Hz | 64 | 0,240 | 1,000 |
| Tono de 50 Hz | 64 | 0,180 | 1,000 |
| Tono de 50 Hz | 128 | 0,600 | 1,000 |
| Tono de 50 Hz | 256 | 0,600 | 1,000 |
| Escalón de 60 a 55 Hz | 64 | 0,213 | 1,000 |
| Escalón de 60 a 55 Hz | 128 | 0,879 | 1,000 |
| Escalón de 60 a 55 Hz | 256 | 0,880 | 1,000 |
| `IBR_Nightmare` | 64 | 0,210 | 1,000 |

En los casos del estudio, con la validez predeterminada, `RDFT` elige la ventana de 1024, que no aparece en la tabla.

### `RMSE_HZ` solo cubre el tramo previo al evento

`python -m scripts.selection314 window` recupera las muestras que puntúa la métrica:

| Registro | Muestras | Evento en | Muestras en `RMSE_HZ` | Posteriores al evento |
| --- | ---: | ---: | ---: | ---: |
| Escalón, 1 s | 10 000 | 5000 | 1500 | 0 % |
| Escalón de la receta, 2 s | 20 000 | 10 000 | 6500 | 0 % |
| Rampa de la receta, 2 s | 20 000 | 5001 | 1500 | 0 % |

Por eso `Baseline_Passthrough` obtiene `RMSE_HZ` 0 en el escalón y la rampa de la receta. Su `DYN_RMSE_HZ` es 4,31 y 1,52 Hz. La política actúa en la sintonía y no cambia esta métrica. En registros con evento hay que leer también `DYN_RMSE_HZ`.

## Decisiones abiertas para el mantenedor

1. **¿Se acepta la regla de retención con los huecos descritos?** La alternativa es limitar la duración de la retención. Según el protocolo, eso exige un nombre de política nuevo. No lo hemos cambiado aquí.
2. **¿Debe ser la política predeterminada en una versión futura?** No lo recomendamos todavía con el calentamiento de 0,1 s: evita los falsos ganadores, pero empeora `IpDFT` y `FFTPeak` en registros cortos. Cambiaría resultados publicados y duplicaría el tiempo de sintonía.
3. **¿Debe el calentamiento cubrir la ventana más larga de la rejilla?** Resolvería el empeoramiento del punto 2, con registros más largos.
4. **¿Debe `ofb smoke` mostrar `DYN_RMSE_HZ`** junto a `RMSE_HZ` en los registros con evento?
5. **¿Deben publicarse los protocolos antes de medir?** Subir el commit antes de ejecutar nada permitiría comprobar el orden desde fuera.

## Reproducción

```sh
python -m scripts.selection314 run CARPETA --jobs 18
python -m scripts.selection314 run docs/next/evidencia --check --historical-windows --methods FFTPeak Goertzel IpDFT
python -m pytest tests/unit/tuning/test_selection_policy.py
```

[Resumen](evidencia/seleccion-314.csv) · [Descartes](evidencia/seleccion-314-descartes.csv) · [Tiempos](evidencia/seleccion-314-tiempos.csv) · [Receta 3x3](evidencia/seleccion-314-3x3.csv). La carpeta debe existir. La integración continua repite los tres métodos de la segunda orden. En el resumen, `nominal_share` es la fracción del tramo puntuado en la que `run()` entrega exactamente 60 Hz. En el tono de 60 Hz también incluye las estimaciones exactas.

Hay una sola frecuencia de muestreo, una sola fase inicial y ningún registro real. Una revisión independiente pidió las correcciones sobre la retención, el orden del registro y los huecos, y se aplicaron antes de integrar el cambio (#317). Los cambios posteriores a esa revisión no se volvieron a revisar.
