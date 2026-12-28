# OpenFreqBench · Del catálogo al laboratorio web

## Laboratorio web · #362

El [plan de trabajo y las pruebas de paridad](BROWSER362.md) cubren el simulador, las métricas, el editor local, la cola de trabajos, los estimadores y la revisión independiente. El navegador ejecuta los experimentos sin instalar Docker.

## Revisión previa a publicar 0.5.0

El [hito de 0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) se reabrió tras probar un candidato que siempre informa 60 Hz. El hito registra 32 tareas cerradas y una entrega pendiente tras integrar los cinco controles adicionales en [#283](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/283). Los resultados históricos conservan sus propios parámetros y denominadores. El [protocolo y los resultados](CONTROLES-05.md) distinguen la inmunidad frente a perturbaciones de la capacidad de seguir una frecuencia variable.

| Etapa | Trabajo y criterio de salida |
| --- | --- |
| 0.5.0 · evaluación | [#269](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/269) controles nominal y congelado, [#270](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/270) contrastes secundarios por pareja, [#271](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/271) prueba dinámica a 50 y 60 Hz. Deben reproducirse los denominadores y los casos excluidos. |
| 0.5.0 · entrega | [#272](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/272) validación local del contrato e informe de estados, [#273](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/273) verificación del candidato desde trazas, [#274](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/274) ensayo de distribución, firma y comprobación pública cuando proceda. |
| 0.6.0 · uso local | [#275](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/275) [agrupamiento y validación de Prony](PRONY275.md), [#276](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/276) entorno y paquete de reproducción y [#277](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/277) informe de candidato para publicaciones. Completar reanudación, intercambio y revisión de los simuladores. |
| 0.7.0 · evidencia | [#278](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/278) antigüedad, [#279](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/279) captura Kalman, [#280](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/280) errores extremos, [#281](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/281) procedencia de modelos y [#282](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/282) errores de adquisición. Iniciar ya la búsqueda de medición sincronizada para [#208](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/208). |
| 0.8.0 · navegador | [#239](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/239) a [#242](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/242). Comprobar paridad, cancelación, recuperación y exportación local con un usuario nuevo. |
| 0.9.0 · publicación voluntaria | [#243](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/243) y [#244](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/244). Revisar evidencia compacta y medir aceleración en una segunda máquina antes de cambiar la ruta de ejecución. |

El método del usuario se ejecuta en su equipo. La revisión desde archivos y la reproducción del código por otro laboratorio son procedimientos diferentes. La validación en campo requiere sincronización, trazabilidad e incertidumbre documentadas. La publicación de una versión de software no certifica una PMU.

[Validación del hito 0.5.0](V0.5.0.md) · [Seguimiento en GitHub](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227) · [Plan de base](PLAN.md) · [Primera entrega científica](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/224)

**Objetivo.** Un investigador entrega su método, indica qué muestras necesita y cuándo produce cada resultado. OpenFreqBench lo ejecuta sobre observaciones compartidas, contrasta el error y la disponibilidad de los estimadores elegibles y genera un informe que otro laboratorio puede verificar sin ejecutar código ajeno.

**Decisión propuesta.** Conservar el SDK y la CLI en Python. Medir dónde se consume el tiempo antes de ampliar los núcleos C++17. Compilar un subconjunto verificado para el navegador. Producir las simulaciones de red en equipos locales o en la infraestructura del laboratorio. El sitio público puede funcionar con archivos estáticos. La publicación es voluntaria y queda fuera de la ruta de cálculo.

## Estado actual

La [versión estable 0.4.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.4.0) cuenta con un paquete publicado. La rama de desarrollo prepara la 0.5.0. Los comandos y los resultados nuevos de esta página requieren esa rama.

## Contexto histórico del primer ciclo

La tabla y el inventario siguientes describen la planificación previa a 0.4.0. Los estados y las tareas pendientes de ese momento se conservan para interpretar la evidencia original. Para el trabajo activo, usar la tabla inicial y los hitos de GitHub.

| Disponible o en revisión | Lo que falta demostrar |
| --- | --- |
| `main` registra 40 métodos y 28 escenarios. La matriz del [#198](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/198) ejercita 1.120 celdas por semilla. | Clasificar qué celdas admiten una comparación física y qué modelos cuentan con parámetros, dependencias y pesos verificables. |
| [#213](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/213) incluye cambios en métodos, ensayos de medición, reanudación y una línea reducida. [#222](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/222) añade el flujo de método propio con cinco condiciones y dos controles. [#223](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/223) añade el estudio histórico y la comparación con 16 controles. Las tres propuestas están en borrador en la fecha de corte. | Revisar en ese orden, actualizar la base de cada propuesta y repetir las pruebas tras integrarla. Cerrar [#200](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/200) con la revisión exacta que se vaya a publicar y autorización de la versión. |
| El [estudio 209-v1](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/4e6bc9f9883c5f97b0e378f32def2c48004dc410/docs/next/PANEL209.md) fija 16 implementaciones P03 × 40 condiciones × 60 bloques. Los cinco controles de ruido e historia se analizan aparte. | Mantener congelados los identificadores y resultados del estudio histórico. Toda corrección que cambie el algoritmo entra con otra versión y una repetición emparejada. |
| Hay dos [núcleos C++](../../native/ofb_kernels.cpp) con ABI 1, un [piloto paralelo](ACELERACION.md) y un [laboratorio web de fase](../guide/lab.md) con seis reportes. | Demostrar paridad y rendimiento de cada método en lotes reales. La demostración actual de fase no ejecuta la matriz de Monte Carlo. |
| OpenDSS tiene un [adaptador de estado IEEE 13](../../src/openfreqbench/scenarios/opendss/ieee13_regtap.py) y lectura de CSV. El [importador IEEE 39](../../src/openfreqbench/adapters/ieee39.py) distingue el origen declarado de ANDES. El [#205](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/205) usa ngspice para una línea. | Ejecutar ANDES desde casos reproducibles, validar la cobertura física de cada circuito, construir el canal de medida y separar referencias independientes de aproximaciones. |

### Primer ciclo de trabajo

1. **Fijar identidades con [#224](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/224).** Revisar el inventario siguiente y elegir un control representativo por familia. Comparar primero EKF, RA-EKF, Prony, ZCD y SOGI-FLL. Fijar tolerancias y ventanas antes de ver resultados. Una discrepancia explicada es evidencia válida.
2. **Aislar los fallos.** Reproducir la no convergencia de ESPRIT [#229](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/229) y estudiar los errores extremos de cruces, selección de polos, recursión y TKEO [#230](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/230). Conservar el fallo original, la ventana, la causa comprobada y la salida corregida bajo otro ID. Coordinar amplitud y sintonía de Kalman con [#212](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/212).
3. **Medir en paralelo.** Tras [#203](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/203), perfilar el flujo de extremo a extremo [#232](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/232). Preparar el contrato de intercambio [#220](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/220) y el servidor estático [#240](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/240) con casos públicos pequeños. Estas tareas pueden avanzar antes de terminar la validación del catálogo.
4. **Demostrar un recorrido completo.** Usar una misma señal binaria en Python, C++ y dos navegadores. Empezar con EKF y ZeroCrossing de Q1 bajo sus IDs reales. Comparar muestras, máscaras y tiempos. Exportar desde el navegador y recalcular en la CLI. Ampliar métodos únicamente cuando esta prueba sea repetible.

### Inventario inicial del #224

- [Registro de 40 entradas](evidencia/registro-224.csv) con clases, archivos y SHA-256 de los archivos principales en [main](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/tree/80c0a80eb127961cbd0795d1f894996470e951ad) y en [la propuesta acumulada](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/tree/4e6bc9f9883c5f97b0e378f32def2c48004dc410). Los archivos principales de CKF, UKF, DynamicPhasor y TFT difieren. Las dependencias compartidas también pueden cambiar el resultado.
- [16 controles de P03](evidencia/controles-224.csv) en la revisión [1f0a2499](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/tree/1f0a249989574fd7be402192597ed5a9b46ab220). El archivo vincula una implementación local candidata por control cuando existe. Hay 15 relaciones propuestas y **ninguna equivalencia numérica acreditada por este inventario**. LKF y LKF2 requieren contrastar el modelo. Type-3 SOGI-PLL carece de ID propio.
- Para reproducir las huellas de código, calcular SHA-256 de los bytes que devuelve `git show REVISION:RUTA`, antes de cualquier conversión de fin de línea. Los parámetros corresponden a `defaults` en las especificaciones `IBR_Multi_Event` del objeto Git `c4aca48782c452e3a03f6b989ff6b80c32311cd9` de P03. La huella de cada objeto usa `json.dumps(defaults, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()` y SHA-256.
- Antes de declarar paridad, incluir el árbol de dependencias, parámetros efectivos, versión del compilador, librerías numéricas y pesos. Comparar fase y frecuencia nominales, canal observado, reloj, inicialización, retención de muestras, saltos de ventana, saturación y causalidad. Verificar que un mismo prefijo con dos futuros distintos produce las mismas salidas declaradas causales.

## Arquitectura propuesta

```mermaid
flowchart TD
    A["Señales analíticas"] --> D["Observación versionada y referencia separada"]
    B["OpenDSS · ANDES · ngspice"] --> C["Adaptador físico y canal de medida"]
    C --> D
    X["Registros de laboratorio"] --> D
    D --> E["Plan y bloques por semilla"]
    E --> F["CLI local · Python y C++"]
    E --> W["Navegador · Worker y Wasm"]
    S["Sitio estático · catálogo y binarios"] --> W
    F --> H["Predicciones, tiempos, máscaras y fallos"]
    W --> H
    H --> I["Métricas comunes e informe verificable"]
    I -. "Con consentimiento" .-> J["Registro de resultados revisados"]
```

### Límites entre componentes

| Componente | Contrato y decisión |
| --- | --- |
| SDK de investigador | Conservar `create(fs_hz, nominal_hz)` y `update(voltage, time)` o la función fuera de línea `estimate(t_s, v_pu)` de la propuesta. Declarar muestras futuras, canales y estado. Código Python de confianza en la máquina del investigador. |
| Productor de escenarios | Entrega un manifiesto con origen, dominio, base por unidad, pico o RMS, reloj, canales, eventos, transformación y huellas. Mantiene separadas las referencias y los predictores. |
| Ejecución | Un bloque conserva la misma observación para los métodos elegibles. Un motor declara capacidades, precisión, estado y versión. Cada predicción conserva valor, validez, instante representado, disponibilidad y condición de nueva o retenida. |
| Métricas e informe | Distinguir coste de calcular, retraso del algoritmo y tiempo representado. Compartir máscaras por comparación. Publicar también cobertura individual, fallos, P95, picos y tiempo fuera de tolerancia. Recalcular desde trazas sin invocar el estimador. |
| Intercambio | Perfil versionado, metadatos JSON y bloques numéricos con tipo y orden explícitos. Conservar el intercambio CSV para laboratorios. Definir límites y compatibilidad antes de admitir archivos en el navegador. |

### Rendimiento con evidencia

El [piloto local](ACELERACION.md) midió 5,901 ms con cuatro trabajadores frente a 15,765 ms en la ruta C++ secuencial de ocho semillas. Es una medición de dos métodos para una familia IBR y excluye preparación y figuras. El presupuesto de 10 ms solo es evaluable cuando especificamos si corresponde a una actualización, un registro, un lote o el ciclo completo.

- **CPU.** Separar entrada, JIT, cálculo, puntuación, bootstrap, escritura y generación de gráficos. Medir una traza, ocho semillas, 60 bloques y el estudio completo. Registrar arranque, mediana y dispersión en caliente, memoria máxima, bytes escritos, hardware, versiones, precisión y fallos. Repetir alternando orden y con presupuesto de hilos fijo.
- **C++17.** Usar bloques, búferes contiguos y estado explícito. Probar particiones arbitrarias, reinicio y límites de memoria. Reutilizar entradas y trabajo previo solo si los estados y máscaras coinciden. Limitar hilos internos de BLAS. Mantener ABI 1 y una referencia reproducible.
- **Navegador.** TypeScript y Web Workers con lotes transferibles, cancelación, estimación del tamaño y reanudación. Compilar con Emscripten. Probar [SIMD](https://emscripten.org/docs/porting/simd.html) en un binario opcional. Para [pthreads](https://emscripten.org/docs/porting/pthreads.html), separar el binario con memoria compartida del portátil y comprobar aislamiento de origen antes de cargarlo.
- **GPU.** Comenzar con una carga independiente y suficientemente grande. Medir copias, compilación, sincronización, precisión y punto de equilibrio frente a la mejor CPU verificada. Conservar el backend como experimental cuando el beneficio sea incierto. Una segunda base de código en Rust solo se justifica con evidencia de una ventaja concreta.

### Servidor y distribución

1. Mantener la guía en GitHub Pages. El laboratorio se sirve como activos estáticos. Un perfil Docker con Caddy puede proporcionar HTTPS y cabeceras COOP/COEP en un origen propio. Las pruebas de despliegue deben cubrir también un alojamiento ordinario sin memoria compartida. El servicio web puede operar sin instancias dedicadas a simulaciones.
2. Permitir que el investigador importe un conjunto compatible o elija un perfil local con datos públicos pequeños. Mostrar memoria y soporte antes del cálculo. Ofrecer la CLI para conjuntos grandes, dependencias de Python y simuladores. El editor futuro acepta métodos portables con contrato y recursos acotados. Mantener la ejecución de módulos aislada de credenciales de publicación.
3. Empezar con un índice estático revisado. Añadir FastAPI, PostgreSQL y almacenamiento de objetos solo si el volumen de revisiones lo requiere. Estimar transferencia, almacenamiento y retención. La carga voluntaria presenta una vista previa y una lista de campos admisibles. Separar declaración, integridad, recálculo de métricas y réplica independiente. Un hash por sí solo no demuestra que el algoritmo se ejecutó correctamente.

### Qué produce cada simulador

| Fuente | Entrega inicial | Condición para comparar |
| --- | --- | --- |
| [OpenDSS](https://opendss.epri.com/PowerFlow.html) | Estado del alimentador IEEE 13, fases, taps y cambio de carga o regulador | Contrastar magnitudes y ángulos en buses energizados. Mantener dominio fasorial y cadencia real. Una portadora sintetizada recibe una identidad nueva. |
| [ANDES](https://docs.andes.app/en/latest/) | Flujo convergente y estabilidad transitoria, caso IEEE 39 sujeto a disponer de datos dinámicos y derechos comprobados | Identificar marco angular, muestreo, variables de bus y velocidad de máquina. Evitar usar automáticamente la velocidad del rotor como frecuencia local. |
| [ngspice](https://ngspice.sourceforge.io/docs.html) y EMT | Línea acoplada calibrada, después alimentador completo y segunda red validada | Comprobar estado inicial, modelo, convergencia al refinar el paso, filtrado antialiasing y retraso. Los voltajes instantáneos por sí solos no proporcionan una frecuencia verdadera inequívoca durante una falta. |
| PMU física | Registro bruto con procedencia y sincronización verificables | Exigir referencia independiente e incertidumbre para declarar exactitud. Si falta, medir acuerdo entre canales o disponibilidad. |

## Secuencia inicial de versiones

Las ampliaciones de 0.5.0 a 0.7.0 figuran al inicio del documento. Las pruebas del navegador y el contrato físico pueden desarrollarse en paralelo. Ninguna fecha depende de suponer aceleraciones aún sin medir.

| Hito | Trabajo asociado | Prueba de salida |
| --- | --- | --- |
| [0.4.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/14) | [#200](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/200) | Verificar la revisión publicable, paquete limpio y evidencia de distribución antes de solicitar firma. |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | [#201](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/201), [#202](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/202), [#203](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/203), [#204](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/204), [#211](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/211), [#212](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/212), [#214](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/214), [#215](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/215), [#216](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/216), [#217](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/217), [#218](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/218), [#219](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/219), [#224](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/224), [#228](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/228), [#229](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/229), [#230](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/230), [#231](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/231), [#232](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/232) | Cada ID conserva identidad, supuestos y límites explícitos. Probar el método propio, la corrección de fallos y una línea base reproducible de costes. |
| [0.6.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/16) | [#205](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/205), [#206](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/206), [#207](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/207), [#220](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/220), [#233](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/233), [#234](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/234), [#235](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/235), [#236](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/236), [#237](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/237) | Reanudar lotes sin duplicados, demostrar paridad del primer núcleo candidato y exportar casos reproducibles con su dominio físico. |
| [0.7.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/17) | [#208](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/208), [#209](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/209), [#210](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/210), [#221](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/221), [#225](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/225), [#226](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/226), [#238](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/238) | Separar ajuste y confirmación. Auditar las 1.120 combinaciones iniciales, ensayar al menos 60 bloques por condición estocástica compatible y contabilizar las exclusiones. Separar conclusiones analíticas, EMT y de campo. |
| [0.8.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/18) | [#239](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/239), [#240](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/240), [#241](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/241), [#242](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/242) | Dos métodos identificados en dos navegadores, informe contrastado en CLI, cancelación y pruebas de tráfico que descarten cargas implícitas. |
| [0.9.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/19) | [#243](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/243), [#244](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/244) | Revisar una publicación de prueba y su retirada. Aceptar o descartar cada aceleración según precisión y coste total. |

## Qué revisa cada parte

- **Autor del método.** Publica hipótesis, configuración, dominio admitido, coste de arranque, dependencia de muestras futuras y casos en que falla.
- **Revisor de ingeniería eléctrica.** Reconstruye una señal o estado desde una fuente independiente y comprueba unidades, referencia física, régimen de validez y tiempos.
- **Revisor numérico.** Verifica máscaras, agregación y efecto pareado desde registros crudos. Controla fuga del conjunto de ajuste y sensibilidad al reloj y a los pesos.
- **Usuario externo.** Reproduce un caso desde una instalación limpia, incorpora su estimador y verifica un informe sin acceder a la implementación original. Debe poder explicar un resultado retenido y localizar el bloque que lo originó.
