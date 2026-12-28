# OpenFreqBench · Arquitectura y plan de ejecución

**Laboratorio web.** El [plan de migración a Rust y WebAssembly](BROWSER362.md) separa la aplicación estática del compilador de escritorio y detalla cómo verificar cada cambio experimental.

**Actualización del 17 de diciembre de 2026.** La [hoja de ruta 0.4–0.9](RUTA.md) organiza el trabajo de validación, simuladores y ejecución en navegador. El [#224](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/224) inicia la revisión del catálogo. Los inventarios históricos de este documento corresponden a las revisiones originales.

Decisión de diseño del 15 de diciembre de 2026 para [py-power-systems-frequency-estimator-open-bench](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench). La integración parte de `q1-arch-final` en `03fd584` e incorpora los cambios locales de la revisión `b86c96f` relacionados con el motor y los experimentos. [Tablero](README.md) · [Seguimiento en GitHub](GITHUB.md) · [Cómo trabajar](../../CONTRIBUTING.md) · [Ejemplo ejecutable](../../examples/paired_ibr.py). El documento [anterior](../architecture.md) conserva contexto del diseño Q1. Este plan gobierna las piezas nuevas.

**Decisión actual.** Rediseñar todo el flujo de investigación mediante sustituciones verificables. Conservar Python para el SDK, CLI, escenarios, métricas y análisis. Acelerar los bucles críticos mediante un motor C++17 intercambiable que se ejecuta localmente. El laboratorio web incorporará ejecución local por etapas para los métodos con paridad comprobada. [Decisión, mediciones y comandos](MOTOR.md) · [Pruebas multinúcleo y OpenCL](ACELERACION.md) · [99 entradas de P03](P03-CATALOGO.md) · [Procedencia de experimentos y paneles](P03-FIGURAS.md).

[La guía de ejecución](USO.md) cubre el flujo actual. `ofb study` recorre receta → plan → predicciones emparejadas → trazas verificables → evaluación → informe. Docker instala el mismo paquete con el motor C++17. La ruta escalar sigue disponible. Se cubren dos métodos Q1 y una familia de falla IBR. La [comparación externa](USO.md#5-probar-un-algoritmo-propio) acepta métodos offline de terceros y utiliza los dos métodos anteriores como bases. El resto del registro sigue disponible mediante `ofb run`. El catálogo P03 está inventariado y sus equivalencias científicas siguen pendientes.

## 1. Qué vamos a demostrar

Un investigador entrega su estimador de frecuencia basado en tiempo y tensión. OpenFreqBench genera una vez cada realización, compara métodos con igual información y entrega predicciones, fallos, costes y contrastes por ventana. El revisor puede rastrear una cifra hasta el ensayo y después modificar una regla sin volver a ejecutar el estimador.

| Objetivo | Prueba de aceptación |
|---|---|
| Integración autónoma | Un laboratorio externo conecta su función o sus predicciones por archivo en menos de 30 minutos sin editar el núcleo. Medir tiempo y ayuda recibida. |
| Comparabilidad | Señal y referencia idénticas dentro del par. Reglas, cadencia, causalidad, presupuesto de retardo, cobertura y versiones compatibles. Una discrepancia bloquea la comparación y deja motivo. |
| Contribución científica | Medir cuándo ventana, retardo y criterio de validez alteran una conclusión. Estimar diferencias pareadas por semilla con incertidumbre y margen de interés fijado antes de la confirmación. |
| Reproducibilidad | Un segundo laboratorio obtiene la misma tabla dentro de las tolerancias declaradas y explica un desacuerdo. Distinguir esta réplica de validar un esquema. |
| Operación local | Instalar y trabajar sin cuenta. La ejecución pesada y el ajuste consumen recursos del investigador. Publicar es voluntario. |

El primer alcance es monofásico, tensión en p.u., tiempo en segundos, muestreo regular desde cero y frecuencia en Hz. El piloto apunta a 60 Hz y 10 kHz. Las ventanas también admiten 50 Hz. Cada método declara por separado qué nominal soporta. RoCoF nativo, fasores, PMU física, señales reales y perfiles normativos requieren controles adicionales.

## 2. Punto de partida y migración de P03

La aplicación vive en este repositorio. El artículo SGSMA [P03](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark) en `d5abb98` es evidencia de referencia. No se importa su árbol `src` en producción. Ambas distribuciones se llaman `openfreqbench`. Ejecutar P03 en un entorno separado para producir casos de contraste versionados, verificar licencia, procedencia y huellas, y luego consumir archivos portables. Los nombres similares tampoco garantizan la misma implementación.

| Fuente | Activos revisados | Tratamiento |
|---|---|---|
| Q1 local antes del cambio | 39 entradas de métodos y 27 de escenarios. En el ensayo escalar 12 métodos sin implementar, 4 sin salida válida, 23 con algún valor válido. | Mantener contratos y registros públicos. `is_scaffold` identifica los 12 esqueletos. Una salida finita no acredita exactitud, disponibilidad de pesos o causalidad. |
| P03 | 18 métodos activos, 12 experimentales, 32 entradas de escenarios con variantes, 36 métricas numeradas y una resolución auxiliar. | Migrar controles de manera incremental. Once experimentales usan cruces por cero provisionales. MUSIC tiene un módulo registrado distinto que exige revisión. |
| Monte Carlo, ATLAS y figuras P03 | `src/analysis/monte_carlo_engine.py`, `src/pipelines/atlas_sweep.py`, `src/plotting/benchmark/`, `src/openfreqbench/reports.py` y `scientific.py`. | Separar cálculo de presentación. Reproducir los datos subyacentes antes de portar estéticas. Versionar qué se guarda por ensayo. |
| Diagnóstico de EKF | `tests/estimators/ekf/test_ekf_plot.py` y `test_ekf_optimal_plot.py`. Escalón 50 a 52 Hz, 10 kHz, semilla 42 y malla de 2.700 configuraciones. | El óptimo en esa traza es diagnóstico de ajuste. Evaluar sobre semillas y severidades reservadas. |
| Falla de la figura | `tests/scenarios/ibr_multi_event/test_ibr_multi_event_plot.py`. Caída a 0,75 p.u., salto +45°, componente continua de 0,15 p.u. con tau de 30 ms y pendiente de -2 Hz/s. | El caso nuevo simplifica la señal. Mantener separadas las versiones con armónicos, modulación y ruido impulsivo. |

**Incidente de referencia.** En el archivo local `phase2-paper-grade` de P03 había 14 × 17 × 30 = 7.140 registros. Para las 30 semillas de `IBR_Multi_Event`, 510 filas, se muestreaban simultáneamente `freq_post_hz` y `rocof_hz_s`. Durante la rampa la fase seguía la pendiente y la referencia imponía la frecuencia posterior. En la semilla 20260612 a 99,973 ms las dos referencias daban 56,781 y 60,236 Hz con idéntico voltaje durante la rampa. Separar los modos y revisar los agregados afectados antes de extraer conclusiones. El efecto en el artículo sigue por cuantificar. No sustituir el caso histórico en silencio.

**Otros límites.** Siete discrepancias de ZCD en 544 comparaciones entre paso y bloque en P03. Prony estuvo sin salida finita en un caso extremo. La prueba de PI-GRU solo cubrió una realización. En Q1 hay cambios locales de algoritmos que deben conservarse. El LKF corrigió su error estacionario. El origen fijo del modelo limita el seguimiento de escalones y lo excluye del piloto dinámico ([NEXT-007](tickets/NEXT-007.md)). Un algoritmo Q1 que comparte nombre con P03 no hereda sus resultados.

## 3. Arquitectura limpia y dependencias

Usamos un monolito modular instalable y adaptadores explícitos. En la composición se elige el método escalar o el adaptador de bloques. El diagrama muestra destino y fronteras. La web, el almacén general y el informe completo son futuros.

```text
                          CLI / SDK / notebook
                                   |
                    composición en runners/study.py
                     /             |              \
         fuente de casos     aplicación pura     fábrica de métodos
         ScenarioBase  -->     run_paired   <--  Method      BlockMethod
                                   |               |                |
                           métricas y máscaras  Python      adaptador ctypes
                                   |                                |
                              PairedTrial                    C++17 / ABI C
                                   |
                          archivos versionados
                                   |
                      estadísticas y ReportModel
                        /                     \
               figuras y HTML local     navegador → cálculo local y exportación
```

| Zona y propietarios | Responsabilidad | Dependencias excluidas |
|---|---|---|
| Dominio, `metrics/event_windows.py` y tipos científicos | Ventanas, unidades, validación, transformación de errores y decisiones. Funciones puras. | CLI, archivos, red, registros, motores de gráficas, base de datos. |
| Aplicación, `application/paired.py` | Puertos estructurales, caso de uso, orden de ensayo, máscara y resultados. Recibe fábricas y fuente. | Adaptadores concretos, Typer, persistencia, gráficos, FastAPI. |
| Adaptadores de cálculo, `scenarios/`, `estimators/`, `adapters/native.py` y `native/` | Generación física y métodos con estado acotado. Puertos de entrada mínima. | El estimador desconoce escenario, referencias, métricas y reporte. |
| Composición, `runners/study.py`, `runners/paired.py`, `runners/ibr_parallel.py` y CLI | Resolver ID, traducir configuración, inyectar fábricas y semillas del paquete instalado. | Reimplementar física, estadística o detección de eventos. |
| Salida, `io/`, `stats/`, `plotting/` y `reports/` | Serializar, leer, agregar, renderizar o exportar. El informe consume resultados guardados. | Invocar estimadores desde una gráfica o incorporar reglas de negocio a la web. |

El paquete `core` existente contiene utilidades y una fachada de registros que importa adaptadores. No tratarlo entero como dominio puro. Conservar `TraceRunner`, `ScenarioMethodRunner` y `SuiteRunner` para compatibilidad. El nuevo flujo escalar preserva la máscara de `update` que se pierde al usar solo `run(v)`. Converger en un único evaluador tras verificar paridad. Evitar una segunda CLI o un segundo registro.

## 4. Clases, herencia y composición

```mermaid
classDiagram
  ExperimentSpec *-- EvaluationProtocol
  ExperimentSpec *-- MethodSpec
  TraceStore <|.. DirectoryTraceStore
  TraceStore ..> PairedTrial : save and read
  EvaluationProtocol ..> Window : resolve
  ScenarioBase <|-- IbrFaultV1
  BaseEstimator <|-- ZeroCrossingEstimator
  BaseEstimator <|-- EKFFreqEstimator
  OnlineEstimator <|.. BaseEstimator : contrato estructural
  Reading <|.. EstimatorOutput : contrato estructural
  ScenarioBase ..> ScenarioOutput : build
  ScenarioOutput *-- ScenarioState
  Method ..> OnlineEstimator : create
  NativeBackend ..> BlockMethod : factory
  BlockMethod ..> Prediction : evaluated by application
  Method ..> Prediction : evaluated by application
  OnlineEstimator ..> Reading : update
  PairedTrial *-- EventCase
  PairedTrial *-- Prediction
  Prediction *-- WindowScore
  WindowScore ..> Window : evaluación
```

**Herencia.** `ScenarioBase.build() -> ScenarioOutput` es el punto de extensión de escenarios. `IbrFaultV1` declara `tuning_map` únicamente para la semilla. `BaseEstimator` es una ABC que usa `SPEC: EstimatorSpec` y requiere `reset()` y `update(voltage, timestamp) -> EstimatorOutput`. Implementaciones actuales pueden agregar `default_config`, `tuning_spec` y `structural_latency_samples`. No crear una subclase distinta para cada barrido de amplitudes.

**Composición.** Un usuario del SDK puede satisfacer `OnlineEstimator` y `Reading` por estructura, sin heredar de la ABC interna. `Method.create(fs_hz, nominal_hz)` entrega una instancia por ensayo. `run_paired` recibe métodos ya resueltos y una función `source(seed)`. `run_registered_pairs` inyecta `method_factory`. Un `BlockMethod` procesa un registro por llamada y conserva la misma interfaz de salida para evaluación. No hereda del estimador escalar. El protocolo de evaluación se inyecta como valor inmutable y versionado. Persistencia, tiempo y vistas son responsabilidades de otros objetos.

| Contrato existente en la primera entrega | Contenido e invariantes |
|---|---|
| `ScenarioState` | `t`, `fs_hz`, `f_nom_hz`, `seed`, `v` de forma (N,1), `f_true`, `phi`, `A`, `roco_f_true` y `schema`. El adaptador exige `schema["event_s"]`. |
| `EventCase` | Instantánea con ID, semilla, tasas, tiempo de evento, tiempo y voltaje 1D, referencia opcional. Copias de solo lectura y rejilla regular desde cero. Su SHA-256 actual cubre tiempo y voltaje float64 little endian, en ese orden. |
| `BlockMethod` | `compute(v_pu, fs_hz, nominal_hz)` recibe una copia sin referencia y devuelve frecuencia y máscara booleana, ambas de longitud N. Estado nuevo por invocación. |
| `Reading` y `Prediction` | Frecuencia en Hz y validez booleana por muestra. La aplicación combina validez y finitud. La predicción guarda series y ventanas por ID de método y especifica `backend`. `EstimatorOutput` agrega fase, amplitud y RoCoF opcionales. |
| `Window` y `WindowScore` | Clave, intervalo, muestras esperadas, observadas, válidas, estado, RMSE y máximo absoluto en Hz. Las cifras son opcionales. |
| `PairedTrial` | Un caso, una huella de entrada y todas sus predicciones. Se emite una pareja completa por semilla. Hoy la primera excepción detiene la iteración. |

**Contratos actuales.** `ExperimentSpec` fija métodos, parámetros, semillas, motor, trabajadores y protocolo. `EvaluationProtocol` admite ventanas relativas al evento o absolutas en una malla regular, con cobertura completa. `TraceStore` es un puerto para guardar, leer y verificar ensayos. `DirectoryTraceStore` implementa el formato local `ofb-study-v1`. Las políticas de ajuste, disponibilidad, plazo y la vista general `ReportModel` quedan pendientes.

## 5. Ejecución local y artefactos

Para el flujo completo usar [la CLI y Docker](USO.md). El ejemplo Python de compatibilidad conserva su salida CSV reducida y permite probar el SDK desde PowerShell.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
.\.venv-ofb\Scripts\python.exe -B examples/paired_ibr.py
.\.venv-ofb\Scripts\python.exe -B -m pytest -q tests/integration/test_paired_ibr.py
```

El ejemplo produce un encabezado CSV y 18 filas, tres semillas derivadas de `SeedSchedule(42, 3)` por dos métodos y tres ventanas. Usa `ZeroCrossing` y `EKF_Freq` de este repositorio. Las tres semillas derivadas son distintas de las semillas consecutivas de la demostración previa de P03. Se puede verificar el orden y el contenido desde el SDK actual.

```python
from openfreqbench.core.registry import ScenarioRegistry
from openfreqbench.runners.paired import run_registered_pairs

source = ScenarioRegistry.build("IBR_Fault_v1", {"duration_s": 1.6})
for trial in run_registered_pairs(
    source, ["ZeroCrossing", "EKF_Freq"], master_seed=42, n_runs=3
):
    for prediction in trial.predictions:
        print(trial.case.seed, prediction.method_id, prediction.scores[1])
```

Para acelerar el mismo ejemplo se indica `--library build/native/ofb_kernels.dll` tras compilar. Con `--workers 4` se activa la ruta paralela del ejemplo para variaciones de ruido. El parámetro `--runs` controla el tamaño y `--bundle` escribe el CSV, la primera traza y un manifiesto. [El lector separado](../../examples/paired_ibr_report.py) exporta PNG, PDF y cuantiles pareados. Ver la [receta completa](MOTOR.md). Los pasos 4 y 5 siguientes requieren `ofb study` para persistir todas las semillas.

1. **Resolver.** La versión inicial declara métodos por ID y usa sus valores predeterminados. Rechazar ID desconocido o duplicado, esqueleto, semilla duplicada, malla irregular y nominal incompatible. El adaptador escalar es el predeterminado. `NativeBackend` ofrece explícitamente ZeroCrossing y EKF_Freq a 60 Hz. La siguiente etapa añade prevalidación completa de capacidades.
2. **Generar.** Una llamada a la fuente por semilla. Tiempo y voltaje se materializan como copias de solo lectura. El método recibe tasas públicas y muestras escalares con su tiempo o un bloque sobre la rejilla implícita. La separación de datos es una interfaz lógica. Solo ejecutar código local de confianza.
3. **Estimar y puntuar.** Instancia nueva por método y semilla. Reiniciar, acumular valores y validez, puntuar con referencias privadas y emitir el grupo completo. Usar streaming por semilla para limitar memoria. El tiempo de ejecución se mide por separado.
4. **Persistir.** `evidence/plan.lock.json` congela la configuración. `evidence/traces/<semilla>.npz` incluye tiempo, voltaje, referencia, ambas salidas y máscaras. El manifiesto enlaza SHA-256, parámetros efectivos, código, entorno e identidades. `report/` contiene HTML, CSV, JSON, PNG, SVG y PDF. El directorio de destino aparece al terminar el estudio completo y se rechaza si existe.
5. **Reevaluar.** `ofb study verify` valida las trazas y el informe original. `ofb study report` admite otra ventana en milisegundos y genera otro directorio. La identidad de predicción depende de señal, método y ejecución. La evaluación incorpora valores, máscara, referencia, evento y protocolo. Cambiar la entrada exige simular de nuevo. Nunca reutilizar por semilla sola.

## 6. Protocolo científico

### 6.1 Señales

`IBR_Fault_v1` usa tiempo relativo `u = max(t - event_s, 0)`. En modo `ramp`, `f = f0 + r min(u,D)`. La fase en ciclos suma a `f0 t` la integral `r (min(u,D)^2 / 2 + D max(0,u-D))`. En `step` se añade `(post_hz - f0) u` a los ciclos nominales. Convertir a radianes y añadir una sola vez el salto angular. Definir amplitud y componente continua en el lado derecho del evento. El ruido usa RNG local por semilla. La frecuencia y pendiente describen las partes regulares, excluyendo impulsos de discontinuidades.

Para `step` pasar explícitamente `rocof_hz_s=None` y `post_hz` positivo. En `ramp` se rechaza una frecuencia final impuesta. La prueba de derivada excluye bordes y discontinuidades. La fase, la frecuencia y el RoCoF deben coincidir analíticamente en cada interior. El escenario es de prueba, excluido de ajuste.

### 6.2 Estimadores y tiempo

El piloto previsto cubre ZCD, IPDFT, TFT, RLS, SOGI-PLL y EKF. Solo promover una versión después de verificar su definición, ecuaciones, condiciones iniciales, rangos, nominal, fase, latencia, señales de control y licencia. Probar equivalencia entre ejecución escalar y bloques solo si ambas declaran el mismo comportamiento. Un método por lotes se considera fuera de línea hasta demostrar causalidad por prefijos.

Separar tiempo representado, instante de la última entrada consumida, entrega y coste de CPU. Una ventana centrada en 100 ms que consume hasta 110 ms exige 10 ms de espera aun con cómputo inmediato. Incluir plazos, calentamiento, cadencia y política de validez en el protocolo. Evitar mezclar experimentos con modos o equipos de coste incompatibles.

### 6.3 Métricas, Monte Carlo y decisión

- Primera versión implementada de ventanas. A partir del evento, `[0, 1/f0)`, `[0, 0.1)` y `[0.15, 0.5)`. A 10 kHz con evento alineado, un ciclo usa 167 muestras a 60 Hz y 200 a 50 Hz. Los dos límites se convierten con techo respetando redondeo de máquina. Una ventana fuera del registro o vacía produce `incomplete`. Sin referencia útil, `no_reference`. Con huecos de predicción, `invalid`. Solo `ok` devuelve RMSE y pico. Cero denota un error efectivamente medido.
- Ampliación prevista. Preservar m1 a m36 del perfil histórico con sus nombres y revisión de unidades. Distinguir máximo de p99,5, RoCoF entregado de gradiente fuera de línea y exceso de umbral de probabilidad de disparo. Tratar recuperación no observada como censura. Separar coste, error y reglas de decisión.
- Diseño confirmatorio. Empezar con pares de ±0,25, ±0,5 y ±1 Hz. Mantener ruido, fase e instante dentro del par. Separar ajuste, validación y confirmación por origen y semilla. Dimensionar la muestra con un piloto. Diferenciar parámetros por defecto, ajuste fijo, adaptación causal y oráculo diagnóstico.
- Reportar pares previstos, presentes, válidos, fallos exclusivos y compartidos. Remuestrear semillas completas conservando signos y ventanas relacionados. Establecer hipótesis, margen práctico y multiplicidad antes de medir. Mostrar regiones de validez y Pareto con equipos compatibles.
- El banco experimental no certifica una PMU. Evaluar fasores y RoCoF solo al aportar referencias, alineación, tasas y trazabilidad apropiadas. Los perfiles normativos deberán identificar edición, cláusula, clase, prueba, fuente y límites. Las propuestas propias se etiquetan por separado.

## 7. Producto, analítica y despliegue

| Componente | Decisión y condición de avance |
|---|---|
| SDK y CLI | Python 3.10+, NumPy y Typer. YAML y Pydantic validan la receta. La CLI mantiene las suites generales y ofrece `ofb study init/plan/run/verify/report` y `inputs/compare` para el estudio versionado. Docker usa la misma instalación y ejecución local sin red. |
| Rendimiento | El candidato C++17 cumple la prueba de dos métodos Q1, con una razón de medianas de 200,57× frente al bucle escalar en el piloto local. Comprobar equivalencia de métodos frente a P03, instalación, memoria y tiempos totales con datos persistidos antes de ampliarlo. [Evidencia](MOTOR.md). |
| Figuras | Diagnóstico de señal, zoom de falla, estimador, error, bandas Monte Carlo, barridos de severidad, fallos y coste. Ejes en unidades explícitas, escalas comparables, leyendas fuera de trazas y texto alternativo. Conservar datos de cada figura. |
| Informes | HTML autónomo, PNG, SVG, PDF y tablas CSV/JSON a partir de las trazas guardadas. Ampliar a tablas LaTeX y navegación por realización mediante un modelo común. |
| Distribución | Wheel puro verificado en Windows y paquete con biblioteca compilada en Docker Linux. La CLI y el paquete comparten la versión. Los metadatos se alinearon con LICENSE Apache-2.0 el 15 de diciembre de 2026. Verificar macOS antes de distribuir. |
| Laboratorio local | [Editor y migración a Rust/Wasm](STUDIO360.md). El investigador escribe un método y ejecuta las comparaciones en su equipo. La guía pública conserva el modo de archivos Wasm. Las instantáneas versionadas separan escenarios, perfiles metrológicos y resultados. La futura cola de revisión solo aceptará datos por consentimiento. |
| Publicación futura | Paquete privado por defecto. Previsualizar contenido y tamaño. Exportar por lista permitida con licencia y autorización. Diferenciar declarado, integridad comprobada, métrica recalculada y réplica independiente. Mantener una vía local por CLI para los casos grandes y dependencias especiales. |

## 8. Entregas y reglas de cierre

Horizonte orientativo con una persona a tiempo completo, revisión científica y acceso a usuarios piloto. El estado vigente reside en los tickets. Ninguna fecha autoriza publicación automática.

| Etapa | Alcance | Salida verificable |
|---|---|---|
| Base presente | NEXT-001 a 007, 011 a 013, 015, 017, 020, 021, 025, 058 a 061 y 071 a 076 | SDK y CLI para estudios IBR, C++ y Docker, huellas de trazas, reevaluación y bootstrap, informe y diagnóstico de rendimiento. El filtro LKF superó los controles estacionarios y sigue fuera del piloto dinámico. |
| Semanas 1 y 2 | Riesgos de validez, plan, política de información, almacenamiento y captura de fallos | Referencias reconciliadas, casos comparables, índices versionados y fixture externo sin dependencia del artículo. |
| Semanas 3 y 4 | Alfa local, control independiente de seis métodos y ocho familias | Un método externo ejecutable sin tocar el motor, un informe piloto y pruebas en paquete instalado. Excluir del piloto cualquier método pendiente de revisión. |
| Semanas 5 a 8 | Análisis estadístico, barridos, sensibilidad a ventanas, visualizaciones e informes | Reproducir una figura y recalcular una regla sin invocar estimadores. |
| Semanas 9 a 12 | Piloto externo, empaquetado y catálogo revisado | Dos laboratorios prueban la receta. Documentar fallos, desviaciones y límites de la primera versión. |
| Después | Perfiles de PMU, propuestas de reglas y publicación colaborativa | Demanda real y validación independiente antes de ampliar el servicio. |

El horizonte describe el piloto. La migración científica completa y la reproducción editorial tienen puertas de aceptación adicionales.

1. **Verificar validez antes de acelerar más métodos.** NEXT-008, 009, 010 y 045 delimitan la referencia IBR, cruces, faltantes de Prony y el residuo prefalla de EKF. Preparar en paralelo la compilación controlada NEXT-064.
2. **Consolidar el núcleo.** NEXT-016, 018, 019 y 024 cubren excepciones en los denominadores, reanudación por identidad, paralelismo general y coste por fase. NEXT-020, 021 y 076 ya permiten funciones y predicciones externas en modo offline. Falta validar causalidad y disponibilidad temporal. Conservar la ruta anterior mientras haya discrepancias sin explicar.
3. **Reproducir y revisar P03.** NEXT-062 y 063 separan filas históricas y casos de contraste. NEXT-065 a 070 cubren las dos figuras principales, mapas, sensibilidad, ajuste por objetivo y entradas de red. La [matriz de experimentos](P03-FIGURAS.md) distingue pendientes y diagnósticos.
4. **Autorizar el cambio de motor por versión y método.** NEXT-044 requiere perfiles de coste, contraste externo y CI. Si falla la paridad se conserva la ruta de referencia y el motivo. Retirar un corredor heredado exige una prueba de compatibilidad por cada entrada en uso y una receta de migración. La publicación web no bloquea el SDK.

## 9. Pruebas y revisión de contribuciones

`python scripts/next_tickets.py --ready` selecciona por prioridad y dependencias. Cada ticket identifica su área de revisión. Los colaboradores acuerdan el alcance en la incidencia antes de modificar archivos compartidos. La evidencia de cierre registra comando, resultado y limitaciones. Cada cambio científico requiere un control conocido y una contraprueba. Los cambios de interfaz requieren un consumidor real en integración. La revisión de una ecuación no se delega al éxito de una prueba trivial.

```sh
python -m pytest -q tests/unit/application tests/unit/metrics/test_event_windows.py tests/unit/scenarios/test_ibr_fault_v1.py
python -m pytest -q tests/integration
python -m pytest -q tests/integration/test_native.py tests/integration/test_ibr_report.py
python -m pytest -q tests
python scripts/next_tickets.py --check
```

Antes de fusionar, comparar la ejecución completa con la línea base y reportar explícitamente regresiones. El flujo nuevo se valida con entradas pequeñas y CPU local. No depender de los artefactos del artículo en CI. La paridad histórica y la estimación de costes extensiva son trabajos separados.
