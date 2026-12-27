# Errores de cola según la fase en el instante del evento (#342)

**En el `rls` de P03, la fase en el escalón y la covarianza acumulada fijan el tamaño de la cola. En el `RLS` por defecto la cola es un error de arranque que aparece sin evento: la fase inicial fija su tamaño, dado su arranque con retardos a cero.** Ese error supera 0,5 Hz durante 2,17 a 7,85 s, o 0,16 a 0,43 s si el registro empieza en un cruce por cero, y el calentamiento de 0,10 s de las métricas no lo excluye ([análisis posterior](#análisis-posterior-el-arranque-del-rls-por-defecto)). En los métodos de cruce por cero, el signo de la diferencia cambia con la fase como se esperaba, pero la hipótesis Z1 falla: en −15° la diferencia es de 0,36 Hz y se había exigido más de 0,5 Hz.

Estudio sintético a 60 Hz y 10 kHz. Las 24 fases son niveles fijos, no una muestra de lo que ocurre en la red. No hay ganador global ni se acredita conformidad. Ningún filtro ni valor predeterminado cambia.

## Orden del registro

Horas UTC del 27 de diciembre de 2026, según la actividad de la rama en GitHub.

| Paso | Commit | Hora |
| --- | --- | --- |
| [Protocolo wave-342-v1](protocols/wave342.json), solo | `593872c50e473861cfadef182790f3d92389032b` | 04:24:29 |
| Código del estudio | `9ea561e98ba941ac026a67ca38abf44549ab96e2` | 04:26:45 |
| Tablas de la única corrida, antes de analizarlas | `6e0103f3a0c05035128908b99c01a3d3ad69cd66` | 04:29:30 |

La corrida tuvo 40 bloques de ruido, 24 fases y 27 840 filas de método y registro. Tardó 144 s con 14 procesos y no hubo fallos ni muestras ausentes ([manifest.json](evidencia/wave342/manifest.json)). El código se ensayó antes con los bloques 0 y 1 de la semilla antigua 2091217, como permite el protocolo. **Ese ensayo ya mostraba el desenlace de las ocho hipótesis**, incluido el fallo de Z1, y no se cambió nada.

| Mediana en la fase menos favorable | R1 | R2 | R3 | R4 | R5 | R6 | Z1 | Z2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ensayo, 2 bloques (`--rehearsal`) | 3,28 | 1,861 | 0,099 | 4,07 | 1,43 | 0,670 | 0,336 | 5,249 |
| Corrida, 40 bloques | 3,18 | 1,860 | 0,097 | 3,73 | 1,41 | 0,669 | 0,358 | 5,254 |

**Los 40 bloques repiten un cálculo casi determinista.** En la mayoría de las celdas el ruido apenas mueve el resultado. Los valores p tan pequeños indican que el signo resiste el sorteo de ruido. No amplían la evidencia a otras señales, fases ni configuraciones.

Después de la corrida se añadieron al programa la opción `--note`, que imprime las dos tablas por fase de esta nota, y una comprobación más estricta. `--check` compara ahora los recuentos y todas las huellas con las tablas enviadas en `6e0103f`. Tras la revisión del PR se añadió `scripts/posthoc342.py`, con sus tablas en una carpeta aparte. Las tablas registradas no cambian y no hay desviaciones del protocolo.

## Resultado registrado

Prueba exacta de signos con corrección de Holm sobre las ocho hipótesis. Una hipótesis con varias fases las exige todas. La mediana y el intervalo del 99,375 % corresponden a la fase menos favorable. Fuente: [primary.csv](evidencia/wave342/primary.csv).

| Hipótesis | Medida (margen) | Fase menos favorable | Mediana [intervalo] | A favor | Veredicto |
| --- | --- | --- | --- | --- | --- |
| R1. F16, `rls`: q99 en las crestas más de 10 veces el de los cruces por cero | log₁₀ del cociente (1) | | 3,18 [3,13; 3,23] | 40/40 | Apoyada |
| R2. F16, `rls`: reiniciar la covarianza 60 ms antes divide q99 por más de 10 en las crestas | log₁₀ del cociente (1) | 90° | 1,860 [1,857; 1,864] | 40/40 | Apoyada |
| R3. F16, `rls`: cambiar el ruido mueve q99 menos del 10 % en las crestas | 0,10 − cambio relativo (0) | 90° | 0,097 [0,094; 0,099] | 20/20 | Apoyada |
| R4. F32, tono: el `RLS` por defecto supera a `rls` en más de 0,5 Hz, de 30° a 150° a cada lado | Hz (0,5) | 150° | 3,73 [3,52; 3,94] | 40/40 | Apoyada |
| R5. F16, `rls`: q99 sigue a la fase del evento, no a la del arranque | diferencia de distancias (0) | | 1,41 [1,40; 1,43] | 40/40 | Apoyada |
| R6. F16, `RLS` por defecto: q99 sigue a la fase del arranque, no a la del evento | diferencia de distancias (0) | | 0,669 [0,668; 0,671] | 40/40 | Apoyada |
| Z1. F34: ZeroCrossing versionado con cola más de 0,5 Hz **mayor** que `zcd` en 13 fases | Hz (0,5) | −15° | 0,358 [0,334; 0,375] | 0/40 | **No apoyada** |
| Z2. F34: ZeroCrossing versionado con cola más de 0,5 Hz **menor** que `zcd` en 8 fases | Hz (0,5) | −75° | 5,25 [5,22; 5,28] | 40/40 | Apoyada |

p de Holm: 1,9·10⁻⁶ en R3, 1 en Z1 y 7,3·10⁻¹² en las demás. R1 a R4 se esperaban, porque las fases se eligieron después de ver #280.

**Z1 falla solo en −15°.** Las otras 12 fases superan el margen en los 40 bloques. En −15° la diferencia es positiva en todos los bloques, de 0,28 a 0,41 Hz, pero todo el intervalo queda bajo el margen. Era una prueba real: #280 no tenía ningún bloque entre −32° y −3°.

150° quedó fuera de Z1 en el protocolo porque #280 dio 0,49 Hz a 149° y se esperaba que no llegara a 0,5 Hz. Aquí da 0,09 Hz. **Z1 no cubre por tanto todas las fases con signo positivo**, y la exclusión se decidió conociendo ese dato.

## Lo que va contra lo esperado

- **Z1 no se sostiene**, como se indica arriba.
- **Cerca del cruce por cero el ruido sí importa en `rls`.** R3 solo se registró para las crestas. En −180°, −165°, 0° y 15° el cambio de ruido mueve q99 un 10 % o más en 15 a 17 de los 20 pares ([paired.csv](evidencia/wave342/paired.csv)). En 15° q99 va de 6,8 a 91,6 Hz entre bloques. La frase de #280 «no el ruido» vale para las fases con miles de hercios.
- **Reiniciar la covarianza empeora los cruces por cero.** En 0° y −180° q99 sube de 1,6 a 3,3 y 3,4 Hz.
- **El `RLS` por defecto no es siempre peor que `rls` en el tono.** En 0° y −180° su q99 es unos 2,7 Hz menor, y a 15° de un cruce la mediana de la diferencia va de 0,09 a 0,55 Hz.
- **Puntuar por actualización apenas cambia las cifras de F34.** La cola por actualización y el máximo por muestra difieren 0,034 Hz como mucho.
- **El percentil 90 invierte Z2.** En F34, `ZeroCrossing.measured-v1` tiene un percentil 90 por actualización mayor que `zcd` en los 960 registros: medianas por fase de 1,42 a 1,99 Hz frente a 0,17 a 0,28 Hz ([phases.csv](evidencia/wave342/phases.csv)). Es un resultado descriptivo y no se ha contrastado su causa. La lectura que contiene el salto fija la cola y esconde este coste.

## RLS por fase

Cada celda es mediana / máximo entre los 40 bloques, en Hz. 0° es el cruce ascendente y 90° la cresta positiva. En F32 no hay evento y la fase es la del arranque.

| Fase | `rls`, F16: q99 | `rls`, F16: máximo por muestra | Covarianza reiniciada, F16: q99 | `RLS` por defecto, F32: q99 | `rls`, F32: q99 | `RLS.measured-joseph`, F32: q99 |
| --- | --- | --- | --- | --- | --- | --- |
| -180° | 1,59 / 2,45 | 2,18 / 3,04 | 3,43 / 4,47 | 0,51 / 0,58 | 3,26 / 4,51 | 0,0031 / 0,0073 |
| -165° | 35,3 / 109 | 39,8 / 113 | 3,00 / 4,08 | 3,30 / 3,40 | 3,23 / 4,51 | 0,0028 / 0,0068 |
| -150° | 129 / 137 | 154 / 161 | 2,96 / 3,89 | 8,72 / 8,87 | 3,23 / 4,49 | 0,0030 / 0,0071 |
| -135° | 1268 / 1418 | 1886 / 2016 | 11,6 / 12,6 | 19,9 / 20,0 | 3,23 / 4,43 | 0,0032 / 0,0076 |
| -120° | 2082 / 2106 | 2944 / 2960 | 23,1 / 24,0 | 20,0 / 20,0 | 3,22 / 4,35 | 0,0029 / 0,0095 |
| -105° | 2375 / 2416 | 3108 / 3115 | 30,9 / 31,7 | 20,0 / 20,0 | 3,23 / 4,25 | 0,0033 / 0,0087 |
| -90° | 2497 / 2512 | 3066 / 3076 | 34,4 / 35,2 | 20,0 / 20,0 | 3,24 / 4,27 | 0,0034 / 0,0070 |
| -75° | 2413 / 2428 | 2874 / 2883 | 33,0 / 33,8 | 20,0 / 20,0 | 3,25 / 4,31 | 0,0027 / 0,0085 |
| -60° | 2128 / 2173 | 2540 / 2552 | 26,4 / 27,1 | 14,6 / 14,7 | 3,28 / 4,37 | 0,0029 / 0,0062 |
| -45° | 1342 / 1412 | 1750 / 1796 | 14,7 / 15,4 | 10,4 / 10,5 | 3,28 / 4,42 | 0,0030 / 0,0061 |
| -30° | 382 / 405 | 734 / 768 | 3,07 / 4,24 | 6,99 / 7,04 | 3,24 / 4,48 | 0,0032 / 0,0055 |
| -15° | 80,4 / 92,7 | 163 / 195 | 2,90 / 4,37 | 3,78 / 3,85 | 3,24 / 4,50 | 0,0032 / 0,0084 |
| 0° | 1,59 / 2,46 | 2,17 / 3,38 | 3,28 / 4,73 | 0,49 / 0,57 | 3,25 / 4,51 | 0,0031 / 0,0071 |
| 15° | 46,5 / 91,6 | 48,5 / 95,4 | 2,82 / 4,30 | 3,31 / 3,40 | 3,22 / 4,50 | 0,0029 / 0,0069 |
| 30° | 129 / 134 | 154 / 158 | 2,76 / 4,06 | 8,70 / 8,84 | 3,23 / 4,46 | 0,0030 / 0,0072 |
| 45° | 1259 / 1374 | 1875 / 1980 | 11,7 / 12,6 | 19,9 / 20,0 | 3,22 / 4,42 | 0,0032 / 0,0076 |
| 60° | 2084 / 2100 | 2942 / 2960 | 23,1 / 24,0 | 20,0 / 20,0 | 3,21 / 4,36 | 0,0029 / 0,0095 |
| 75° | 2373 / 2400 | 3104 / 3116 | 30,9 / 31,6 | 20,0 / 20,0 | 3,22 / 4,28 | 0,0033 / 0,0087 |
| 90° | 2495 / 2507 | 3064 / 3074 | 34,4 / 35,1 | 20,0 / 20,0 | 3,23 / 4,25 | 0,0034 / 0,0070 |
| 105° | 2413 / 2423 | 2871 / 2882 | 33,0 / 33,8 | 20,0 / 20,0 | 3,24 / 4,31 | 0,0027 / 0,0085 |
| 120° | 2126 / 2149 | 2535 / 2549 | 26,3 / 27,1 | 14,6 / 14,7 | 3,27 / 4,36 | 0,0029 / 0,0063 |
| 135° | 1337 / 1396 | 1738 / 1787 | 14,5 / 15,5 | 10,4 / 10,5 | 3,28 / 4,43 | 0,0030 / 0,0063 |
| 150° | 383 / 398 | 734 / 755 | 3,14 / 3,96 | 6,98 / 7,06 | 3,25 / 4,48 | 0,0031 / 0,0055 |
| 165° | 80,5 / 87,7 | 165 / 183 | 3,04 / 4,05 | 3,79 / 3,86 | 3,24 / 4,52 | 0,0032 / 0,0084 |

- **Fase y covarianza.** Los miles de hercios solo aparecen a 45° o más de un cruce por cero y sin reiniciar la covarianza. Con el reinicio el q99 no pasa de 35,2 Hz en ninguna fase. La fase explica el 98,9 % de la suma de cuadrados de log₁₀ q99 en F16 y el bloque menos del 0,1 % ([shares.csv](evidencia/wave342/shares.csv)). Ese reparto describe esta rejilla uniforme.
- **`rls` en el tono no depende de la fase.** Su q99 mediano es de 3,21 a 3,28 Hz en las 24 fases.
- **Arranque frente a evento.** El generador de 209-v1 deja 18 ciclos exactos antes del evento, así que #280 no podía separar ambas fases. Aquí se quitaron las 125 primeras muestras, lo que desplaza 90° la del arranque. El q99 de `rls` no cambia a igual fase del evento (distancia mediana de 0,0003 en log₁₀) y el del `RLS` por defecto no cambia a igual fase de arranque (0,006) ([starts.csv](evidencia/wave342/starts.csv)). Ese desplazamiento también mueve la rejilla de diezmado, como se explica [más abajo](#la-rejilla-de-diezmado-en-r6).
- **El `RLS` por defecto está limitado a [40, 80] Hz**, así que 20 Hz es el mayor error posible en el tono. Todas las muestras se marcaron como válidas. Con `measured-v1` y `joseph-v1` el q99 no pasa de 0,0095 Hz en los 960 registros del tono. El efecto de cada opción por separado está en el análisis posterior.

## Cruces por cero por fase

F34, salto de +45° con hueco y componente continua. Mediana / máximo entre bloques, en Hz. **Con 29 o 30 lecturas de `zcd` y 58 a 60 del versionado, la cola por actualización es la mayor lectura del registro**, no un cuantil que la excluya. El versionado lee cada semiciclo y `zcd` cada ciclo.

| Fase | `zcd`: cola por actualización | `zcd`: máximo por muestra | Versionado: cola por actualización | Versionado: máximo por muestra | Grupo |
| --- | --- | --- | --- | --- | --- |
| -180° | 10,7 / 10,8 | 10,7 / 10,8 | 5,01 / 5,09 | 5,01 / 5,09 | transición |
| -165° | 10,8 / 10,9 | 10,8 / 10,9 | 5,13 / 5,21 | 5,13 / 5,21 | Z2 |
| -150° | 10,8 / 10,9 | 10,8 / 10,9 | 5,25 / 5,32 | 5,25 / 5,32 | Z2 |
| -135° | 10,9 / 11,0 | 10,9 / 11,0 | 5,36 / 5,42 | 5,36 / 5,42 | Z2 |
| -120° | 10,9 / 11,0 | 11,0 / 11,1 | 5,47 / 5,53 | 5,47 / 5,53 | Z2 |
| -105° | 11,0 / 11,1 | 11,0 / 11,1 | 5,60 / 5,68 | 5,60 / 5,68 | Z2 |
| -90° | 11,0 / 11,1 | 11,1 / 11,2 | 5,72 / 5,78 | 5,72 / 5,78 | Z2 |
| -75° | 11,1 / 11,2 | 11,1 / 11,2 | 5,84 / 5,88 | 5,84 / 5,88 | Z2 |
| -60° | 11,2 / 11,3 | 11,2 / 11,3 | 5,78 / 5,81 | 5,78 / 5,81 | Z2 |
| -45° | 8,65 / 8,70 | 8,68 / 8,73 | 18,8 / 18,9 | 18,8 / 18,9 | transición |
| -30° | 5,63 / 5,66 | 5,66 / 5,69 | 12,0 / 12,1 | 12,0 / 12,1 | Z1 |
| -15° | 6,59 / 6,65 | 6,62 / 6,68 | 6,94 / 6,99 | 6,96 / 7,01 | Z1 |
| 0° | 9,71 / 9,80 | 9,74 / 9,83 | 12,3 / 12,4 | 12,4 / 12,4 | Z1 |
| 15° | 10,2 / 10,3 | 10,3 / 10,4 | 14,8 / 14,9 | 14,8 / 14,9 | Z1 |
| 30° | 10,3 / 10,3 | 10,3 / 10,4 | 14,7 / 14,7 | 14,7 / 14,8 | Z1 |
| 45° | 10,3 / 10,4 | 10,3 / 10,4 | 14,5 / 14,7 | 14,6 / 14,7 | Z1 |
| 60° | 10,3 / 10,4 | 10,4 / 10,4 | 14,4 / 14,5 | 14,4 / 14,5 | Z1 |
| 75° | 10,4 / 10,5 | 10,4 / 10,5 | 14,3 / 14,4 | 14,3 / 14,4 | Z1 |
| 90° | 10,4 / 10,5 | 10,5 / 10,5 | 14,2 / 14,3 | 14,2 / 14,3 | Z1 |
| 105° | 10,5 / 10,6 | 10,5 / 10,6 | 14,1 / 14,1 | 14,1 / 14,2 | Z1 |
| 120° | 10,5 / 10,6 | 10,6 / 10,6 | 13,9 / 14,0 | 13,9 / 14,1 | Z1 |
| 135° | 10,6 / 10,7 | 10,6 / 10,7 | 13,8 / 13,9 | 13,8 / 13,9 | Z1 |
| 150° | 10,6 / 10,7 | 10,6 / 10,8 | 10,7 / 10,8 | 10,7 / 10,8 | transición |
| 165° | 10,6 / 10,7 | 10,7 / 10,8 | 16,5 / 16,6 | 16,5 / 16,6 | Z1 |

El signo cambia entre −60° y −45° y al pasar por ±180°. −180°, −45° y 150° se registraron como fases de transición y no entran en ninguna hipótesis. En −45° el versionado queda 10,1 Hz por encima y en 150° la diferencia es de 0,09 Hz. Entre −180° y −60° el versionado rechaza un intervalo fuera de banda por registro. En las demás fases no rechaza ninguno. Un rechazo no produce lectura y se cuenta aparte.

En F35 (30 dB) la cola de `zcd` depende del ruido: la fase explica el 2,4 % de la suma de cuadrados y las medianas por fase van de 6857 a 7921 Hz. Allí el máximo por muestra puede superar en 5977 Hz a la cola por actualización, porque incluye una lectura retenida desde antes del evento. F21, F32 y F35 están completos en [phases.csv](evidencia/wave342/phases.csv).

## Análisis posterior: el arranque del RLS por defecto

Nada de esta sección está registrado. Se hizo tras la revisión del PR, con 10 semillas de ruido nuevas y las mismas 24 fases. Las tablas están en [wave342-posthoc](evidencia/wave342-posthoc/duration.csv) y proceden de `scripts/posthoc342.py`.

### Duración

Tonos de 10 s a 50 dB, sin evento. Último instante con error mayor de 0,5 Hz ([duration.csv](evidencia/wave342-posthoc/duration.csv)). Cada fila agrupa dos fases separadas 180°, que dan casi lo mismo.

| Fase de arranque | Mediana de cada fase (s) | Mín. / máx. (s) |
| --- | --- | --- |
| 0° y −180° | 0,34 y 0,28 | 0,16 / 0,43 |
| 15° y −165° | 2,19 y 2,20 | 2,17 / 2,22 |
| 30° y −150° | 3,13 y 3,13 | 3,12 / 3,14 |
| 45° y −135° | 3,86 y 3,86 | 3,85 / 3,87 |
| 60° y −120° | 4,79 y 4,79 | 4,77 / 4,80 |
| 75° y −105° | 7,71 y 7,71 | 7,59 / 7,85 |
| 90° y −90° | 4,83 y 4,83 | 4,82 / 4,84 |
| 105° y −75° | 4,14 y 4,14 | 4,13 / 4,15 |
| 120° y −60° | 3,73 y 3,73 | 3,72 / 3,73 |
| 135° y −45° | 3,38 y 3,38 | 3,37 / 3,38 |
| 150° y −30° | 2,97 y 2,97 | 2,96 / 2,98 |
| 165° y −15° | 2,35 y 2,35 | 2,33 / 2,37 |

Todas las muestras desde el índice 999 se marcaron como válidas. **El valor por defecto `warm_up_s = 0.10` de `metrics/frequency.py` quita las 1000 primeras muestras y termina justo ahí, así que no excluye este error.** Después de ese calentamiento el error máximo llega a 20 Hz. En el último segundo del registro ya no pasa de 0,16 Hz. Con las dos opciones corregidas ninguna muestra válida superó 0,5 Hz.

### Qué parte del arranque lo produce

Error máximo entre 300 y 800 ms, en Hz. Mediana de 10 semillas, y el mayor valor de las 24 fases y todas las semillas ([mechanism.csv](evidencia/wave342-posthoc/mechanism.csv)).

| Variante | 0° | 60° | 75° | 90° | Mayor de todas |
| --- | --- | --- | --- | --- | --- |
| Por defecto | 0,52 | 20,0 | 20,0 | 20,0 | 20,0 |
| Solo `measured-v1` | 0,057 | 0,028 | 0,018 | 0,021 | 0,14 |
| Solo `joseph-v1` | 0,020 | 1,87 | 20,0 | 1,93 | 20,0 |
| Las dos | 0,003 | 0,003 | 0,003 | 0,003 | 0,007 |
| Por defecto con λ = 0,5 | 0,011 | 0,012 | 0,012 | 0,012 | 0,020 |
| Por defecto con covarianza inicial × 0,01 | 0,082 | 7,50 | 20,0 | 7,33 | 20,0 |

- **Los retardos a cero y el olvido lento hacen falta los dos.** Con retardos medidos o con λ = 0,5 el error casi desaparece en todas las fases.
- **`joseph-v1` y una covarianza inicial cien veces menor reducen el error en casi todas las fases, pero no en 75° ni −105°**, donde sigue en 20 Hz. La covarianza inicial grande agrava el error, pero no es necesaria para que aparezca. No se ha investigado por qué esas dos fases son distintas.
- La fase fija el tamaño mientras se mantengan ese arranque y ese olvido. Solo se midió esta ventana, no la duración con cada variante.

### La rejilla de diezmado en R6

`RLS` procesa una de cada 50 muestras. Quitar 125 no solo cambia 90° la fase inicial: también mueve el evento medio paso dentro de la rejilla de diezmado. **R6 se registró con esa confusión y el protocolo no la advertía.** Se repitió F16 quitando otras cantidades. Distancia media en log₁₀ q99 frente al registro completo ([shift_distances.csv](evidencia/wave342-posthoc/shift_distances.csv)):

| Muestras quitadas | Misma rejilla | Por defecto: igual evento | Por defecto: igual arranque | `measured-joseph`: igual evento | `measured-joseph`: igual arranque |
| --- | --- | --- | --- | --- | --- |
| 50 | sí | 0,676 | 0,005 | 0,016 | 0,352 |
| 100 | sí | 0,428 | 0,005 | 0,014 | 0,501 |
| 150 | sí | 0,426 | 0,006 | 0,022 | 0,492 |
| 200 | sí | 0,615 | 0,007 | 0,021 | 0,367 |
| 250 | sí | 0,009 | 0,009 | 0,026 | 0,044 |
| 125 | no | 0,676 | 0,007 | 0,483 | 0,498 |
| 275 | no | 0,522 | 0,009 | 0,485 | 0,364 |

- **R6 se mantiene sin la confusión.** Con 50, 100, 150 y 200 muestras la rejilla no se mueve y el `RLS` por defecto sigue a la fase de arranque. Su q99 en F16 coincide además con el de un tono sin evento y con el mismo arranque (distancia de 0,0011 como mucho). Con 250 muestras el arranque gira 180° y las dos explicaciones no se distinguen.
- **La fila `RLS.measured-joseph` de `starts.csv` se explica por la rejilla.** Con 125 muestras no sigue a ninguna fase (0,497 y 0,483). Si la rejilla no se mueve, sigue a la del evento (0,014 a 0,026). Su cola depende de la fase del evento y del lugar que ocupa el evento entre dos muestras procesadas.

### Otros diezmados

Las cifras bajas cerca del cruce por cero solo valen para `decim = 50`. Mediana de q99 en el tono, de 300 a 800 ms, al empezar en 0° y en −180°, en Hz ([decimation.csv](evidencia/wave342-posthoc/decimation.csv)):

| `decim` | 0° | −180° |
| --- | --- | --- |
| 10 | 7,08 | 8,41 |
| 20 | 1,85 | 1,60 |
| 25 | 1,10 | 1,07 |
| 50 | 0,52 | 0,49 |
| 100 | 19,25 | 19,35 |

## Aviso en la documentación

La documentación de `RLSEstimator` y el [catálogo](../guide/catalog.md) llevan ahora un aviso con cifras de este estudio. La marca de 0 a 120 Hz sigue siendo un diagnóstico de #280 y no se usa aquí.

## Límites

- Una frecuencia nominal, una de muestreo, una configuración por método y una magnitud por evento, siempre sobre la rejilla de muestreo. No hay 50 Hz ni datos de campo.
- La fase se controló cada 15°. No se conoce el valor exacto donde cambia el signo.
- La ventana registrada termina 800 ms después del arranque. La duración del error se midió después, con tonos de 10 s, y no pertenece al registro.
- El reinicio de covarianza usa la copia de diagnóstico de #280, que difiere del `rls` fijado en 1,7·10⁻⁸ Hz como mucho en todos los registros. No es una propuesta de cambio.
- En 0° y 180° exactos el ruido decide el signo de la muestra del evento.
- La unidad independiente es el bloque de ruido. Las fases y los estratos comparten el mismo ruido.

## Reproducción

```sh
python -m scripts.wave342 --check
python -m scripts.wave342 --check --p03 RUTA_P03
python -m scripts.wave342 --note
python -m scripts.posthoc342 --check
python -m scripts.wave342 --p03 RUTA_P03 --rehearsal --workers 2 --output artifacts/ensayo342
python -m scripts.wave342 --p03 RUTA_P03 --workers 14 --output artifacts/wave342
python -m pytest tests/test_wave342.py
```

`RUTA_P03` es un checkout Git con el commit `1f0a249989574fd7be402192597ed5a9b46ab220`. La comprobación rehace todas las tablas, las compara con las enviadas tras la corrida y repite el bloque 0. La de `posthoc342` repite la semilla 0. Sin `--p03` usa las copias de diagnóstico de `rls` y `zcd`. Conviene fijar `OPENBLAS_NUM_THREADS=1`.
