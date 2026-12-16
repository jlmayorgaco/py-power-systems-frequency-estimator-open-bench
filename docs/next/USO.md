# OpenFreqBench · primer estudio reproducible

[Arquitectura](PLAN.md) · [Receta editable](../../examples/paired_ibr.yaml) · [Motor de CPU](MOTOR.md) · [Próximos cambios](README.md)

La pregunta del piloto es cómo cambia el error de dos estimadores en los primeros ciclos y en la recuperación de una falla. Cada semilla genera una señal de tensión. `ZeroCrossing` y `EKF_Freq` usan exactamente las mismas muestras. El evaluador conserva la referencia y registra la validez de cada predicción.

## 1. Ejecutar desde la raíz del repositorio

Con Docker Compose, la construcción descarga dependencias y compila C++17. Después, el contenedor trabaja sin red, con un usuario sin privilegios y con el directorio `examples/` en modo de solo lectura. Se utiliza la CPU del equipo local. Los resultados quedan en `artifacts/`.

```sh
docker compose build ofb
docker compose run --rm ofb study plan examples/paired_ibr.yaml --runs 32 --workers 4
docker compose run --rm ofb study run examples/paired_ibr.yaml --runs 32 --workers 4 -o artifacts/primer-estudio
docker compose run --rm ofb study verify artifacts/primer-estudio
docker compose run --rm ofb study report artifacts/primer-estudio --window-ms 50 -o artifacts/ventana-50
```

Abre `artifacts/primer-estudio/report/index.html` y `artifacts/ventana-50/index.html`. El segundo informe usa las mismas predicciones y cambia la ventana intermedia de 100 a 50 ms. La carpeta de salida de cada ejecución debe ser nueva. Si el proceso falla antes de finalizar, el destino queda libre. No hay reanudación parcial en esta ruta.

En Linux, si el montaje impide escribir, crea antes `artifacts/` con tu usuario y añade `--user "$(id -u):$(id -g)"` después de `--rm`. Para cambiar parámetros desde Docker, duplica la receta en `examples/` desde el equipo anfitrión.

## 2. Usar la instalación local de Windows

Usa Python 3.10 o superior. En un entorno ya preparado puedes omitir la creación e instalación.

```powershell
python -m venv .venv-ofb
.\.venv-ofb\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv-ofb\Scripts\ofb.exe study init mi-estudio.yaml
.\.venv-ofb\Scripts\ofb.exe study plan mi-estudio.yaml --engine python
.\.venv-ofb\Scripts\ofb.exe study run mi-estudio.yaml --engine python -o artifacts/local-python
.\.venv-ofb\Scripts\ofb.exe study verify artifacts/local-python
Start-Process .\artifacts\local-python\report\index.html
```

Para usar el motor nativo desde una terminal de desarrollo de Visual Studio con `cl` disponible, ejecuta lo siguiente.

```powershell
.\.venv-ofb\Scripts\python.exe scripts/build_native.py --compiler cl
$env:OFB_NATIVE_LIBRARY = (Resolve-Path build/native/ofb_kernels.dll).Path
.\.venv-ofb\Scripts\ofb.exe study run mi-estudio.yaml --engine native --workers 4 --runs 32 -o artifacts/local-cpp
.\.venv-ofb\Scripts\python.exe -m pytest tests
```

El modo `auto` escoge C++ al recibir una biblioteca mediante `--library` o `OFB_NATIVE_LIBRARY`. Sin ella usa Python con un trabajador. Una biblioteca explícita inválida falla en la ruta nativa. Usa únicamente binarios propios o de confianza. El YAML nunca elige una biblioteca ejecutable. El límite de trabajadores se ajusta a la cantidad de ensayos y CPU disponibles.

## 3. Definir un experimento

`study plan` valida el YAML, completa valores predeterminados, calcula semillas y muestra las evaluaciones previstas. Usa los mismos argumentos al planificar y ejecutar. La receta incluida define 3 semillas de demostración. Con 32 se esperan 64 predicciones de series temporales y 192 filas de puntuación para las tres ventanas.

El ejemplo utiliza 10 kHz durante 1,6 s a 60 Hz. A los 0,5 s combina una caída a 0,75 pu, un salto de fase de +45°, una componente continua inicial de 0,15 pu con constante de 30 ms y una rampa de −2 Hz/s durante 1 s. Solo cambia el ruido de medición, con desviación de 0,005 pu. La referencia de frecuencia sigue la parte regular de la fase. El salto angular se modela como una discontinuidad.

Para ensayar un escalón de 60 a 59 Hz, sustituye las entradas `mode` y `rocof_hz_s` de `scenario.parameters` por estas tres líneas. Usa otra carpeta de salida.

```yaml
    mode: step
    rocof_hz_s: null
    post_hz: 59
```

El esquema v1 está acotado al par Q1 y a `IBR_Fault_v1`. Usa `ofb list` y `ofb run examples/quick_smoke.yaml --dry-run` para explorar las suites generales, que tienen un formato distinto. La equivalencia con P03 se revisa [método por método](P03-CATALOGO.md).

## 4. Interpretar el informe

| Archivo o indicador | Cómo usarlo |
|---|---|
| `evidence/plan.lock.json` | Revisar parámetros efectivos, orden de métodos, protocolo, semillas y motor elegidos. |
| `evidence/manifest.json` | Consultar versiones, huellas SHA-256, identidad de la señal, predicciones y evaluaciones. |
| `evidence/traces/<semilla>.npz` | Leer tiempo en segundos, tensión en pu, referencia en Hz, salidas y máscaras con `numpy.load(..., allow_pickle=False)`. Con la receta incluida, cada archivo ocupa unos 674 kB. |
| `report/windows.csv` | Inspeccionar por método y ventana la cobertura, estado, RMSE y pico absoluto en Hz. Los huecos se conservan como ausencias. |
| `report/diagnostic.png`, `.pdf` y `.svg` | Los dos primeros paneles muestran la primera semilla. El último resume todas las parejas válidas. |
| `report/window_analysis.csv` y `paired.json` | Comparar mediana y percentiles 5 y 95, que describen dispersión entre ensayos. |
| `report/analysis.json` | Consultar la media pareada, su intervalo bootstrap del 95 %, los conteos, el protocolo aplicado y las huellas del informe. |

La diferencia es **RMSE del EKF menos RMSE del cruce por cero** dentro de cada pareja. Un valor negativo favorece al EKF. Comprueba si cambia de signo entre el primer ciclo, los primeros 100 ms y el intervalo de 150 a 500 ms. Las dos primeras ventanas se solapan. Solo se puntúa una ventana completa con referencia y predicción válidas en todas sus muestras.

El bootstrap usa 2.000 remuestreos por semilla con semilla de análisis 42. Comprueba cuántas parejas son elegibles antes de interpretar el intervalo. Los intervalos describen este evento y esta distribución de ruido. Una muestra pequeña puede ser inestable. Se requiere un protocolo independiente para evaluar conformidad PMU.

`study verify` controla la integridad de las trazas, identidades y el informe original. Los hashes ayudan a detectar modificaciones accidentales. La autoría y la réplica independiente requieren controles adicionales. Cambiar la señal o un método exige volver a simular. Para cambiar solo la ventana usa `study report` y comprueba en el CSV que se conserva `prediction_id` y cambia `evaluation_id`.

## 5. Probar un algoritmo propio

### Python

El ejemplo [my_estimator.py](../../examples/my_estimator.py) funciona con el estudio del paso 1 y una instalación local. Cambia `estimate(t_s, v_pu)` y asigna un identificador propio con versión. Recibirás dos vectores del mismo tamaño, con tiempo en segundos y voltaje en pu. Devuelve un vector de frecuencia en Hz o una pareja de vectores `(frecuencia_hz, mascara_booleana)`. Cada resultado debe corresponder al mismo instante de la entrada. Los valores no finitos se consideran ausentes.

```powershell
.\.venv-ofb\Scripts\python.exe examples/my_estimator.py artifacts/primer-estudio artifacts/mis-predicciones artifacts/mi-comparacion
Start-Process .\artifacts\mi-comparacion\index.html
```

El ejemplo usa la fase de Hilbert y una derivada centrada de 20 ms. Lee muestras posteriores al instante informado y solo sirve como ejemplo fuera de línea. Este adaptador ejecuta código local de confianza. Para intercambiar únicamente mediciones y resultados se puede usar CSV.

### MATLAB, C++ o Rust

```sh
docker compose run --rm ofb study inputs artifacts/primer-estudio -o artifacts/entradas
```

Cada archivo `<semilla>.csv` incluye únicamente las columnas `signal_sha256,t_s,v_pu`. Mantén el mismo nombre de archivo en la carpeta de predicciones y genera una fila por muestra con el encabezado exacto `signal_sha256,t_s,frequency_hz,valid`.

- Conserva la huella y el texto de cada tiempo original. Si vuelves a imprimir tiempos, conserva suficiente precisión para recuperar el mismo número de 64 bits.
- Usa UTF-8, coma como separador, punto decimal y `1` para una frecuencia válida. Para muestras sin estimación escribe `0` en `valid` y deja la frecuencia vacía.
- Usa una carpeta por versión del método. Las semillas ausentes se contabilizan si hay al menos un archivo válido. Se rechazan archivos de semillas ajenas, tiempos duplicados, filas faltantes o huellas incompatibles.

Una vez generados los archivos, invoca la comparación. El ejemplo Python también genera archivos compatibles, por lo que puedes volver a leerlos con este comando y su identificador real.

```sh
docker compose run --rm ofb study compare artifacts/primer-estudio --predictions artifacts/mis-predicciones --method HilbertSG20ms-v1 -o artifacts/comparacion-csv
```

Abre `artifacts/comparacion-csv/index.html`. Aquí la diferencia es **RMSE del candidato menos RMSE de cada método base**. Se comparan los mismos ensayos, sin volver a generar voltajes ni ejecutar los métodos base. `windows.csv` conserva las filas observadas. `comparison.json` registra las huellas de origen, semillas ausentes, cobertura y remuestreo. Conserva los CSV de entrada junto con la versión de tu algoritmo para poder repetir el análisis. La comparación externa describe precisión fuera de línea. No demuestra ejecución causal ni latencia de reporte.


## Piloto de seis métodos y ocho familias

Ejecuta [el piloto](pilot.md) en ambos modos, con la misma receta. Conserva por
separado los archivos de entrada y genera una matriz de 48 celdas para revisión.

```sh
ofb pilot report artifacts/pilot-eligible-v1.json artifacts/pilot-exploratory-v1.json -o artifacts/verified-pilot
python scripts/pilot_window_contrast.py --help
```

Abre `verified-pilot/index.html` o analiza `results.csv`. Tres ejecuciones con
la misma señal determinista no aportan tres realizaciones independientes.
El [contraste de ventanas](study/frequency-step.md) usa 16 semillas con ruido
distinto, dos signos y dos ventanas. Es una prueba exploratoria separada.
Los [perfiles de PMU](profiles/pmu.md) documentan qué falta para aplicar un
criterio normativo.


## Repetir los controles desde el repositorio

Usa carpetas de salida nuevas. La demostración genera el informe local y las
tablas. El ejemplo de la red descarga los insumos públicos descritos en la
[guía de OpenDSS](../guide/dev/ieee13.md).

```sh
python -m pip install -e ".[tables,opendss]"
python examples/demo.py --output artifacts/demo
python scripts/evaluate_stability.py --output artifacts/stability
python scripts/ieee13_case.py --output artifacts/regulator
```

En `artifacts/stability/report.md` mira las siete lecturas de cada combinación
en `report.json` si el error de pendiente es pequeño y el de frecuencia es
grande. A 10 dB, RLS entrega 80 Hz en las siete lecturas de una señal de 60 Hz.
El error de pendiente vale cero aunque el error de frecuencia sea de 20 Hz.

El [ensayo híbrido](validation/hybrid_experiment.md) se reproduce con
`python scripts/study_hybrid.py`. El script escribe
`artifacts/hybrid-study/results.json` con las mismas semillas. Guarda una
copia antes de repetirlo. Repetir las semillas sirve para reproducir las
cifras y no aporta nuevas observaciones independientes.
