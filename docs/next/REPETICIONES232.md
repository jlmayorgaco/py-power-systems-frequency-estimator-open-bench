# Mediciones repetidas del motor · #232

## Qué se mide

El [perfil completo](REVISION-PERFIL-05.md) caracteriza una ejecución del panel de 2 700 registros y 16 estimadores. Este complemento estudia dos preguntas en cargas fijas. La primera es cuánto varía la sobrecarga del modelo de cómputo con el mismo trabajo de señal. La segunda es qué tiempo requiere continuar 60 estados de Koopman ya preparados. El código se fijó en `48e45a2`. Los ensayos excluyen generación de informes y no sustentan un factor de aceleración para todo el catálogo.

### Sobrecarga del modelo de cómputo

Se conserva el presupuesto de CI del 5 %. Cada uno de nueve intérpretes ejecuta un par de precalentamiento y ocho pares medidos. El caso A procesa 320 marcos de ocho canales y 4 096 muestras float64 mediante FFT real y potencia media. B realiza el mismo trabajo con el modelo habilitado. Se alternan AB y BA, se comprueba la cantidad de marcos entregados y se limita BLAS a un hilo. Se conserva la semilla 812. Los tiempos por modo se miden en nanosegundos. El tiempo de arranque del intérprete queda fuera del intervalo.

La estadística de CI en esa revisión era (mediana B − mediana A) / mediana A por proceso. También se calcula (B − A) / A por pareja y su mediana dentro de cada proceso. Los intervalos puntuales del 95 % remuestrean las nueve sesiones completas 10 000 veces con semilla 232050. Las sesiones comparten máquina y condiciones ambientales. Se registra la carga global durante cada serie de pares. El remuestreo no corrige deriva sistemática ni demuestra representatividad en otro equipo.

La mediana de la sobrecarga calculada como en CI fue −0,09 %, con intervalo [−1,98 %, +1,88 %]. Ninguna de las nueve sesiones superó el 5 %. La mediana de las nueve medianas pareadas fue −0,35 %, con intervalo [−1,85 %, +0,78 %]. Las parejas individuales oscilaron de −31,33 % a +45,76 %. Cuando A se ejecutó primero la mediana pareada fue +2,31 %, y cuando B se ejecutó primero fue −1,31 %. La CPU global durante las series varió entre 5,0 % y 17,5 %. Estos resultados explican por qué se publica el orden de ejecución junto a los tiempos. No permiten atribuir los dos excesos históricos de 8,78 % y 5,92 % a una causa concreta.

Un valor negativo no demuestra una aceleración. Se conservan todos los valores, incluidas las superaciones puntuales. El diagnóstico no sustituye la prueba de CI ni modifica su umbral. [Tiempos por pareja y entorno](evidencia/repeticiones232/observer.json).

### Koopman · condición F34

Se usaron 60 registros de 8 001 muestras float64 a 10 kHz. Cada trabajador prepara el estado en el prefijo de 3 000 muestras y comprueba la predicción de calentamiento contra #209. Se exige la misma máscara, tolerancia absoluta 10⁻⁸ Hz y relativa 10⁻¹⁰. Las cinco rondas se envían en permutaciones reproducibles distintas de los mismos 60 bloques. El trabajador dueño de cada estado queda fijado por el resto del índice entre seis. Cada ronda termina antes de iniciar la siguiente. Las 300 repeticiones exigen igualdad exacta con la continuación de calentamiento, incluidos los huecos.

Las 300 continuaciones coincidieron sin deriva observada, sin pérdidas ni fallos. Preparación y calentamiento de los trabajadores tomaron 25,93 s. La mediana de las cinco rondas de 60 bloques fue 11,90 s, con mínimo 11,34 y máximo 12,01 s. La mediana de rendimiento fue 5,04 registros por segundo. Una continuación tardó 1,150 s de mediana por tarea, con extremos de 0,873 y 1,395 s. El pico muestreado del árbol fue 1 053 900 800 bytes. El CSV de las 300 mediciones ocupa 28 137 bytes. La carga media del sistema durante el intervalo de medición fue del 33,0 %.

El entorno usó Windows 11 en un Core Ultra 9 185H con 22 procesadores lógicos, Python 3.13.9, NumPy 2.5.5 y un hilo BLAS. La prueba se ejecutó tras la campaña completa. Las mediciones de estas dos cargas cortas están separadas de la ejecución de doce procesos del panel.

El cronómetro de una tarea abarca la copia del estado, las 5 001 muestras restantes y la concatenación. La pared de cada ronda incluye envío, sincronización, comprobación posterior y transferencia entre procesos. El reparto fijo puede dejar trabajadores ociosos. La suma de tiempos por tarea incluye solape. La memoria es la suma de RSS muestreada del árbol de procesos y puede contar páginas compartidas varias veces. La generación del prefijo, la compilación y el arranque no forman parte de las rondas calientes.

[Resumen y forma de datos](evidencia/repeticiones232/summary.json) · [300 mediciones](evidencia/repeticiones232/rounds.csv).

## Reproducción

Usar un entorno con el extra `panel`, el repositorio P03 de confianza y la campaña #209 verificada. Cada nombre de salida debe estar libre. Mantener un hilo por biblioteca matemática y registrar otras cargas concurrentes.

```sh
python -m scripts.observer232 --output observer.json
python -m scripts.interleave232 --paper-repo PATH_P03 --baseline artifacts/209/run --workers 6 --output rounds
python -m pytest tests/test_observer232.py tests/test_interleave232.py tests/test_profile232_production.py
```

## Qué ocurre dentro de los métodos de descomposición

El perfil de Python no ve todas las operaciones que Numba lleva al código nativo. Para contar las llamadas observables se repitió F34, bloque 0, sin JIT en otro intérprete y con un solo hilo numérico. Se conservaron las máscaras y la deriva máxima respecto al panel compilado fue 2,45 × 10⁻¹² Hz o menor. [Recuento y tiempos instrumentados](evidencia/repeticiones232/solver232.json).

| Método | Tamaño de la matriz SVD | SVD | Mínimos cuadrados | Autovalores | Tiempo dentro de SVD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prony | 166 × 168 | 767 | 767 | 767 | 2 384 ms |
| Koopman | 125 × 125 | 800 | 0 | 800 | 1 175 ms |
| ESPRIT | 83 × 85 | 784 | 784 | 784 | 538 ms |

Las 2 351 llamadas a SVD dominan los tiempos de las tres operaciones observadas en este control. Los tiempos incluyen el despacho de NumPy, con JIT desactivado. Las cifras no miden las rutinas compiladas. No se suman al perfil de producción. Antes de reemplazar el solver de Prony, comparar salidas y máscaras con los mismos casos degenerados y fallos históricos.

```powershell
$env:NUMBA_DISABLE_JIT = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
python -m scripts.solver232 --paper-repo PATH_P03 --baseline artifacts/209/run --output solver232.json
```

Ejecutar en una sesión dedicada y cerrarla después de la prueba para no mezclar el modo sin JIT con las mediciones compiladas.
