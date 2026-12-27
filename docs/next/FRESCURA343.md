# Frescura nativa en IpDFT, FFTPeak y WLS y registro en la matriz · #343

`IpDFT`, `FFTPeak` y `WLS` declaran qué muestras traen una estimación nueva y de qué muestras depende. `ofb matrix run --freshness` guarda los estados y edades de [`output-freshness-v1`](FRESCURA278.md) junto a cada celda. Ninguna frecuencia, máscara ni puntuación cambia. Sin la opción, los cinco archivos de la matriz son idénticos byte a byte a los de `91e2018`. El corredor de publicación no usa el contrato.

De las 833 comprobaciones con expectativa, 828 se cumplen y **5 fallan**. Todas las que fallan son de `WLS` con un tono de 100 Hz: declara actualizaciones con un valor de 71 a 73 Hz ([detalle](#la-expectativa-que-falla)). Las auditorías no encontraron ninguna declaración que contradiga la dependencia real de la salida.

```python
from openfreqbench.adapters.freshness import collect_stream, native_declaration
from openfreqbench.estimators.registry import EstimatorRegistry

m = EstimatorRegistry.build("IpDFT")
run = collect_stream(m, voltage, times_s, lambda: native_declaration(m))
m.freshness  # lo que declara la última salida
```

```sh
ofb matrix run --method IpDFT --method WLS --scenario G1_E2_Gaussian_Noise --freshness -o carpeta
```

## Orden del registro

El [protocolo](protocols/freshness343.json) se subió solo, en el commit `9ff1aef87553b6d8b1b04e1f86fd4b4fee26c4c6`, recibido por GitHub el 27 de diciembre de 2026 a las 04:24:32 UTC. El código y los resultados son posteriores. El protocolo abrevia mal la revisión de referencia: escribe `91e20189` y la correcta es `91e2018f2e57dc62d5c6fbf7b7869e1d3dad9d9f`. No se ha editado.

La primera ejecución está en [`registrado`](evidencia/freshness343/registrado/). Después se corrigió el recuento de mutaciones: el tono de 100 Hz constaba como prueba que las detecta en `WLS`, aunque también falla con la declaración intacta. Solo cambian tres filas de N9, que siguen cumpliéndose sin ese tono. Las tablas actuales están en [`revisado`](evidencia/freshness343/revisado/).

## Qué se declara

| Evento | Cuándo | Estado resultante |
| --- | --- | --- |
| `new` | La trama evaluada en esta muestra dio una estimación propia | `updated`, o `substitute` si no hay dato observado más reciente |
| `same` | Se repite el valor de esa trama | `retained`, o `substitute` si lo era |
| `default` | Aún no hay trama, o la trama no determina ninguna frecuencia | `substitute` sin tiempo físico |
| `withdrawn` | `in-band-v1` rechaza una estimación propia | `invalid` |

Una trama no determina ninguna frecuencia si devuelve los 60 Hz de reserva, si su soporte es constante o contiene un valor no finito, si el espectro es nulo o si el máximo de `WLS` está en un borde de la banda.

**La muestra que completa una trama de `IpDFT` o `FFTPeak` no influye en su valor.** `np.hanning` vale exactamente cero en los dos extremos. Por eso declaran un retardo de una muestra y un soporte de `window_size - 2`. Declarar retardo cero sería falso, y la sonda de #278 lo contradice. `WLS` usa las `window_size` muestras sin retardo.

`FFTPeak` no evalúa una trama constante y conserva el valor anterior, así que en silencio consta como `retained` con `valid=False`. Una muestra no finita lo reinicia.

La opción `validity_policy` no altera qué se calcula. Con `in-band-v1`, un valor propio rechazado consta como `invalid`.

## Comprobación de las declaraciones

Se auditan 16 configuraciones, que cubren todas las políticas de interpolación, criterio y validez, además de otras ventanas y saltos. Cada una se prueba a 50 y 60 Hz.

| Auditoría | Qué contradice |
| --- | --- |
| Dato más reciente | Un escalón desde la muestra declarada debe cambiar la salida, y desde la siguiente no |
| Soporte | Cambiar por ruido todo lo que queda fuera del soporte debe conservar el valor bit a bit |
| Sonda de #278 | El menor retardo observado debe ser el declarado |
| NaN | Un NaN en cualquier punto de la trama impide que sea una actualización, y las actualizaciones vuelven |
| Reinicio | Tras `reset()`, salidas y eventos deben ser los de una instancia nueva |

Las 160 filas se cumplen. Las mutaciones se aplicaron a la configuración predeterminada:

| Mutación | IpDFT | FFTPeak | WLS |
| --- | --- | --- | --- |
| Toda salida es nueva | dato, soporte, sonda, NaN, silencio, constante | las mismas | las mismas |
| Retardo cero | dato, sonda | dato, sonda | no aplica |
| Reserva o NaN como dato nuevo, con soporte de una muestra | soporte, NaN, silencio, constante | soporte | soporte, NaN, silencio, constante |
| El reinicio no borra la declaración | reinicio | NaN, reinicio | reinicio |

En `FFTPeak` la tercera solo se detecta por el soporte de una muestra. Una prueba añadida después comprueba que sus 60 Hz de reserva, con un tono de 100 Hz, no constan como actualización.

### La expectativa que falla

N6 suponía que un tono de 100 Hz llevaría el máximo de `WLS` al borde de la banda. No es así con ventanas de 512 muestras. El criterio tiene un lóbulo lateral dentro de la banda, y el método devuelve de 71,1 a 73,0 Hz con `valid=True`, también con `in-band-v1`. Son 14 actualizaciones con salto de 256 y 55 con salto de 64. `FFTPeak` con ventana de 1024 hace lo mismo a 72,66 Hz con sus políticas predeterminadas.

En un análisis posterior al registro, las auditorías de dato y de soporte se cumplen en esas salidas. La declaración es cierta en lo que afirma, que el valor depende de esas muestras. **`updated` no significa que se haya medido la frecuencia del tono.** No se ha cambiado la regla para que la expectativa se cumpla.

### Tonos fuera de la banda, análisis posterior

La revisión del cambio señaló que el límite también afecta a `FFTPeak` con su configuración predeterminada. Lo confirma una [tabla posterior al registro](evidencia/freshness343/posthoc/posthoc-343-tones.csv), con nueve tonos de 10 a 300 Hz sin ruido, un segundo y una sola fase. Se da el mínimo y el máximo de las salidas `updated`, en Hz. Donde hay valores, todas las tramas son actualizaciones. Un guion indica que no hay ninguna.

| Tono, Hz | IpDFT | FFTPeak | WLS, también con `in-band-v1` |
| ---: | ---: | ---: | ---: |
| 10 | 41,8 a 42,0 | 70,3 a 71,1 | — |
| 20 | 40,9 a 41,0 | 68,5 | 47,9 a 48,0 |
| 30 | — | 74,4 a 74,9 | — |
| 90 | — | — | — |
| 100 | — | — | 71,2 a 73,0 |
| 120 | — | 67,7 | 70,7 a 73,4 |
| 150 | — | **59,97 a 60,29** | — |
| 200 | — | 46,4 a 49,2 | 70,6 a 76,0 |
| 300 | — | — | 71,5 a 77,5 |

- **Un tono de 150 Hz parece una lectura normal de 60 Hz en `FFTPeak`.** Sus 38 tramas son `updated` y `valid=True`.
- **`in-band-v1` retira todos estos casos en `IpDFT` y `FFTPeak`, y ninguno en `WLS`.** La interpolación `hann-three-point-v1` tampoco da actualizaciones con estos tonos.
- **Un guion no indica una máscara correcta.** Con la política heredada, esas tramas entregan un valor de reserva o de borde con `valid=True`.

## Qué revela en los casos de #278

Políticas predeterminadas, seis registros por celda (dos nominales y tres semillas). Se da un valor si coinciden, o media / mediana / máximo. La [tabla completa](evidencia/freshness343/revisado/freshness-343-streaming.csv) tiene 384 filas. No es una comparación de exactitud entre métodos.

| Caso | Método | Actualizaciones | Disponibilidad histórica | Edad máxima, ms |
| --- | --- | ---: | ---: | ---: |
| Intacto | IpDFT | 18 | 0,898 | 51,2 |
| | FFTPeak | 38 | 0,949 | 25,6 |
| | WLS | 38 | 0,949 | 25,5 |
| Ráfagas con NaN | IpDFT | 10 | 0,898 | 51,2 |
| | FFTPeak | 28 | 0,671 | 25,6 |
| | WLS | 27 | 0,949 | 25,5 |
| Canal muerto desde 0,5 s | IpDFT | 9 | 0,898 | 114,3 |
| | FFTPeak | 19 | 0,512 | 191,7 / 37,5 / 500 |
| | WLS | 19 | 0,949 | 54,6 / 63,1 / 63,1 |

- **La máscara histórica no distingue estos fallos en `IpDFT` y `WLS`.** Con la política heredada, su disponibilidad es la misma con la señal intacta, con NaN y con el canal muerto. Las actualizaciones sí cambian. Tras la pérdida del canal hay una como máximo.
- **Una edad máxima corta no indica un canal vivo.** Cuando la ventana queda constante, `IpDFT` y `WLS` pasan a `default`, que no tiene tiempo físico. La edad deja de crecer porque deja de existir. Hay que leerla con su soporte: en `IpDFT`, 5120 muestras de 10 000 frente a 8977 con la señal intacta.
- **`WLS` con salto mayor que la ventana** marca `valid=True` antes de su primera búsqueda. Son 256 muestras con ventana de 256 y salto de 512, y constan como `substitute`.

## Registro en la matriz

La opción añade `"freshness": "output-freshness-v1"` al plan y 15 columnas por celda: tipo de declaración, código de rechazo, muestras en cada estado, primera actualización, retención más larga, edades con su soporte y huellas de estados y tiempos. Se obtienen de la misma ejecución que se puntúa. No se guardan veredictos, porque los presupuestos siguen siendo provisionales.

- **Identidad.** Un plan con la opción tiene otra identidad y no comparte puntos de reanudación con el plan sin ella. La verificación rechaza las columnas si el plan no las pide, y al revés. Las versiones anteriores rechazan un plan con la opción.
- **Declaraciones disponibles.** `native` para los tres métodos y `adapter` para `ZeroCrossing` y `Goertzel`, con los riesgos descritos en [#278](FRESCURA278.md#declaraciones-disponibles). Los demás constan como `none`, con frescura desconocida. `RDFT` también, porque la matriz usa su política `legacy-v1`.
- **Esquemas.** El plan y el manifiesto conservan los nombres `ofb-matrix-plan-v1` y `ofb-matrix-v1`. Solo la clave `freshness` del plan distingue una ejecución con la opción.
- **`freshness_retained` incluye muestras que el método marca como no válidas.** En silencio, `FFTPeak` consta como `retained` con `valid=False` con ambas políticas de validez, mientras que `IpDFT` y `WLS` constan como `substitute`.
- **Rechazos.** Si una traza incumple el contrato, la celda conserva su puntuación y guarda el código en `freshness_rejection`.

## Coste de declarar

La declaración se calcula siempre, aunque nadie la lea, y **entra en las mediciones de latencia de estos tres métodos**. Es pequeña, pero no es cero. Microsegundos en una máquina Windows con otros procesos activos, 15 repeticiones, mínimo / mediana / máximo:

| Medida | µs |
| --- | ---: |
| `hold()`, una vez por muestra | 0,107 / 0,153 / 0,298 |
| `frame()` con 512 muestras, una vez por trama | 31,8 / 37,6 / 49,9 |
| `frame()` con 1024 muestras, una vez por trama | 35,6 / 45,9 / 133,9 |
| `IpDFT.update()` por muestra, con declaración | 0,987 / 1,297 / 1,682 |
| Diferencia pareada por muestra, `IpDFT` | −0,230 / 0,145 / 0,614 |
| Diferencia pareada por muestra, `FFTPeak` | −1,649 / 0,033 / 1,096 |
| Diferencia pareada por muestra, `WLS` | −1,986 / 0,177 / 2,268 |

Con las medianas de las partes, el coste amortizado es de 0,2 a 0,3 µs por muestra. La medida de extremo a extremo no lo separa del ruido, porque las diferencias pareadas cruzan el cero. Los tiempos publicados antes de este cambio no lo incluyen. `python -m scripts.posthoc343 --cost` repite la medición.

## Límites

- **Los relojes de la matriz son los de las muestras entregadas.** El corredor rechaza tensiones no finitas y no recibe una máscara de observación. Si un escenario contiene muestras repetidas o reparadas, constarán como observadas.
- **Dependencia no es exactitud.** Un lóbulo lateral, un transitorio o una ventana casi toda reparada pueden ser `updated`. La fracción reparada de la ventana queda para una posible v2.
- **La edad no incluye el retardo de grupo.** El peso de Hann en las muestras próximas al extremo es casi nulo, así que la información de la trama es más antigua que su `physical_s`.
- **La prueba de entrada constante es exacta.** Sin reloj de origen, un canal muerto con ruido parece vivo.
- **Un máximo real de `WLS` a menos de 10⁻⁴ Hz de 40 u 80 Hz** consta como `default`.
- **`freshness` no tiene significado después de `run()`**, que no tiene reloj de entrega. `IpDFT` recorre `update()` y deja el evento de la última muestra. `FFTPeak` y `WLS` calculan por tramas y dejan `default`.
- **Alcance.** Señales sintéticas, 10 kHz, un nivel de ruido, tres semillas y pérdidas en posiciones fijas. Las auditorías usan la semilla 1. `--check` se ha ejecutado solo en Windows.

El esquema v1 y las tablas de #278 no cambian. `scripts/freshness278.py` copia ahora un módulo más al comparar con una revisión antigua, porque `Declared` se ha movido a `estimators/common/freshness.py`.

## Reproducción

```sh
python -m scripts.freshness343 --check docs/next/evidencia/freshness343/revisado
python -m scripts.posthoc343 --check docs/next/evidencia/freshness343/posthoc
python -m scripts.identity343 --against 91e2018f2e57dc62d5c6fbf7b7869e1d3dad9d9f
python -m pytest tests/test_freshness343.py
```

`--against` necesita el historial de Git. Compara `update()`, la máscara y `run()` de los 40 métodos registrados, `update()` y la máscara de las 16 configuraciones y los cinco archivos de una matriz de 40 métodos, un escenario y dos semillas.
