# Aceleración de Monte Carlo en el piloto IBR

15 de diciembre de 2026 · [Diseño del motor](MOTOR.md) · [CPU](evidencia/cpu-ibr.json) · [GPU](evidencia/opencl-ibr.json) · [Corredor](../../src/openfreqbench/runners/ibr_parallel.py)

**Decisión.** Conservar el SDK Python y los dos núcleos C++17. Usar cuatro trabajadores de CPU para el barrido corto y ensayar cuatro u ocho para lotes grandes en este equipo. El SDK general conserva su ruta de referencia. Rust puede implementar la misma interfaz de bloques, pero no se midió una versión Rust. La evidencia aquí compara dos formas de programar el mismo cálculo C++ y una implementación experimental del EKF en OpenCL.

## Cómo ejecutar

Desde la raíz con el entorno local y la [biblioteca compilada](MOTOR.md#reproducir-desde-la-raíz-en-powershell). Usar una carpeta de salida nueva.

```powershell
$py = '.\.venv-ofb\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path src).Path
$lib = (Resolve-Path build/native/ofb_kernels.dll).Path
& $py -B examples/paired_ibr.py --library $lib --workers 4 --runs 8
& $py -B examples/paired_ibr.py --library $lib --workers 8 --runs 1000 --bundle build/native/mi-lote
& $py -B examples/paired_ibr_report.py build/native/mi-lote
& $py -B scripts/benchmark_ibr_cpu.py --library $lib
```

Al omitir `--workers` con `--library` se obtiene la ruta C++ secuencial original. Al omitir ambas opciones se usa Python. `--workers` solo se admite para esta pareja nativa del ejemplo. El valor 0 de los datos de medición identifica el control y no es una opción de la CLI.

## Qué se midió

Intel Core Ultra 9 185H, 16 núcleos, 22 procesadores lógicos. Windows 11, Python 3.13.9 y NumPy 2.4.3. Misma DLL en todas las rutas CPU. Se conserva la precisión float64. La comparación es local y depende de la carga y política energética del equipo.

`IBR_Fault_v1` a 60 Hz, 10 kHz, 1,6 s, semilla maestra 42 y dos métodos de Q1 con parámetros predeterminados. Las realizaciones cambian solo en ruido aditivo. En cada barrido se crea el escenario, se resuelven las semillas, se construyen las señales y se entregan las dos trazas, máscaras, huellas de entrada y seis puntuaciones por semilla. Se incluye crear y cerrar los trabajadores. Las comprobaciones de equivalencia, carga de la DLL, importaciones, compilación, escritura y figuras quedan fuera del cronómetro.

| CPU | 8 semillas, mediana | p10 a p90 | 1.000 semillas, mediana |
|---|---:|---:|---:|
| C++ secuencial anterior | 15,765 ms | 12,750 a 17,096 ms | 1.574,40 ms |
| Lote con 1 trabajador | 9,095 ms | 8,800 a 9,664 ms | Sin medir |
| Lote con 2 trabajadores | 7,003 ms | 6,382 a 7,747 ms | Sin medir |
| Lote con 4 trabajadores | **5,901 ms** | 5,424 a 6,362 ms | 474,01 ms |
| Lote con 8 trabajadores | 6,113 ms | 5,506 a 6,730 ms | **460,50 ms** |

[Protocolo ejecutable](../../scripts/benchmark_ibr_cpu.py). Una ronda inicial excluida, orden rotatorio y 30 repeticiones para la carga corta. Se materializan los ocho pares. Para mil semillas se consumen todos los resultados en flujo y se hacen tres repeticiones por configuración. La mejora observada fue de 2,67× y 3,42× respectivamente. La diferencia entre cuatro y ocho trabajadores en la carga larga es pequeña y corresponde a tres repeticiones. No generalizar un óptimo de hilos. El barrido original de [15,97 ms](evidencia/motor-q1.json) procede de otra sesión. Los factores usan los controles concurrentes de esta tabla.

### Por qué baja el tiempo

1. **Preparación compartida.** En el perfilado local inicial, generar y validar los ocho casos ocupó unos 9 ms. Los dos núcleos aislados sumaron unos 4,45 ms. Son medidas exploratorias separadas. La ruta nueva prepara una vez por barrido la forma de onda sin ruido, rejilla, referencia, límites de ventanas y prefijo SHA-256 del tiempo.
2. **Trabajo independiente.** Cada semilla obtiene su propio generador NumPy, ruido, tensión, huella y estado de los filtros. Ambos métodos ven la misma tensión. Los hilos procesan distintas semillas. El EKF conserva el orden de todas las muestras. Ningún estimador recibe la referencia.
3. **Memoria acotada.** El corredor permite hasta dos casos en vuelo por trabajador y limita el número de trabajadores a las realizaciones y CPU lógicas disponibles. Las aperturas de lote conservan el orden de `SeedSchedule`. El consumo en flujo evita retener todas las trazas. Materializarlas con `list` sí consume memoria proporcional al total. La lista de semillas sigue creciendo con el tamaño del estudio.
4. **Métrica compartida.** Las dos rutas evalúan las mismas ventanas y cobertura. La optimización depende de que la única variación sea el ruido. Un escenario que sortea la severidad, fase, instante o frecuencia requiere agrupar por parámetros físicos idénticos o volver a generar. Por eso se rechazan otros tipos de escenario.

La validación del benchmark cotejó las mil realizaciones con cuatro y ocho trabajadores contra el control. Hubo igualdad exacta de identificadores, tiempos, tensiones, referencias, SHA-256, frecuencias estimadas, máscaras, estados, cobertura, RMSE y picos. En la exportación de mil semillas, `windows.csv`, `first.npz`, `paired.json` y `diagnostic.png` también coincidieron byte por byte con la demostración secuencial anterior. El manifiesto añade los trabajadores solicitados. Esta prueba controla reproducibilidad numérica. Los problemas científicos de LKF y del residuo prefalla del EKF siguen su revisión independiente.

## Prueba de GPU separada

Se ensayó **solo EKF_Freq** en la Intel Arc local, controlador 32.0.101.9033, OpenCL 3.0 y PyOpenCL 2026.1.5. El controlador informó soporte de doble precisión mediante `cl_khr_fp64` y `CL_DEVICE_DOUBLE_FP_CONFIG`, consultados con los identificadores de [Khronos](https://raw.githubusercontent.com/KhronosGroup/OpenCL-Headers/main/CL/cl.h). El [kernel diagnóstico](../../scripts/probes/ekf_fp64.cl) usa una ejecución independiente por semilla y 16.000 pasos secuenciales en cada una. Se desactivó la contracción de operaciones. Las señales ya estaban generadas.

| Señales | C++ con 4 hilos | Solo kernel GPU | GPU incluyendo reorganización, transferencias y lectura |
|---|---:|---:|---:|
| 8 | 2,04 ms | 68,13 ms | 71,01 ms |
| 128 | 19,46 ms | 67,08 ms | 100,36 ms |
| 512 | 77,17 ms | 106,16 ms | 268,43 ms |

Medianas de nueve repeticiones alternadas tras una inicial, con grupo de CPU abierto y programa GPU compilado. Se comprueban todas las salidas. Las máscaras coinciden y la mayor diferencia es 1,57 × 10⁻¹³ Hz o menor. El tiempo de dispositivo forma parte del tiempo total GPU. El resultado aplica a esta implementación, controlador, precisión y tamaños. Conservar la prueba como diagnóstico opcional. Una propuesta futura de GPU debe medir la carga real incluyendo transferencias, soporte de precisión y validación.

[Comparador OpenCL](../../scripts/benchmark_ibr_opencl.py). La dependencia opcional se instaló bajo `build/ofb-opencl`, fuera del SDK. Para repetir en este equipo desde una sesión con las variables del bloque anterior se puede usar lo siguiente.

```powershell
$env:PYTHONPATH = "$env:PYTHONPATH;$((Resolve-Path build/ofb-opencl).Path)"
& $py -B scripts/benchmark_ibr_opencl.py --library $lib
```

Para seguir reduciendo el tiempo, separar la latencia de una petición corta del rendimiento por semilla de un estudio largo. Una siguiente prueba debería medir grupos de hilos persistentes y procesamiento SIMD de varias semillas, con los mismos tiempos de entrada y salida y la misma exigencia de paridad. Evitar prometer tiempos inferiores a un milisegundo hasta demostrarlo.
