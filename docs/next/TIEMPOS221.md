# Validación temporal 221

## Protocolo registrado

El [protocolo](protocols/timing221.json) se registró antes de puntuar las semillas confirmatorias. Su SHA-256 es `7d8daecdacff14204948ca6056909691ee818d1bdb216495e41c3a04c5434129`. La identidad del programa `scripts/timing221.py` es `93a2203c7b021b841b9d5590f8e4f76dec7cd961bb2bfda283a5116933f1b1a5`. Se conserva el contenido con finales de línea LF.

Se exploraron las semillas 1000–1002 y se evaluaron 50000–50059. Cada señal de 400 muestras a 1 kHz contiene una frecuencia modulada y una rampa, con ruido gaussiano de tensión. Los tres métodos reciben las mismas muestras. El estimador interpola cruces ascendentes y calcula la frecuencia del último intervalo. Su instante físico es el punto medio de los dos cruces. La emisión se programa en una rejilla de 10 ms. El control retenido conserva la primera salida y su instante físico. El control demorado añade 20 muestras a la emisión.

Cada registro contiene el instante físico, la frecuencia y el índice de emisión. En cada punto de la rejilla desde 50 ms se compara la última salida disponible con la frecuencia verdadera de ese instante. La edad se calcula desde el instante físico hasta el punto de evaluación. Se exige cobertura compartida de al menos 95 % en cada ensayo. Se promedian las diferencias de RMSE por ensayo. No se desplazan las salidas después de observarlas.

El reloj monotónico mide por separado la construcción del estimador y el bucle completo de procesamiento. La emisión usa el reloj de la señal simulada. El coste medido incluye iteración, actualización y almacenamiento de salidas.

## Resultados

| Presupuesto | Comparación | Cobertura mínima | Diferencia RMSE, Hz |
|---|---|---:|---:|
| 20 ms | Cruces − retenido | 0 % | Sin soporte |
| 20 ms | Cruces − demorado | 0 % | Sin soporte |
| 40 ms | Cruces − retenido | 0 % | Sin soporte |
| 40 ms | Cruces − demorado | 65,71 % | Sin soporte |
| 80 ms | Cruces − retenido | 11,43 % | Sin soporte |
| 80 ms | Cruces − demorado | 97,14 % | −1,00945 |

Se registraron cero fallos en 60 ensayos por entorno. La única tasa de reporte evaluada fue 100 Hz. Las demás tasas carecen de soporte experimental. El control retenido pierde cobertura al envejecer su primera salida.

| Entorno | Método | Inicialización mediana, ns | Bucle mediano, ns/muestra |
|---|---|---:|---:|
| Windows, Python 3.13.9 | Cruces | 1050 | 261 |
| Windows, Python 3.13.9 | Retenido | 800 | 218 |
| Windows, Python 3.13.9 | Demorado | 600 | 265 |
| Windows, Python 3.13.14 | Cruces | 900 | 185 |
| Windows, Python 3.13.14 | Retenido | 600 | 150 |
| Windows, Python 3.13.14 | Demorado | 500 | 188 |
| Linux, Python 3.10.22 | Cruces | 5546 | 436 |
| Linux, Python 3.10.22 | Retenido | 2164 | 336 |
| Linux, Python 3.10.22 | Demorado | 1623 | 399 |

Las cifras de coste son observaciones de estas ejecuciones y dependen del equipo y de su carga. El bucle se divide por 400 muestras antes de calcular la mediana entre ensayos.

## Reproducción

Desde la raíz del repositorio, con Python disponible y una carpeta de salida nueva.

```powershell
New-Item -ItemType Directory -Force artifacts/timing221 | Out-Null
python scripts/timing221.py explore artifacts/timing221/exploratory.json
python scripts/timing221.py confirm artifacts/timing221/confirmatory.json --lock docs/next/protocols/timing221.json --lock-sha256 7d8daecdacff14204948ca6056909691ee818d1bdb216495e41c3a04c5434129 --exploratory artifacts/timing221/exploratory.json
python -m scripts.verify_timing221 artifacts/timing221/confirmatory.json --lock docs/next/protocols/timing221.json --exploratory artifacts/timing221/exploratory.json
python -m pytest tests/test_timing221.py -q
```

El verificador estricto comprueba la huella congelada del protocolo y del programa, verifica por separado la exploración y la confirmación, y exige que la confirmación cite tanto esa inscripción como los bytes exactos del archivo exploratorio. También exige las semillas y tamaños registrados (3 exploratorios desde 1000; 60 confirmatorios desde 50000) y que ambos conjuntos de identidades no se solapen. `python scripts/timing221.py verify ...` solo comprueba la estructura y el recálculo interno de un resultado; no acredita su vínculo con el prerregistro.

Los archivos generados contienen las salidas, tiempos de ejecución, identidades de entrada, fallos y comparaciones. El SHA-256 del resultado Windows 3.13.9 fue `9a68e521b9caf66539bd5cbd3950e6bccc33a08194bae181b2791fda0bd68c21`. La repetición con Python 3.13.14 produjo `75049155456872ffd76d652cfcebf1537f72326016cb70966a3c06b9ef90c2f9`. Los tiempos de ejecución cambian en cada repetición.

En Linux se usó la imagen `openfreqbench:check310` con Python 3.10.22 y se regeneró la exploración local antes de confirmar con el mismo protocolo. La verificación del archivo exploratorio de Windows falló por diferencias de representación numérica entre bibliotecas matemáticas. La repetición Linux verificó sus propias identidades y produjo `1600c4c0746d878408c6548498356fbf3e01f44213e2bd74b691584cbf8fd5d3`. Las diferencias de RMSE y coberturas publicadas coincidieron en la precisión indicada.

## Límites

El ensayo usa una señal sintética, una tasa de reporte y un control demorado de 20 ms. El coste del bucle es una medida agregada de software y no establece latencia de hardware ni garantías de tiempo real. Los hashes permiten detectar cambios y verificar las salidas reproducibles. La fecha del registro depende de la evidencia externa del historial de GitHub. Los controles negativos cubren alteraciones de configuración, entradas repetidas, marcas temporales retrospectivas, fallos omitidos y presupuestos sin cobertura.
