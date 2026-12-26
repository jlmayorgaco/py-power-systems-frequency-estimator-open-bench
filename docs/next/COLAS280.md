# Errores de cola y controles congelados frente a implementaciones versionadas (#280)

El protocolo [tail-280-v1](protocols/tail280.json) se envió a GitHub solo, antes del código del estudio y antes de generar ningún registro con la semilla nueva. Las señales son sintéticas, a 60 Hz y 10 kHz. No hay equipos ni datos de campo, no se acredita conformidad y no hay ganador global.

Ningún programa de este estudio recorta, retira ni desplaza salidas. Una muestra ausente cuenta como el peor error en los cuantiles. **La marca de 0 a 120 Hz solo cuenta tiempo**: no filtra ni pondera nada y no pertenece a ningún protocolo anterior.

## Resultado primario

Diferencias pareadas de q99 del error absoluto, 60 bloques, ventana (0, 500] ms tras el evento. Prueba exacta de signos con corrección de Holm. Los cuatro intervalos de la mediana cubren a la vez con al menos el 95 % (98,75 % cada uno). Fuente: [primary.csv](evidencia/tail280/primary.csv).

| Hipótesis primaria | Diferencia | Mediana [intervalo] (Hz) | Media (Hz) | Mín. / máx. (Hz) | A favor | p de Holm | Veredicto |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1. F16, escalón de amplitud: RLS versionado con menor q99 | `rls` − `RLS.measured-joseph` | 1785 [602; 2368] | 1447 | 1,22 / 2500 | 60/60 | 3,5·10⁻¹⁸ | Apoyada |
| H2. F35, evento compuesto a 30 dB: ZeroCrossing versionado con menor q99 | `zcd` − `ZeroCrossing.measured-v1` | 7811 [7186; 8300] | 7269 | 55,3 / 9366 | 60/60 | 3,5·10⁻¹⁸ | Apoyada |
| H3. F32, tono a 50 dB: el versionado no empeora 10 mHz o más | `zcd` + 0,010 − versionado | 0,0045 [−0,0013; 0,0095] | 0,0024 | −0,043 / 0,037 | 39/60 | 0,027 | Apoyada, con reserva |
| H4. F34, compuesto a 50 dB: el versionado tiene **mayor** q99 | versionado − `zcd` | −4,52 [−5,40; 3,66] | −0,53 | −5,78 / 10,2 | 29/60 | 0,65 | **No apoyada** |

- H1 y H2 se esperaban: los estratos se eligieron después de ver 209-v1. Confirman con entradas nuevas un fallo conocido y no miden cuán frecuente es en la red.
- En H1 el tamaño va de 1,2 a 2500 Hz entre bloques. En 4 de los 60 el RLS de P03 no sale nunca de 0–120 Hz. **Lo decide la fase en el instante del escalón, no el ruido** ([análisis posterior](#fase-inicial-en-h1)). La mediana de 1785 Hz describe las fases sorteadas y no es un efecto típico.
- H3 supera la prueba registrada, pero su intervalo del 98,75 % admite un empeoramiento de 11,3 mHz, mayor que el margen de 10 mHz. El protocolo no justifica ese margen. Como análisis posterior, la prueba pareada de Wilcoxon da p = 0,043 sin ajustar y no resistiría la corrección de Holm ([h3_posthoc.csv](evidencia/tail280/h3_posthoc.csv)). La prueba de signos registrada se mantiene. El versionado sí tiene un q99 mayor en el tono: 5,5 mHz de mediana, intervalo puntual del 95 % [1,3; 9,7] mHz.
- H4 falla. El signo depende de la fase inicial (abajo, análisis posterior) y el intervalo contiene el cero, por lo que tampoco se demuestra lo contrario.

**En los métodos de cruce por cero, q99 es en la práctica el máximo.** El 1 % superior son 50 muestras y `zcd` retiene cada lectura unas 167, así que una sola lectura lo llena. La mediana de q99/máximo es de 0,998 a 1,000 para `zcd` y `ZeroCrossing.measured-v1` en F32, F16, F34 y F35 ([held_tail_posthoc.csv](evidencia/tail280/held_tail_posthoc.csv), análisis posterior). H2, H3 y H4 comparan la peor de unas pocas decenas de lecturas por bloque. La inferencia entre bloques sigue siendo válida.

### Orden del registro

- Excursiones (parte A): commit `c817b30`, enviado el 2026-12-25 a las 19:27:23Z.
- Protocolo: commit `5c83842d08b626b8a283d76829cce60b13a1474b`, enviado solo a las 19:28:36Z.
- Código del estudio: commit `3dfdb70`, enviado antes de empezar. La corrida se hizo una vez (480 registros, 25 métodos, 1457 s con 18 procesos) y se envió en `96e728a` antes de analizarla.
- El código se ensayó con los bloques 0 y 1 de la semilla **antigua**, como permite el protocolo.

Desviaciones y añadidos:

1. Antes de la corrida, pero después del protocolo: las columnas con extremos previos a los límites internos, el contador `limited_updates` y el q95 ingenuo sin muestras ausentes.
2. Después de la corrida se corrigió el resumen, no los datos. Un registro sin salida dejaba en blanco los extremos de los otros 59 bloques y recibía un puesto 0,5 por RMSE medio. Ahora conserva los extremos y queda último. Cambian tres filas, todas de N03 y `esprit` o su concordancia.
3. Después de la corrida se añadieron [phase_posthoc.csv](evidencia/tail280/phase_posthoc.csv) y [failures_posthoc.csv](evidencia/tail280/failures_posthoc.csv).
4. El manifiesto usaba la misma clave para la tabla `held` por bloque y su resumen. Ahora las tablas por bloque llevan `.csv.gz`. Los archivos por bloque son los de `96e728a`.
5. Tras la revisión del PR se añadió `scripts/posthoc280.py` con sus tablas `*_posthoc.csv` y se corrigió la causa del tamaño de H1, que se atribuía al ruido y al historial. La corrida `rls` de F35-30 pasó de "seguimiento" a "sesgo por ruido". El protocolo y las tablas por bloque no cambian.

## Las dos excursiones

F16-59 contiene el mayor error del RLS en 209-v1 y F35-30 el mayor de `zcd`. Se regeneraron las entradas con la huella SHA-256 registrada y ambos controles, con el código fijado en `1f0a249989574fd7be402192597ed5a9b46ab220`, reproducen bit a bit las trazas guardadas ([parity.csv](evidencia/tail280/parity.csv)). Ambas comprobaciones se hicieron en Windows. En Linux la entrada generada no es idéntica bit a bit y las pruebas comparan valores con tolerancia. "Bruta" es la frecuencia del ajuste antes de proyectar y suavizar. "Aceptada" es la que P03 entrega y puntúa. Todas las corridas marcadas están en [excursions.csv](evidencia/tail280/excursions.csv) y las muestras en [samples.csv](evidencia/tail280/samples.csv).

| Registro | Corrida (muestras) | Bruta (Hz) | Aceptada (Hz) | Categoría | Causa contrastada |
| --- | --- | --- | --- | --- | --- |
| F16-59 `rls` | 41–118 | 130,8 | 130,4 | Inicialización | Retardos iniciales a cero. Desaparece con retardos medidos |
| F16-59 `rls` | 3002–3608 (60,6 ms) | 3198 | 3170 | Seguimiento | El escalón incumple el modelo AR(2). La fase en el escalón y la covarianza acumulada fijan el tamaño |
| F35-30 `rls` | 868–8001 | 2042 | 2002 | Sesgo por ruido | Ruido en los regresores. Empieza **antes** del evento |
| F35-30 `zcd` | 11 corridas de 13 | hasta 9862 | igual | Temporización | El ruido hace detectar dos veces un mismo cero ascendente, a 1,0–2,5 muestras |
| F35-30 `zcd` | 2 corridas de 13 | 120,5 y 120,9 | igual | Temporización | Se cuenta un cero ascendente y después uno descendente |

Contrastes de causa ([interventions.csv](evidencia/tail280/interventions.csv), [arithmetic.csv](evidencia/tail280/arithmetic.csv)). Son errores máximos tras el evento:

- **No es aritmética.** El RLS con 50 dígitos decimales difiere menos de 10⁻⁸ Hz y `zcd` en aritmética racional coincide.
- **F16 es el evento, su fase y la covarianza acumulada.** Sin evento queda en 4,5 Hz. Sin ruido sigue en 3120 Hz. Con la misma fase y otras 12 realizaciones de ruido va de 3098 a 3116 Hz. Con el mismo ruido y otras fases va de 2,3 a 3106 Hz. Reiniciar la covarianza en la muestra 1500, 2000, 2400 o 2999 lo deja en 2879, 415, 36 o 57 Hz ([f16_sweep_posthoc.csv](evidencia/tail280/f16_sweep_posthoc.csv)). Sin olvido (λ = 1) baja a 7,2 Hz.
- **F35 con `rls` es ruido y olvido.** Sin ruido el máximo es 407 Hz. Con ruido y sin evento es 1806 Hz. Reiniciar la covarianza no ayuda. Con λ = 1 baja a 8,5 Hz. Hace falta el ruido, pero no una realización concreta: con el ruido de otro bloque el q99 cambia 18 Hz de mediana sobre 1914.
- **F35 con `zcd` es ruido.** Sin él no hay ninguna marca. Suprimir la interpolación deja 4941 Hz, así que no es la causa. Exigir una excursión de −0,05 pu entre cruces la elimina (11,3 Hz). Es un diagnóstico, no una propuesta de cambio.

## Contrastes exploratorios

En las tablas siguientes nada es confirmatorio. No hay valores p y los intervalos son puntuales del 95 %, sin ajuste por multiplicidad.

| Exploratorio: estrato | Control | Control: q99 mediana / media / máximo peor (Hz) | Versionado: ídem (Hz) | Δ q99 mediana [95 % puntual] (Hz) | Bloques a favor | Tiempo con error > 0,5 Hz, control / versionado (ms) | Marca 0–120, control / versionado (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F32 | `rls` | 3,317 / 3,312 / 4,817 | 0,003 / 0,003 / 0,008 | 3,315 [3,217; 3,352] | 60 | 500 / 0,000 | 0,000 / 0,000 |
| F32 | `zcd` | 0,057 / 0,058 / 0,089 | 0,064 / 0,065 / 0,091 | −0,006 [−0,010; −0,001] | 18 | 0,000 / 0,000 | 0,000 / 0,000 |
| F06 | `rls` | 3,152 / 3,151 / 4,458 | 1,513 / 1,513 / 1,536 | 1,640 [1,555; 1,723] | 60 | 500 / 393 | 0,000 / 0,000 |
| F06 | `zcd` | 0,157 / 0,158 / 0,211 | 0,108 / 0,109 / 0,154 | 0,047 [0,043; 0,055] | 60 | 0,000 / 0,000 | 0,000 / 0,000 |
| F31 | `rls` | 3,152 / 3,182 / 4,486 | 1,000 / 1,000 / 1,005 | 2,150 [2,057; 2,256] | 60 | 500 / 240 | 0,000 / 0,000 |
| F31 | `zcd` | 0,995 / 0,940 / 1,054 | 0,778 / 0,769 / 1,071 | 0,142 [0,047; 0,213] | 48 | 17,7 / 8,727 | 0,000 / 0,000 |
| F16 | `rls` | 1785 / 1447 / 3115 | 0,071 / 0,084 / 0,199 | 1785 [945; 2326] | 60 | 163 / 0,000 | 43,6 / 0,000 |
| F16 | `zcd` | 0,040 / 0,039 / 0,057 | 0,043 / 0,046 / 0,112 | −0,004 [−0,009; −0,001] | 17 | 0,000 / 0,000 | 0,000 / 0,000 |
| F21 | `rls` | 999 / 981 / 1688 | 0,370 / 0,432 / 3,088 | 998 [821; 1080] | 60 | 489 / 28,1 | 72,2 / 0,000 |
| F21 | `zcd` | 12,0 / 11,4 / 12,1 | 0,070 / 3,464 / 19,6 | 11,9 [11,9; 11,9] | 49 | 19,5 / 3,878 | 0,000 / 0,000 |
| F34 | `rls` | 918 / 855 / 1583 | 0,681 / 0,711 / 2,354 | 918 [904; 1019] | 60 | 497 / 309 | 72,3 / 0,000 |
| F34 | `zcd` | 10,6 / 10,3 / 11,3 | 5,843 / 9,822 / 19,1 | 4,515 [−3,614; 5,350] | 31 | 32,1 / 83,4 | 0,000 / 0,000 |
| F35 | `rls` | 1914 / 1911 / 2024 | 0,670 / 0,699 / 1,966 | 1914 [1906; 1915] | 60 | 500 / 302 | 500 / 0,000 |
| F35 | `zcd` | 7825 / 7278 / 9380 | 5,907 / 9,812 / 19,0 | 7811 [7242; 8154] | 60 | 193 / 142 | 82,6 / 0,000 |
| N03 | `rls` | 919 / 896 / 1587 | 0,682 / 0,712 / 2,400 | 919 [908; 1016] | 60 | 450 / 310 | 135 / 0,000 |
| N03 | `zcd` | 10,7 / 12,9 / 61,9 | 5,868 / 9,829 / 19,1 | 5,134 [−3,580; 5,403] | 32 | 32,9 / 83,9 | 0,700 / 0,000 |

Δ es control menos versionado. `rls` se compara con `RLS.measured-joseph` y `zcd` con `ZeroCrossing.measured-v1`. Los 432 contrastes, con RMSE, error con signo y las demás versiones, están en [contrasts.csv](evidencia/tail280/contrasts.csv). En 9 la media y la mediana tienen signo opuesto y la columna lo indica. En las filas `bias_hz`, "a favor" solo indica un error con signo mayor en el control.

- **El cambio corregido cuesta tiempo útil tras un salto de fase.** En F34 y N03, `ZeroCrossing.measured-v1` pasa unos 50 ms más con error mayor de 0,5 Hz que `zcd`, en los 60 bloques. El q99 no lo muestra.
- **La mediana oculta la cola en F21.** El q99 de `ZeroCrossing.measured-v1` tiene mediana 0,07 Hz, media 3,46 Hz y peor bloque 19,6 Hz.
- **El RLS por defecto no es la corrección.** En F32, `RLS.default` tiene mayor q99 que el control en 56 de 60 bloques (15,3 frente a 3,3 Hz de mediana). Limita cada ajuste a [40, 80] Hz y algún registro repite el mismo valor los 500 ms. Hay que elegir `measured-v1` y `joseph-v1` de forma explícita.
- **La ventaja del RLS versionado no viene de ese límite.** No se activó en ningún bloque: los extremos previos al límite van de 59,5 a 63,8 Hz. ZeroCrossing rechazó entre 31 y 49 intervalos fuera de banda por estrato con salto de fase. El mayor habría sido 90,1 Hz, por lo que el rechazo tampoco explica H2.
- **`SOGI_FLL.normalized-v1` empeora el q99 en F31, F21, F34, F35 y N03**, en los 60 bloques de cada uno, y lo mejora en F32, F06 y F16. `TKEOBackwardV1` da el mismo q99 que `tkeo` en todos los estratos. `IpDFT.hann-in-band` empeora en F06, mejora en los 60 bloques de F21, F34, F35 y N03 y en 56 de F16, y no cambia de forma apreciable en el escalón de frecuencia F31 (29 de 60, mediana −0,0001 Hz).
- **Error con signo.** El RLS de P03 lee 2,0 Hz por debajo en un tono a 50 dB (60 de 60 bloques) y por encima en 55 a 60 de los 60 bloques de los tres eventos compuestos.

### Fase inicial en H1

Se repitió F16 con las 60 fases del estudio, cambiando un factor cada vez ([factors_posthoc.csv](evidencia/tail280/factors_posthoc.csv), [por bloque](evidencia/tail280/factors_by_block_posthoc.csv)). La copia de diagnóstico reproduce exactamente los 60 valores de q99 guardados.

| Análisis posterior al resultado: F16, `rls` | Correlación con el q99 original | Cambio absoluto mediano (Hz) | Mediana de q99 (Hz) |
| --- | --- | --- | --- |
| Original | | | 1785 |
| Misma fase, ruido de otro bloque | 0,9997 | 8,7 | 1772 |
| Misma fase, sin ruido | 0,9998 | 7,8 | 1758 |
| Fase de otro bloque, mismo ruido | −0,005 | 916 | 1787 |
| Covarianza reiniciada en la muestra 2999 | 0,976 | 1750 | 36 |

| Análisis posterior al resultado: fase en F16-59 | 0° | 15° | 30° | 45° | 60° | 75° | 90° | 105° | 120° | 135° | 150° | 165° |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| q99 (Hz) | 1,6 | 69 | 131 | 1268 | 2091 | 2398 | 2504 | 2419 | 2138 | 1358 | 391 | 84 |
| q99 con la covarianza reiniciada (Hz) | 4,3 | 3,1 | 7,7 | 25 | 39 | 50 | 56 | 56 | 50 | 36 | 15 | 3,0 |

El error es mínimo si el escalón cae en un cruce por cero y máximo cerca de la cresta, y casi se repite cada 180°. La fase solo produce miles de hercios si la covarianza ya ha crecido. En cambio, el tamaño de H2 (F35, `zcd`) sí depende de la realización del ruido: con el de otro bloque la correlación es −0,17 y el cambio mediano 810 Hz.

### Fase inicial en H4

| Análisis posterior al resultado: fase inicial | Bloques | Versionado con mayor q99 | Mediana de versionado − `zcd` (Hz) |
| --- | --- | --- | --- |
| −180° a −45° | 33 | 2 | −5,6 a −5,3 por octante |
| −45° a 180° | 27 | 27 | 3,6 a 6,9 por octante |

La mediana de H4 depende de cuántos bloques caen a cada lado. No debe citarse como efecto típico. La frontera se eligió mirando estos datos y necesita un registro propio.

### Clasificaciones de los 16 controles

| Exploratorio: estrato | Primeros puestos por q99 [intervalo puntual 95 %] | Vecinos sin separar | τ de Kendall, q99 frente a RMSE medio | Mayor cambio de puesto al usar RMSE medio |
| --- | --- | --- | --- | --- |
| F32 | `ekf` 1 [1–1], `ukf` 2 [2–2], `prony` 3 [3–3] | 0 de 15 | 0,98 | `sogi_pll`: 10 → 11 |
| F06 | `esprit` 1 [1–1], `koopman` 2 [2–2], `sogi_pll` 3 [3–3] | 1 de 15 | 0,90 | `zcd`: 8 → 5 |
| F31 | `esprit` 1 [1–2], `type3_sogi_pll` 2 [1–3], `lkf2` 3 [2–4] | 11 de 15 | 0,72 | `type3_sogi_pll`: 2 → 8 |
| F16 | `ekf` 1 [1–2], `zcd` 2 [1–2], `ukf` 3 [3–3] | 6 de 15 | 0,88 | `sogi_pll`: 6 → 9 |
| F21 | `ekf` 1 [1–1], `sogi_fll` 2 [2–3], `pll` 3 [2–4] | 6 de 15 | 0,93 | `zcd`: 11 → 13 |
| F34 | `ekf` 1 [1–1], `ukf` 2 [2–3], `ra_ekf` 3 [3–4] | 5 de 15 | 0,85 | `sogi_fll`: 5 → 1 |
| F35 | `ekf` 1 [1–1], `ukf` 2 [2–3], `ra_ekf` 3 [2–4] | 4 de 15 | 0,85 | `sogi_fll`: 5 → 1 |
| N03 | `ekf` 1 [1–1], `tkeo` 2 [2–2], `ukf` 3 [3–4] | 5 de 15 | 0,82 | `sogi_fll`: 6 → 2 |

El orden no se traslada entre estratos: τ va de −0,20 (F06 y N03) a 0,93 (F34 y F35). F31 es el más inestable. El recuento de la tabla es descriptivo: cuenta vecinos cuyos intervalos marginales de puesto se solapan. Con intervalos puntuales del 95 % de la diferencia pareada quedan sin separar 6 de 15 en F31, frente a 11. En los demás estratos ambos criterios difieren en dos como mucho y en F16 el pareado deja uno más, 7 frente a 6 ([separation_posthoc.csv](evidencia/tail280/separation_posthoc.csv), análisis posterior). Solo se sostienen los grupos separados de [rankings.csv](evidencia/tail280/rankings.csv). `zcd` pasa del puesto 2 en F16 al último en F35. `tkeo`, entre los cuatro últimos en los otros siete estratos, es segundo en N03. Las versiones corregidas no entran en estas clasificaciones.

### Datos ausentes de forma selectiva

La comparación ingenua usa las muestras propias de cada método. Aquí se retiran a un brazo las 200 primeras muestras tras el evento, sin mirar el error.

| Exploratorio: caso (`zcd` − `ZeroCrossing.measured-v1`) | RMSE ingenuo (Hz) | RMSE en soporte común (Hz) | q95 con ausentes como peor (Hz) | Bloques con signo invertido, ingenuo frente a común |
| --- | --- | --- | --- | --- |
| F31, retiradas al control | −0,076 | 0,015 | 0,008 | 46/60 |
| F34, retiradas al versionado | 1,011 | −0,411 | −3,954 | 39/60 |
| N03, retiradas al versionado | 1,027 | −0,400 | −3,932 | 37/60 |

El soporte común tampoco basta: al quitar el transitorio en ambos cambia la pregunta (en F34 el RMSE con todas las muestras da 0,695 Hz). Por eso el criterio primario puntúa las ausencias como el peor error. Con ausencia natural, `ZeroCrossing.fresh-v1` solo declara disponible el 1,2 % de las muestras. Su q99 es infinito en los 480 registros aunque su RMSE propio parezca bueno. Los 48 casos están en [missingness.csv](evidencia/tail280/missingness.csv).

### Ventanas solapadas

| Exploratorio: par | Ventanas | Ventanas disjuntas | Tamaño efectivo, mínimo y máximo por estrato | Error estándar por bloques / ingenuo |
| --- | --- | --- | --- | --- |
| `rls` y `RLS.measured-joseph` | 2460 | 300 | 173 (F32) a 2439 (F21) | 1,00 a 3,77 |
| `zcd` y `ZeroCrossing.measured-v1` | 2460 | 300 | 216 (F35) a 6553 (F34) | 0,61 a 3,38 |

El tamaño efectivo mide solo la variación de la media de bloque. Supera el número de ventanas cuando la varianza está dentro de cada bloque, entre transitorio y régimen. No significa que haya más datos: la unidad independiente sigue siendo el bloque, 60. El solape con retención tiene otra consecuencia: las 50 muestras del 1 % superior suelen ser una sola lectura repetida, por lo que el q99 de los métodos de cruce por cero equivale al máximo. En F35 tratar las 2460 ventanas como independientes estrecharía el error estándar 3,4 veces.

### Valores retenidos y etiquetas de fallo

Con el contrato [`output-freshness-v1`](FRESCURA278.md), el 1,2 % de las salidas de `ZeroCrossing.measured-v1` son mediciones y el 98,8 % valores retenidos (unas 60 actualizaciones por registro, edad mediana de 4 ms y máxima de 14,9 ms, [held.csv](evidencia/tail280/held.csv)). Los demás métodos tienen frescura desconocida, incluidos los 16 controles.

Se conservan todas las etiquetas. En 12 000 pares de método y registro hubo un fallo: `esprit` en N03, bloque 1, `LinAlgError`. Cuenta como 5000 muestras ausentes. Se repite, pero la matriz es finita y SciPy la descompone, igual que NumPy tras escalarla en 4·10⁻¹⁵. Es una falta de convergencia de la SVD incluida en NumPy 2.5.5, no una propiedad de ESPRIT. `Type3_SOGI_PLL_v1` declaró inválidas entre 674 y 1857 muestras en F21, F34, F35 y N03.

## Qué no se puede concluir

- No hay un orden general de métodos, ni entre controles ni entre estos y las versiones.
- La magnitud de H1 depende de la fase en el escalón y de la covarianza acumulada. La de H2 depende de la realización del ruido. No son una cota ni una tasa de fallo.
- Una sola frecuencia nominal, frecuencia de muestreo y magnitud por evento. El evento cae siempre en la rejilla de muestreo. No se ensayaron 50 Hz, armónicos aislados ni datos de campo.
- Los controles se ejecutaron sin Numba. En 256 trazas de 209-v1 coinciden hasta 4·10⁻¹¹ Hz salvo `prony`, que difiere hasta 1,7 mHz ([controls_parity.csv](evidencia/tail280/controls_parity.csv)). No se sabe si la versión compilada de `esprit` habría fallado.
- Los estratos comparten fase y ruido dentro del bloque. No son repeticiones independientes entre sí.

## Decisiones pendientes

1. Si se registra un estudio de la fase en el instante del evento que cubra H1 y H4.
2. Si las colas de los métodos de cruce por cero deben usar el error por actualización o el máximo, en lugar de q99 por muestra.
3. Si la documentación del repositorio debe llevar un aviso junto a `RLS` por defecto. Aquí no cambia ningún valor por defecto.
4. Si el coste de 50 ms tras un salto de fase merece un registro propio.
5. Si la marca de 0 a 120 Hz debe existir fuera de este diagnóstico. No se propone como filtro.

## Reproducción

```sh
python -m scripts.excursions280 --check
python -m scripts.excursions280 --check --p03 RUTA_P03 --campaign RUTA_209
python -m scripts.tail280 --check --p03 RUTA_P03
python -m scripts.posthoc280 --check
python -m scripts.tail280 --p03 RUTA_P03 --workers 18 --output artifacts/tail280
python -m scripts.tail280 --p03 RUTA_P03 --failures
python -m scripts.tail280 --p03 RUTA_P03 --campaign RUTA_209
python -m pytest tests/test_tail280.py
```

`RUTA_P03` es un checkout Git con el objeto indicado arriba y `RUTA_209` la carpeta con las trazas de 209-v1. Conviene fijar `OPENBLAS_NUM_THREADS=1`. La comprobación rehace los resúmenes y los dos primeros bloques. La corrida completa no se ejecuta en la CI. Las huellas de entrada proceden de Windows: en otros sistemas el seno puede diferir en el último bit.
