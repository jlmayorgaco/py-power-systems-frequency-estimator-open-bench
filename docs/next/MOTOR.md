# Decisión de arquitectura · el motor de OpenFreqBench

15 de diciembre de 2026 · [Plan](PLAN.md) · [Catálogo](P03-CATALOGO.md) · [Experimentos y figuras](P03-FIGURAS.md) · [Mediciones](evidencia/motor-q1.json) · [CPU multinúcleo y GPU](ACELERACION.md)

**Rediseñar el flujo de extremo a extremo por etapas.** El SDK local Python conserva la interfaz de investigador, la orquestación y la referencia legible. C++17 procesa bloques completos en los métodos donde el coste lo justifica. Los datos guardados alimentan estadísticas y figuras. La web futura lee paquetes revisados. No se necesita una instancia EC2 para ejecutar ensayos.

## Qué cambia en el diseño

| Límite | Qué ocurre hoy | Siguiente cambio y prueba |
|---|---|---|
| Experimento | `run_registered_pairs` genera cada caso una vez para todos los métodos. El escenario actual solo cambia el ruido entre semillas. | `ExperimentSpec` fija generación, método, versión, ajuste, nominal, política de futuro, semillas y protocolo. Un plan inválido debe fallar antes de generar. NEXT-011 a 013. |
| Adquisición | `EventCase` preserva tensión, tiempo y referencia. La huella actual cubre tiempo y tensión. La adquisición simplificada de Q1 es distinta de la simulación y el remuestreo históricos. | Identidades independientes de señal y verdad. Conservar semilla, parámetros y referencia original o revisada. Verificar fase en interiores y tratar los saltos explícitamente. NEXT-008, 013 y 062. |
| Estimación | La fábrica inyectada elige `Method` escalar o `BlockMethod`. Ambos llegan a `Prediction`. La variante nativa devuelve frecuencia y validez. | Mantener compatibilidad de la CLI y un único evaluador. Admitir plugins Python y archivos externos. Campos de fase, amplitud, RoCoF y tiempos reales de entrega requieren nuevos contratos. NEXT-017, 020 a 023 y 028. |
| Monte Carlo | La referencia recorre semillas en orden. El ejemplo IBR permite lotes multinúcleo con `--workers`. La primera excepción interrumpe el piloto. Los originales del artículo siguen intactos. | Un caso por tarea con todos sus métodos. Semillas resueltas antes de planificar. Cola acotada, recogida en orden, registro de fallos y reanudación. No dividir en paralelo las muestras sucesivas de un filtro con estado. NEXT-015, 016, 018 y 019. |
| Coste | El piloto cronometra el barrido en memoria. | Separar la corrida científica y la de rendimiento. Medir muestras representativas por método, longitud, equipo y versión. Sin medición, el campo de coste queda ausente. NEXT-024 y 044. |
| Comparación | Hay tres ventanas, RMSE, pico y cobertura estricta. El ejemplo calcula diferencias por semilla. | `EvaluationProtocol` y `TraceStore` permiten recalcular reglas sobre predicciones archivadas. Separar intervalos de incertidumbre, dispersión entre ensayos y errores de cobertura. NEXT-025 a 030, 053 y 054. |
| Evidencia | El ejemplo conserva la primera traza y los resultados de todas las ventanas, y permite redibujar sin simulación. | `ReportModel` y tablas por panel alimentan HTML, figuras, LaTeX y el registro opcional. Las cifras incluyen versión, denominador, exclusiones y enlace al par. NEXT-031 a 036 y 065 a 069. |

### Frontera nativa implementada

`run_registered_pairs(..., method_factory=...)` resuelve los adaptadores fuera de la aplicación. Se puede inyectar una fábrica que seleccione por ID. La ruta Python sigue siendo la predeterminada. Si se elige explícitamente `NativeBackend`, cualquier ID o nominal no admitido produce error, sin sustitución implícita.

- `Method.create(fs_hz, nominal_hz)` entrega un estimador nuevo. `reset` y `update(v, timestamp)` definen la referencia escalar.
- `BlockMethod(name, backend, compute)` recibe una copia de tensión float64 de N muestras y las dos tasas públicas. La rejilla regular empieza en cero. Cada llamada reinicia el estado. Retorna N frecuencias y N booleanos. No recibe semilla, evento, referencia ni métricas. El acceso al registro completo exige comprobar causalidad antes de cualquier afirmación de tiempo real.
- [El adaptador](../../src/openfreqbench/adapters/native.py) carga una ruta local explícita mediante `ctypes`. [El núcleo](../../native/ofb_kernels.cpp) expone ABI C v1 con punteros prestados durante la llamada, longitud, fs, salidas float64 y uint8, y parámetros por método. Cero indica éxito. El llamador mantiene la memoria. Se comprueba la versión al cargar. Usar solo código y binarios de confianza.
- `ZeroCrossing` conserva filtro de cinco muestras, ambos sentidos de cruce y retardo. `EKF_Freq` expande las operaciones de matrices 2 × 2 de Q1 en escalares con actualización de Joseph, `q_omega=1` y `r=0.01`. Se admiten los valores por defecto y nominal de 60 Hz. No se compila el código Python del investigador. La referencia sigue siendo necesaria para detectar desviaciones.
- C++ permite reutilizar los arreglos NumPy y ejecutar una llamada por método y realización. La mejora observada incluye eliminar objetos por muestra y operaciones con matrices diminutas. No identifica cuánto proviene del lenguaje. Rust podría implementar el mismo contrato. Mantener dos núcleos nativos hoy duplicaría la revisión sin una ventaja medida. No se comparó Rust, Numba ni WebAssembly.

### Dónde se repite trabajo en P03

En `src/analysis/monte_carlo_engine.py`, `run_once` construye la señal para el método seleccionado, calienta la ruta de estimación, ejecuta el método y llama a `_measure_exec_time`. Esta última repite el pase completo `max(1, n_cost_reps)` veces. Tanto el corredor YAML como `full_mc_benchmark.py` fijan 20 por defecto mediante `BENCHMARK_N_COST_REPS`. ATLAS tiene otra configuración. Estos valores son predeterminados de código y pueden cambiar en una corrida histórica. Separar el perfilado evita repetir trabajo durante el cálculo de exactitud. Nunca rellenar m13 con un tiempo de otro entorno.

## Medición reproducible del piloto

Esta sección documenta la primera versión secuencial. El [segundo experimento](ACELERACION.md) bajó el barrido a 5,90 ms con cuatro trabajadores, conservando las salidas de los dos métodos. El comparador de GPU mide el EKF por separado.

Equipo local Intel Core Ultra 9 185H, Windows 11 x64, Python 3.13.9, NumPy 2.4.3. Zig 0.14.1 como controlador de compilación C++17, optimización O3 sin fast-math ni contracción de operaciones. Un trabajador, sin paralelismo añadido. Primera compilación de desarrollo con caché fría de 17,881 s y recompilación del código final con caché de 0,411 s. La carga final de la DLL tomó 0,875 ms. Ninguna de esas etapas entra en la mediana.

Ocho semillas derivadas de 42, `IBR_Fault_v1` de 1,6 s y 10 kHz. Dos métodos, 256.000 salidas por barrido y 48 ventanas. Se cronometra tiempo de pared desde la preparación del escenario hasta materializar los ocho resultados, incluidas generación, copias, validación, huellas y puntuación. Se alterna el orden y se valida cada lote fuera del cronómetro. Se excluyen importaciones, escritura, renderizado, ajuste y cálculo de coste por método.

| Ruta Q1 | Primera pasada | Mediana de seis pasadas | Mínimo a máximo |
|---|---:|---:|---:|
| Python escalar | 3.225,35 ms | 3.202,41 ms | 3.180,06 a 3.274,83 ms |
| C++ por bloque | 17,32 ms | 15,97 ms | 15,10 a 17,88 ms |

La razón de medianas es **200,57×** en esta carga. Se exigieron más de 2× y al menos cinco repeticiones en [NEXT-060](tickets/NEXT-060.md). Las huellas, semillas, referencias, máscaras, estados y conteos coincidieron. Diferencia máxima por muestra de 0 Hz en ZeroCrossing y 8,53 × 10⁻¹⁴ Hz en EKF_Freq. La máxima de las métricas fue 2,84 × 10⁻¹⁴ Hz, con tolerancia absoluta de 10⁻⁸ Hz y relativa cero. La [medición cruda](evidencia/motor-q1.json) incluye semillas, hashes y todos los tiempos.

Este resultado solo justifica **un candidato opcional para dos métodos de Q1**. No se cronometró P03, que ya tiene rutas optimizadas, ni el ciclo editorial completo. Validar en otras CPU y compiladores, sobre cargas con E/S, otros métodos y un comparador Python optimizado antes de cambiar el valor por defecto. El piloto no demuestra exactitud científica ni cumplimiento PMU.

## Experimento distinto · 1.000 realizaciones de ruido

El escalón angular de +45°, la caída a 0,75 pu, la continua de 0,15 pu con constante de 30 ms y la rampa de −2 Hz/s comienzan en t = 0,5 s. Se mantiene todo fijo salvo ruido gaussiano de desviación 0,005 pu. La realización inicial se elige por orden de semilla. Las mil se procesaron con C++ y se conservaron 6.000 filas. La prueba comparativa de motores anterior utilizó ocho. El caso simplificado omite la modulación y los componentes adicionales de P03.

![La tensión cae y los dos estimadores se desvían al inicio. El menor RMSE depende de la ventana evaluada.](evidencia/ibr-q1.png)

| Ventana desde la falla | Pares válidos | Mediana RMSE ZeroCrossing | Mediana RMSE EKF_Freq | Mediana de Δ con p05 y p95 |
|---|---:|---:|---:|---:|
| Primer ciclo | 1.000/1.000 | 8,683 Hz | 8,094 Hz | −0,589 [−0,667, −0,516] Hz |
| 0 a 100 ms | 1.000/1.000 | 4,268 Hz | 3,746 Hz | −0,522 [−0,552, −0,491] Hz |
| 150 a 500 ms | 1.000/1.000 | 0,079 Hz | 0,858 Hz | +0,779 [+0,762, +0,794] Hz |

Se resta el RMSE de ZeroCrossing al de EKF_Freq dentro de cada semilla antes de calcular [los percentiles](evidencia/ibr-q1.json). Las barras describen la dispersión empírica. No son intervalos de confianza. Las dos primeras ventanas se solapan. El cambio de orden ilustra por qué hay que declarar la ventana antes de concluir. En la primera realización, entre 0,4 y 0,5 s, el EKF ya tiene un RMSE de 1,148 Hz frente a 0,054 Hz de ZeroCrossing. Revisar el error previo al evento y los parámetros en [NEXT-045](tickets/NEXT-045.md) antes de atribuir las diferencias a la falla o generalizar a la familia EKF.

## Reproducir desde la raíz en PowerShell

El SDK base se instala sin compilador. La biblioteca compartida y los resultados locales de `build/` quedan fuera del paquete. Con el entorno existente, para un ejemplo pequeño basta con las primeras tres líneas.

```powershell
$py = '.\.venv-ofb\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path src).Path
& $py -B examples/paired_ibr.py

# Si hace falta un compilador local, la siguiente línea lo prepara en build/.
& $py -m pip install --no-deps --only-binary=:all: --target build/ofb-compiler ziglang==0.14.1
& $py -B scripts/build_native.py --compiler .\build\ofb-compiler\ziglang\zig.exe
$lib = (Resolve-Path build/native/ofb_kernels.dll).Path
$env:OFB_NATIVE_LIBRARY = $lib
& $py -B -m pytest -q tests/unit/application tests/integration/test_native.py tests/integration/test_paired_ibr.py tests/integration/test_ibr_report.py
& $py -B scripts/benchmark_native.py --library $lib

# Elegir una carpeta nueva. El productor rechaza sobrescrituras.
$dest = 'build/native/ibr-reproduccion'
& $py -B examples/paired_ibr.py --library $lib --runs 1000 --bundle $dest
& $py -B examples/paired_ibr_report.py $dest
```

También se puede indicar `--compiler g++`, `--compiler clang++` o `--compiler cl` en el entorno correspondiente. Las extensiones previstas son DLL, SO y DYLIB. Solo Windows con Zig se comprobó aquí. La prueba de integración compilada se omite si falta el binario opcional y no se especifica `OFB_NATIVE_LIBRARY`. Una ruta explícita inexistente produce un fallo.

`manifest.json` registra semillas, parámetros, huellas de datos y del binario si se usó. `windows.csv` conserva las puntuaciones y el motor. `first.npz` guarda la primera traza, referencia y máscaras. El lector comprueba hashes y genera `paired.json`, `diagnostic.png` y `diagnostic.pdf` con NumPy y Matplotlib sin cargar OpenFreqBench. Este formato de ejemplo permite redibujar. Para cambiar las ventanas de los mil pares hacen falta todas las predicciones previstas por NEXT-015. La verificación de hashes detecta cambios accidentales y no autentica al autor.
