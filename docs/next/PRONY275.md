# Prony · reutilización del historial y selección de polos

[Experimento #275](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/275) · [Perfil anterior](REVISION-PERFIL-05.md) · [Hoja de ruta](RUTA.md)

## Decisión

El método de referencia sigue siendo el Prony de P03, con selección por radio. Agrupar las señales por el historial compartido evitó un **12,88 % de las actualizaciones de Prony** según la reconstrucción del despacho. El planificador está disponible como experimento para reproducir el panel #209. Las rutas de factorización siguen en evaluación. El CLI, el catálogo, las máscaras y los resultados históricos se mantienen.

![Seis comparaciones pareadas del orden de ejecución y desacuerdos de frecuencia en los casos con ruido impulsivo](evidencia/prony275/prony.svg)

## Qué se comparó

- **Panel completo.** 40 condiciones principales y cinco controles, 60 bloques independientes y 16 estimadores. Son 2 700 registros y 43 200 combinaciones de método y registro, incluidas las dos excepciones históricas de ESPRIT. Los controles H01 y H02 contienen 6 001 muestras. Las otras 43 condiciones contienen 8 001. El generador utiliza la semilla 2091217, 10 kHz y una frecuencia nominal de 60 Hz. Se conserva la derivada regular de fase por la derecha, sin desplazar el tiempo.
- **Planificación.** La caché de cada proceso en #232 ya reutilizaba el último prefijo de 3 000 muestras de tensión de cada método costoso. La prueba agrupa, dentro del bloque, los casos largos con tiempos y tensiones idénticos byte a byte en ese tramo. Se copia el estado causal antes de continuar cada trayectoria. Los dos controles cortos se procesan íntegros. Las cachés se descartan entre bloques. El protocolo fija los tiempos de muestreo. Una caché indexada solo por tensión sería insuficiente para otros ejes temporales.
- **Integridad.** Antes de computar, se verifica el inventario completo de #232 contra una huella externa y se comprueban el adaptador, el entorno y los parámetros de P03. Después se contrastan identidad de señal, etiquetas de fallo, máscaras y valores finitos de los 16 métodos. La tolerancia histórica es 10⁻⁸ Hz absolutos más 10⁻¹⁰ relativos. Además se exige igualdad numérica exacta de las frecuencias válidas de Prony para contabilizar el panel como equivalente.
- **Máquina.** Windows 11, Intel Core Ultra 9 185H, 16 núcleos y 22 procesadores lógicos. Python 3.13.9, NumPy 2.5.5, SciPy 1.18.1, Numba 0.68.1. Dos bibliotecas OpenBLAS, con un hilo por proceso en el panel. El análisis de factores varía el presupuesto por separado.

## Panel de producción

| Métrica | Perfil #232 | Casos agrupados |
| --- | ---: | ---: |
| Registros comprobados | 2 700 | 2 700 |
| Trabajadores | 12 | 12 |
| Tiempo de pared de los trabajadores | 1 601,31 s | 1 374,47 s |
| Tiempo de Prony acumulado entre procesos | 10 259,92 s | 8 873,37 s |
| Prefijos calculados, inferidos | 1 303 | 480 |
| Actualizaciones de Prony, inferidas | 1 705 941 | 1 486 200 |
| Fallos de método | 2 | 2 |

Se observaron 226,85 s menos en la fase de cálculo, una diferencia del 14,17 %. El ensayo agrupado tardó en total 1 485,19 s, incluidos 44,20 s de preparación y 66,43 s de validación. El tiempo acumulado para planificar los grupos fue de 1,87 s dentro de los procesos. La [segunda lectura independiente de los archivos](evidencia/prony275/recheck.json) confirmó 20 447 400 muestras válidas de Prony y una diferencia máxima de **0 Hz** en el panel. Coincidieron las huellas de los 2 700 archivos NPZ. Los dos fallos conservados fueron `ValueError` de ESPRIT en N03-14 y N03-47.

La diferencia entre ambos tiempos de pared es descriptiva. Las ejecuciones se realizaron en momentos distintos y compartieron la máquina con otras tareas. El orden afecta también a Koopman y ESPRIT. La compilación, el estado térmico y la carga de fondo pueden variar. El tiempo acumulado de los procesos se solapa y no se suma al tiempo de pared.

La reconstrucción usa la [asignación original por proceso](evidencia/perfil232-produccion-tiempos.csv) y el orden de envío del perfilador. Cada proceso consume una tarea a la vez. Las actualizaciones empiezan en el índice 339, con paso 10. Cada prefijo largo aporta 267, cada continuación 500 y cada registro corto 567. Para P prefijos calculados, el total es `60 × (43 × 500 + 2 × 567) + 267 × P`. Se pasa de 1 303 a 480 prefijos. Con una matriz de Hankel de 166 × 168 en float64, las 219 741 actualizaciones evitadas equivalen a 49,03 GB decimales de escrituras lógicas. El tráfico físico de memoria y las asignaciones internas de LAPACK quedan fuera de esa cuenta.

## Medición pareada

El orden agrupado fue más rápido en los seis pares. La mediana del cociente de tiempos original/agrupado fue **1,146×**, con valores entre 1,076× y 1,157×. Las medianas de cada brazo por separado fueron 8,02 s y 7,20 s. El cociente de dos medianas y la mediana de los seis cocientes son estadísticas diferentes. Las 36 predicciones cronometradas coincidieron exactamente con la referencia guardada.

Se calentó el método en el bloque 59. En los bloques 00 a 05 se alternó el orden AB y BA. Cada ensayo arranca con la caché vacía. La medida incluye la generación adicional que necesita el planificador. La lectura de los registros, la compilación inicial y la verificación posterior quedan fuera del intervalo cronometrado. El conjunto F25, F26 y F27 se eligió para interrumpir una historia reutilizable. Es un caso favorable al agrupamiento. La estimación para una señal aislada no comparte ese historial.

## Factorización y memoria

| Ruta | 64 actualizaciones, 1 hilo | 64 actualizaciones, 2 hilos | Fuera de tolerancia en N03-14 | Fuera de tolerancia en N03-47 |
| --- | ---: | ---: | ---: | ---: |
| SVD NumPy | 236,7 ms | 303,3 ms | 272 | 600 |
| SVD SciPy | 220,7 ms | 262,0 ms | 0 | 0 |
| Gram y autovectores | 120,2 ms | 164,7 ms | 1 142 | 1 560 |

Los tiempos son medianas con vista y espacio de trabajo reutilizado. Con un hilo, cambiar a asignación por ventana dio 215,9, 226,4 y 122,1 ms, respectivamente. El efecto de reutilizar memoria varió según el solver. En F34-00, H01-00 y H02-00 las tres rutas conservaron las frecuencias dentro de tolerancia. En las dos trazas de ruido impulsivo, de 7 662 muestras válidas cada una, Gram llegó a desviarse 1,76 mHz. La ruta SciPy coincidió exactamente con la frecuencia de P03 en las cinco trazas a un hilo. Las muestras mantenidas entre actualizaciones no son observaciones independientes.

En el primer ensayo instrumentado con SVD NumPy, un proceso y un hilo, el tiempo de pared fue de 3,72 s en frío y 3,06 s en caliente. Transcurrieron 0,56 s hasta iniciar el cálculo. La entrada serializada de prueba ocupó 64 146 bytes. Cada pasada sobre F34 ejecutó 767 descomposiciones y escribió 171 120 768 bytes lógicos en la matriz de Hankel. Los 12 ensayos utilizaron todos los procesos solicitados tanto en frío como en caliente. Las 144 mediciones cortas pasaron la comprobación frente a F34. Esa prueba aislada no detectó las divergencias de N03.

Se usaron 64 actualizaciones de F34-00 con finales de ventana entre los índices 2689 y 3319, 32 antes del evento y 32 después. Los seis recorridos alternan uno y dos hilos BLAS y el orden de vista y copia. El espacio de trabajo se reutiliza o se crea por ventana. Los tiempos cortos incluyen construcción de la salida y excluyen verificación. Cada combinación de procesos e hilos cuenta además con una ronda fría y una caliente **instrumentadas** sobre F34-00 completo. Una sola pareja por configuración es insuficiente para recomendar un presupuesto. Las mediciones incluyen creación del proceso, entrega y retorno. La prueba independiente de serialización con pickle es orientativa.

El diagnóstico registra llamadas, formas, escrituras lógicas, copias observables desde Python y una calibración de llenado. Puede haber solapamiento entre categorías. El radio de un polo no mide la amplitud física de la señal. Las trazas de #209 conservan frecuencia y disponibilidad. El cotejo directo de radios se limita a las ventanas sintéticas que se pasan al núcleo compilado.

## Pruebas que impiden sustituir el método

| Entrada de 333 muestras | P03 compilado | SVD NumPy | SVD SciPy | Gram |
| --- | ---: | ---: | ---: | ---: |
| 60 y 83 Hz | 60 Hz | 83 Hz | 60 Hz | 83 Hz |
| 60 y 92 Hz | 60 Hz | 92 Hz | 60 Hz | 92 Hz |
| 60 y 105 Hz | 105 Hz | 60 Hz | 105 Hz | 60 Hz |
| Límite de 120 Hz | 120 Hz | Sin salida | 120 Hz | Sin salida |
| Tono de 60 Hz con amplitud 10⁻¹⁹⁰ | 60 Hz | 60 Hz | 60 Hz | Sin salida |

La tabla recoge esta máquina Windows. En la primera [ejecución en Linux](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/51495772086/job/159142198793), SciPy admitió el tono de 10 Hz, descartó el de 120 Hz y eligió 83 Hz en la primera mezcla. La prueba portable contrasta las frecuencias de las raíces con los tonos conocidos y exige que se seleccione la raíz admisible de mayor radio en esa ejecución. Una prueba separada compara los resultados archivados de Windows contra su núcleo P03 compilado.

Las mezclas usan cosenos de igual amplitud. Una perturbación numérica pequeña puede alterar el orden de polos de radios casi iguales. Formar la matriz de Gram eleva al cuadrado los valores singulares y puede perder información con amplitudes extremas. El tono diminuto es una prueba numérica deliberada. Las frecuencias de la tabla están redondeadas a Hz enteros.

La señal con hueco de tensión utiliza la ventana `[1737:2070]` de la prueba #251. Cambiar el selector por radio por el de potencia ajustada elige otro polo. Aunque el valor esté más cerca de 60 Hz, corresponde a otro estimador. Se comprueban también umbrales de rango, pérdida de muestras, dependencia de datos futuros, mezcla de tonos y ausencia de señal. Estos experimentos usan señales sintéticas. No demuestran exactitud en campo, certificación de PMU ni superioridad universal de un solver.

## Reproducción

Se necesita un entorno con `pip install -e ".[panel]"`, un checkout de P03 con la revisión `1f0a249989574fd7be402192597ed5a9b46ab220` y una campaña verificada generada por el [perfilador #232](../../scripts/profile232_production.py). La huella publicada identifica exactamente el inventario de esta ejecución. Para otra campaña, conservar su huella verificada por separado y declarar el cambio de referencia. Los comandos requieren directorios de salida nuevos. En PowerShell, desde la raíz del proyecto, defina `$camp` y `$paper` con las dos rutas locales.

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$sha = "9b89856538a282ca190115a915c001d53599fd276ee9befe3f0a1bf2dff3bb92"
$common = @("--baseline", $camp, "--expected-sha256", $sha)
python -m scripts.prony_prefix275 @common --paper-repo $paper --workers 12 --full --output run/grouped
python -m scripts.reduce_prony275 --grouped run/grouped --output run/panel.json
python -m scripts.instrument275 @common --output run/diagnostic
python -m scripts.paired_prony275 @common --paper-repo $paper --output run/paired.json
python -m scripts.bench275 @common --repetitions 6 --output run/solver.json
python -m scripts.plot_prony275 run run/prony.svg
```

[Panel y procedencia](evidencia/prony275/panel.json) · [Seis parejas](evidencia/prony275/paired.json) · [Solvers y procesos](evidencia/prony275/solver.json) · [Instrumentación](evidencia/prony275/instrumentation.json) · [Contraejemplos](evidencia/prony275/paired.poles.json)

Para revisar las cifras sin repetir las descomposiciones, ejecutar `python -m scripts.reduce_prony275 --grouped docs/next/evidencia/prony275 --output panel-verificado.json` y comparar su contenido con el resumen publicado. La reducción consume los [tiempos por registro](evidencia/prony275/timings.csv.gz), la [auditoría individual](evidencia/prony275/audit.json.gz) y el [resumen del ensayo](evidencia/prony275/summary.json). El repositorio conserva una [copia del script cronometrado](evidencia/prony275/prony_prefix275.py.gz) con la huella indicada en `script_sha256`. Tras el ensayo se reforzaron las comprobaciones de dimensiones, tiempos, referencia, datos no finitos y sobrescritura. La segunda lectura usó esos controles. El código de los estimadores permaneció intacto.
