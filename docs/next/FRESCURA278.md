# Actualización, retención y edad del dato · #278

Una frecuencia finita puede ser una medida nueva, una antigua o un valor por defecto. El contrato opcional `output-freshness-v1` lo declara junto a dos relojes, el del dato y el de la entrega. No cambia ningún estimador, máscara histórica, puntuación, corredor ni evidencia anterior.

El protocolo registra 12 expectativas, E1 a E12, y todas se cumplieron. La [tabla de comprobaciones](evidencia/freshness278/revisado/freshness-278-checks.csv) tiene 193 filas, porque cada expectativa se repite por método, nominal y semilla. E11, la identidad de los 40 métodos, no está en ella y solo la comprueba `--identity`. Casi todas las filas verifican el propio contrato sobre señales sintéticas y [muchas no pueden detectar una declaración errónea](#qué-no-demuestran-las-filas). No validan un método ni ordenan los métodos entre sí.

**La revisión encontró dos defectos que las expectativas no detectaron.** Están corregidos y cambian cinco filas. La ejecución registrada se conserva ([cambios](#cambios-tras-la-revisión)).

```python
from openfreqbench.adapters.freshness import collect_stream, zero_crossing_declaration
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.metrics import freshness

z = EstimatorRegistry.build("ZeroCrossing", config={"fs": 10_000.0})
run = collect_stream(z, voltage, times_s, lambda: zero_crossing_declaration(z))
freshness.describe(run.trace)      # salidas en cada estado
freshness.age_summary(run.trace)   # edades, con su propio soporte
run.historical_valid               # la máscara de siempre
```

Sin el cuarto argumento, cualquier estimador se recoge con frescura desconocida.

## Orden del registro

El [protocolo](protocols/freshness278.json) se subió solo, en el commit `89df6465a592f42a7ea30cf8721e0777db18b492`, recibido por GitHub el 25 de diciembre de 2026 a las 17:40:39 UTC. El código y los resultados son posteriores. GitHub acredita el orden de los envíos, no la ausencia de ensayos previos. Declaramos que no los hubo.

Antes del primer envío de resultados, el estudio se repitió para cambiar el formato de la columna `observed` en las filas E4, que mostraba el tipo de NumPy. Declaramos que las otras dos tablas no cambiaron. No se puede comprobar, porque las tablas de la primera ejecución nunca se subieron. No se modificó ninguna expectativa, presupuesto, caso ni semilla.

## Contrato

| Estado | Significado | `physical_s` |
| --- | --- | --- |
| `updated` | Calculado ahora con una muestra observada más reciente que la de cualquier actualización anterior | Obligatorio |
| `retained` | La última actualización del segmento, repetida con el mismo valor y el mismo tiempo físico | Obligatorio |
| `substitute` | Valor finito sin observación nueva que lo respalde: el valor por defecto o un cálculo sobre muestras reparadas | Ausente en el primer caso, última muestra observada en el segundo |
| `invalid` | El método retira el valor | Ausente |
| `unknown` | Valor heredado sin declaración | Ausente |

`physical_s` es el instante de la muestra observada más reciente de la que depende el valor. `emission_s` es el instante de la muestra que se entregó a `update()`. No se mide, supone ni añade latencia de proceso o de equipo. `reset` marca la primera salida tras un reinicio explícito, que no reinicia los relojes.

El validador rechaza un dato posterior a su entrega, un reloj de entrega que no crece, un tiempo físico que retrocede, una actualización sin dato más reciente, una retención que no repite la última actualización y campos incoherentes. Cada rechazo tiene un código y una prueba con el mismo flujo sin el defecto. El constructor de la traza aplica las mismas reglas.

**Una muestra de entrada no finita nunca respalda una salida `updated`.** El recolector declara `substitute` un valor nuevo si alguna de las muestras de su soporte no es finita, y nunca usa el instante de esa muestra como tiempo físico. Es una regla añadida tras la revisión. El protocolo no la contiene. Por defecto el soporte es solo la muestra más reciente. `ZeroCrossing` declara el intervalo completo entre cruces.

Un escalar o un `EstimatorOutput` sin declaración solo puede ser `unknown`, o `invalid` si no es finito o lleva `valid=False`. El resultado de `run()` no tiene reloj de entrega. Se guarda en [otra tabla](evidencia/freshness278/revisado/freshness-278-offline.csv), y pedirle una edad o una retención produce un error.

### Declaraciones disponibles

| Método | Qué se lee | Riesgo |
| --- | --- | --- |
| `ZeroCrossing` | Su propiedad `decision` de [#253](CRUCES253.md) | El estimador acepta cruces falsos creados por una pérdida con NaN, al empezar y al terminar. El recolector los declara sustitutos. Con una reparación finita no puede reconocerlos: el intervalo puede abarcar muestras repetidas y constar como `updated` |
| `Goertzel` | `valid=True` señala un bloque nuevo y el valor se mantiene entre bloques | El código devuelve 60,0 Hz exactos cuando un bloque no da estimación. Una medida de 60,0 Hz exactos se declararía sustituta |
| `RDFT` | La máscara de `validity_policy: in-band-v1` | Con `legacy-v1` se rechaza, porque esa máscara no distingue la retención |

Las tres leen el estado o la salida del propio método, sin acceso a la referencia. La frecuencia entregada es la misma con y sin declaración, y el estudio se detiene si difiere.

`retained` describe el valor y no su validez. `Goertzel` y `RDFT` marcan sus retenciones con `valid=False`. Quien consuma la traza debe leer también `historical_valid`.

Si hay muestras perdidas o reparadas, quien llama debe pasar `source_s`, el instante de la última muestra observada. **Sin ese reloj, el contrato no puede saber que el canal está muerto.**

## Resultados

Rampa de −2 Hz/s a 40 dB, tres semillas, un segundo a 10 kHz. Cada celda da el menor y el mayor valor de las tres semillas, o uno solo si coinciden. Los datos son los posteriores a la revisión. La [tabla completa](evidencia/freshness278/revisado/freshness-278-streaming.csv) tiene 226 filas e indica el soporte de cada métrica.

### Canal muerto desde 0,5 s, reparado manteniendo la última muestra

Es el caso de [#282](ADQUISICION282.md).

| Método declarado | Disponibilidad histórica, 50 / 60 Hz | Actualizaciones, de 10 000 | Edad máxima, ms |
| --- | ---: | ---: | ---: |
| ZeroCrossing | 0,993 a 0,995 / 0,994 a 0,995 | 48 / 58 | 505 a 510 / 504 a 508 |
| Goertzel | 0,002 / 0,002 | 10 / 10 | 500 / 500 |
| RDFT | 0,480 a 0,489 / 0,488 a 0,493 | 4400 / 4500 | 500 / 500 |

Tras la pérdida, `ZeroCrossing` conserva una disponibilidad histórica de 1 sin una sola actualización. `Goertzel` declara una, la del bloque que contiene las últimas muestras reales, y `RDFT` ninguna. `IpDFT`, sin declaración, mantiene una disponibilidad de 0,898 en todo el registro, la misma que con la señal intacta, y su frescura consta como desconocida.

### Ráfagas de 20, 5 y 100 ms perdidas

| Método, reparación | Recuperación de estado, ms, 50 / 60 Hz | Huecos recuperados en tolerancia, de 3 | Edad máxima, ms |
| --- | ---: | ---: | ---: |
| ZeroCrossing, `hold` | 19,4 a 20,5 / 13,6 a 17,1 | 2 a 3 / 3 | 123 / 119 |
| Goertzel, `hold` | 40,7 / 40,7 | 0 a 2 / 0 | 117 / 117 |
| RDFT, `hold` | 2,5 a 2,9 / 1,6 a 2,2 | 0 a 1 / 0 | 103 / 102 |
| RDFT, NaN sin reinicio | ninguna | 0 a 1 / 0 a 1 | 600 / 600 |
| RDFT, NaN con reinicio tras cada hueco | 60 / 50 | 0 a 1 / 0 | 100 / 100 |

La tolerancia es de 0,1 Hz hasta el siguiente hueco. El tiempo de estado es el mayor de los tres huecos.

- **Volver a actualizar no equivale a recuperarse.** `RDFT` cumple el presupuesto de 100 ms con menos de 3 ms, porque la primera muestra nueva ya entra en su ventana. El resto de la ventana sigue lleno de muestras reparadas. A 60 Hz no vuelve a la tolerancia en ningún hueco. Con la configuración usada tampoco la cumple con la señal intacta, donde su RMSE es de 0,87 Hz.
- **La recuperación por error también engaña.** `RDFT` con NaN no vuelve a medir y aun así consta como recuperado en un hueco de algunas semillas, porque la referencia pasa cerca del valor congelado. Hay que leer juntas las dos medidas.
- **Los sustitutos no cuentan como retención.** En el canal muerto, `RDFT` cumple el presupuesto de retención sin haber retenido nada. Entrega cálculos sobre muestras repetidas. La edad sí lo refleja.

### Controles

- **Nominal constante.** Siempre `substitute` si se declara y siempre `unknown` si no, con disponibilidad histórica de 1. En un tono nominal su error es 0. El error no lo delata y el estado sí.
- **Declaración falsa.** Ese control, declarado como medida nueva, **pasa el contrato** con todas sus salidas `updated` y edad cero. El contrato comprueba coherencia, no veracidad. La sonda `first_response` altera la tensión desde una muestra y busca la primera salida que cambia. Aquí no cambia ninguna.
- **Retardo conocido.** Con 1, 20, 200 y 800 muestras, todas las actualizaciones tienen edad de 0,1, 2, 20 y 80 ms. La sonda devuelve los mismos retardos sin usar la declaración ni la referencia. Con 200 muestras declaradas como cero, la sonda contradice la declaración.
- **Cambio de cadencia.** De un informe cada 50 muestras a uno cada 400, las retenciones completas pasan de 4,9 a 39,9 ms.
- **Medida congelada.** Una actualización y una retención de 983 a 989 ms que el final del registro censura.

El error se calcula en el instante de entrega. Ninguna función desplaza la salida ni estima un retardo con la referencia. Una prueba comprueba que una lectura perfecta entregada con retardo conserva el error completo de la rampa.

## Cambios tras la revisión

Las tablas de la ejecución registrada están en [`registrado`](evidencia/freshness278/registrado/), sin cambios desde el commit `5f2981f`. Las que reproduce el código actual están en [`revisado`](evidencia/freshness278/revisado/). `--changes` enumera las diferencias.

- **Cruces falsos por NaN.** El filtro de `ZeroCrossing` da signo negativo a un NaN. Si la pérdida empieza en un semiciclo positivo aparece un cruce falso, el estimador lo acepta y la declaración lo daba por medida. Por ejemplo, 70,12 Hz a 50 Hz nominales con la semilla 3 y la muestra 6000, donde la referencia es 48,7 Hz. También ocurre al volver la señal. La prueba recorre las fases de un ciclo con y sin reloj de origen, y ya no admite ninguna actualización falsa.
- **Retención censurada en el límite.** Por redondeo, una retención interrumpida de 40 ms podía cumplir un presupuesto de 40 ms en lugar de constar como censurada. No cambia ninguna fila.
- **Otras correcciones.** El constructor de la traza valida y `retained` compara bits, de modo que −0,0 no equivale a 0,0. No cambian ninguna fila.

Cambian cinco filas de la tabla principal, todas de `burst_nan` con `ZeroCrossing`. Ninguna comprobación cambia.

| Nominal, semilla | Actualizaciones | RMSE de `updated`, Hz | RMSE de `retained`, Hz |
| --- | ---: | ---: | ---: |
| 50 Hz, 1 | 82 → 80 | 0,439 → 0,070 | 0,402 → 0,073 |
| 50 Hz, 2 | 82 → 81 | 0,470 → 0,073 | 0,437 → 0,087 |
| 50 Hz, 3 | 84 → 81 | 2,390 → 0,064 | 7,439 → 0,064 |
| 60 Hz, 1 | 100 → 97 | 1,650 → 0,074 | 1,503 → 0,092 |
| 60 Hz, 3 | 101 → 99 | 0,593 → 0,085 | 0,565 → 0,090 |

También cambian los recuentos de retenidos y sustitutos, el de retenciones completas y el error de los sustitutos. A 50 Hz, la recuperación máxima con la semilla 2 pasa de 17,0 a 20,0 ms y la retención máxima con la semilla 3, de 116,3 a 40,7 ms. Esta última baja porque el valor falso que seguía a la pérdida consta ahora como sustituto. No es una mejora del método, cuya salida es la misma.

## Qué no demuestran las filas

Al sustituir las declaraciones de los métodos registrados por «toda salida es nueva», 36 de las 37 filas de 50 Hz y semilla 1 se siguen cumpliendo. Solo falla la E8 de `RDFT` sin reinicio. La prueba lo comprueba.

- **E6, el recuento de actualizaciones de E7 y las edades de E4** se siguen de `source_s`, del retardo declarado y de la regla del recolector. Se cumplirían con casi cualquier declaración.
- **Las filas de los controles** (E1 a E3 y E5) comprueban estados que el propio control declara.
- **La sonda** detecta dependencia bit a bit. Un método que entregue 60 + 10⁻¹²·v obtiene retardo 0, igual que `RDFT`. No acredita una medida.

Las declaraciones se apoyan en la lectura del código y en las pruebas con señales concretas. Los cruces falsos pasaron las 193 filas.

## Límites

- **Lo heredado no se puede reconstruir.** Un escalar no dice si es nuevo, de qué muestra depende ni si es un valor por defecto. Su adquisición, retención, recuperación y edad constan como `unavailable`.
- **Los valores repetidos son solo un indicio.** `longest_repeated_run` nunca asigna un estado. En un tono limpio de 50 Hz, `ZeroCrossing` repite el mismo número durante 580,6 ms aunque declara una actualización cada 10 ms como máximo. A 60 Hz son 16,0 ms. Una frecuencia constante parece retenida. Al revés, un nominal que alterna 10⁻¹² Hz nunca se repite y parece vivo.
- **La edad no es el retardo del método.** Una ventana larga con la última muestra incluida tiene edad cero. El centro de la ventana, el retardo de grupo y la fracción de muestras reparadas no se declaran.
- **La sonda puede fallar.** Una salida saturada o retenida oculta la dependencia. Conviene repetirla en varias posiciones y quedarse con el menor retardo.
- **Retención censurada.** El veredicto `censored` aparece en registros intactos cuando el final interrumpe una retención corta, como en `ZeroCrossing`.
- **Soporte.** Las proporciones de edad dividen por todas las muestras previstas, arranque incluido. `RDFT` a 50 Hz incumple los tres presupuestos con la señal intacta solo por sus 600 muestras de arranque.
- **Plataforma.** Cuando una ventana solo contiene muestras repetidas, `RDFT` y `Goertzel` calculan sobre residuos de redondeo. Sus errores en `dead_hold` y `burst_hold`, y las repeticiones del tono limpio, pueden cambiar en otra plataforma. `--check` se ha ejecutado solo en Windows. Las pruebas comparan los demás casos con la tabla.
- **Reparación finita.** Tras `hold`, un valor puede ser `updated` aunque casi toda su ventana sea reparada. La regla de las muestras no finitas no lo cubre.
- **Alcance.** Una frecuencia de muestreo, un nivel de ruido, tres semillas y huecos en posiciones fijas. No hay registros reales. Falta la revisión independiente que exige #278.

## Quién usa el contrato

Solo `collect_stream`, `offline_result` y `scripts/freshness278.py`. Las rutas `ofb smoke`, `ofb run`, la matriz, los ensayos pareados, el panel, el informe de candidatos y las herramientas de publicación siguen con sus máscaras y su definición de disponibilidad. La política de selección de [#314](SELECCION314.md) sigue contando las repeticiones como soporte.

*Nota del 27 de diciembre de 2026.* Desde [#343](FRESCURA343.md), `IpDFT`, `FFTPeak` y `WLS` declaran su frescura y la matriz puede registrar el contrato con `--freshness`. Sin esa opción sigue como se describe aquí.

## Decisiones pendientes

1. **Presupuestos.** Los registrados son provisionales: 100 ms de adquisición, 40 ms de retención, 100 ms de recuperación, 20, 40 y 80 ms de edad, 0,1 Hz de tolerancia y 95 % de soporte.
2. **Declaración nativa.** Qué métodos deben declarar su frescura en la propia clase. `IpDFT`, `FFTPeak` y `WLS` calculan por saltos y no indican qué muestras traen una estimación nueva.
3. **Adopción.** Si la matriz y los corredores de publicación añaden estas columnas junto a la disponibilidad histórica. Haría falta que transmitieran la máscara de observación.
4. **Versión del esquema.** Recomendamos no congelar `output-freshness-v1` hasta aceptar las correcciones de la revisión. Falta decidir también si debe incorporar antes la fracción de ventana reparada y el centro de la ventana, que hoy faltan.
5. **Sustitutos largos.** Si deben contar en el presupuesto de retención.
6. **Veredicto sin edad.** El protocolo reserva `unavailable` para la frescura desconocida. El código lo devuelve también para la edad de un flujo declarado sin tiempo físico, como el nominal, y para uno con todas las salidas `invalid`. Podría ser `exceeded` o `censored`. No se ha cambiado.

## Reproducción

```sh
python -m scripts.freshness278 --output CARPETA
python -m scripts.freshness278 --check docs/next/evidencia/freshness278/revisado
python -m scripts.freshness278 --changes docs/next/evidencia/freshness278/registrado docs/next/evidencia/freshness278/revisado
python -m scripts.freshness278 --identity a1dfdfb2925d3db2dfb47a4a6d4329f2c9078bca
python -m pytest tests/test_freshness278.py
```

La carpeta debe existir y no contener las tablas. La orden `--identity` necesita el historial de Git. Comprueba que el recolector no altera las salidas ni las máscaras de los 40 métodos registrados. Después compara sus huellas con las del código de esa revisión, en `update()`, `valid` y `run()`, con su configuración predeterminada y dos tramos de 3000 muestras. Uno de ellos incluye dos huecos.
