# OpenFreqBench · Plan de trabajo 2027

**Propuesta del 28 de diciembre de 2026** · [Calendario y 69 fichas en CSV](roadmap-2027.csv) · [Seguimiento #227](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227) · [Laboratorio #362](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/362)

## Qué tendría que conseguir un investigador

Una persona escribe su estimador, ejecuta una comparación sobre señales compartidas y exporta el resultado. Otra, sin acceso al equipo original, identifica la versión del algoritmo, la entrada, los instantes válidos y las ventanas. Puede explicar una diferencia, recalcular la métrica si tiene las predicciones o repetir el estudio si dispone de la implementación y los permisos.

**Meta propuesta para diciembre de 2027.** Dos laboratorios externos completan una comparación ciega de alcance limitado, registran las discrepancias y producen un paquete que un tercero puede citar. El resultado puede ser negativo. Un acuerdo de colaboración, una revisión técnica y una eventual adopción por un comité son decisiones externas.

## Punto de partida verificado

| Superficie | Qué existe | Qué queda por demostrar |
| --- | --- | --- |
| Distribución | Última [versión estable 0.4.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.4.0). En `main` el código y [CITATION.cff](../../CITATION.cff) indican 0.5.0. | El número en desarrollo no implica que haya un tag firmado. [#274](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/274) requiere ensayar el árbol exacto que se distribuiría. |
| Investigación | [SGSMA](https://doi.org/10.1109/SGSMA65955.2026.11618772) comparó 16 estimadores y 34 perturbaciones. El [panel ampliado](../guide/panel.md) usa 16 × 40 × 60. | Separar el artículo, el protocolo ampliado y la validación del nuevo motor. Registrar cuántas entradas distintas produjo cada condición. |
| Catálogo | La [matriz](../guide/coverage.md) contiene 40 métodos y 28 escenarios, con 1.080 resultados puntuados y 40 observacionales en una corrida. | El ejemplo de CLI solo comparte entre 1 y 96 instantes según el caso. [#238](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/238) informa de 1 a 14 en la revisión del navegador. Una tabla completa puede carecer de soporte para ordenar métodos. |
| Web | En Pages hay comparación rápida, estudio pareado y catálogo. En la revisión, el enlace público con `#studio` aún abría Paired study. El [PR #371](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/371) está separado de [#361](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/361). | Los 39 controles del PR pasaron. Faltan decisión de integración, prueba del sitio servido y validación con personas. La instalación de Docker corresponde al proceso de construcción y al compilador opcional de escritorio. |
| Motores | En el PR, Rust/Wasm genera señales, calcula 23 campos, gestiona la cola y ejecuta ZCD. Python usa WASI y C++ compila localmente. Hay entrada Wasm y ejemplo Rust precompilado. | La interfaz aún usa JS. Quedan controles en Pyodide y cinco núcleos C++ opcionales. La compilación arbitraria de Rust en el navegador y la campaña completa del motor nuevo siguen pendientes. |
| Mediciones | La [PMU de campo](../guide/field-pmu.md) permite medir concordancia. El [estudio de calibrador](../guide/calibrator.md) conserva el resultado de origen. Existe una [interfaz de referencia](../guide/reference.md). | Para medir exactitud de terminal hace falta una referencia independiente y simultánea con incertidumbre conocida. Otra columna de la misma PMU no resuelve ese problema. |

El inventario inicial tenía 31 issues y un PR abierto. Se añadieron #373 y #374. El CSV enlaza los 33 issues iniciales, incluidos los dos coordinadores, y las 36 propuestas registradas en [#376–#411](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227#issuecomment-8157095072). P0–P3 son prioridades de planificación, independientes de las etiquetas originales. Las cifras son una fotografía del corte. Se usó la lista de issues excluyendo PRs porque los contadores históricos de hitos daban totales incompatibles.

## El orden de las decisiones

| Periodo de revisión | Resultado de ese corte | Ruta prioritaria | Esfuerzo |
| --- | --- | --- | --- |
| A · 2027-01-04 a 2027-01-29 | **Integridad y publicación.** Reanudar sin mezclar configuraciones, detectar pérdidas de seguimiento y evitar perder código. Decidir si el piloto web puede abrirse. | [#358](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/358), [#359](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/359), [#373](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/373), I05 | 13–22 días |
| B · 2027-02-01 a 2027-03-26 | **Primer uso y piloto.** Un investigador ejecuta F34, compara su método, explica el soporte, interrumpe y recupera. Otro inspecciona el archivo sin ejecutar código. | [#374](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/374), [#274](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/274), [#366](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/366), [#367](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/367), [#363](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/363), [#364](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/364), [#241](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/241), I06 | 27–45 días |
| C · 2027-03-29 a 2027-06-25 | **Reproducción independiente.** Congelar protocolo y adaptadores. Un segundo grupo reproduce un subconjunto antes de escalar a 38.400 evaluaciones. | [#243](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/243), [#221](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/221), [#220](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/220), [#238](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/238), [#351](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/351), [#369](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/369), [#234](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/234), I20, I33 | 42–72 días |
| D · 2027-06-28 a 2027-09-24 | **Metrología y motores.** Contrastar una referencia física con incertidumbre y publicar la cobertura exacta de cada prueba. Separar los dominios de los simuladores. | [#370](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/370), [#208](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/208), [#210](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/210), [#235](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/235), [#236](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/236), I07 | 40–70 días |
| E · 2027-09-27 a 2027-12-17 | **Estudio entre laboratorios.** Contrastar dos implementaciones independientes sobre datos reservados. Liberar un paquete citable con desacuerdos y limitaciones. | [#225](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/225), [#226](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/226), [#237](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/237), I18, I21, I24, I25 | 38–65 días |
| F · 2028-01-10 a 2028-03-31 | **Exploración y expansión.** Revisar propuestas costosas cuando haya demanda, recursos y evidencia de equivalencia. No fijar una versión por calendario. | Revisar bajo demanda | Sin asignar |

Los periodos indican cuándo revisar evidencia o decidir el siguiente tramo. No son fechas de publicación garantizadas. El trabajo con PMU se prepara en enero aunque la revisión de datos esté prevista para septiembre. Cada fila del CSV incluye prioridad, dificultad, rango de días-persona, perfil sugerido, dependencia y criterio de salida.

- **P0** bloquea una afirmación o un entregable específico. **P1** habilita adopción o validación. **P2** amplía capacidad. **P3** exige comprobar demanda. Una idea puede ser prioritaria para un objetivo futuro sin interrumpir el bloque en curso.
- **S** ocupa 1–2 días-persona, **M** 3–5, **L** 6–10 y **XL** 11–20 por primer tramo verificable. Los rangos excluyen espera por equipos, acuerdos, revisores externos y horas de cálculo sin intervención. Un lote de #369 no equivale a migrar todos los métodos.
- Hay 34 tramos prioritarios en 2027, estimados en **160–274 días-persona**. Dos personas a tres días por semana durante 50 semanas dispondrían de 300 días brutos o 240 con 20 % de reserva. Es una hipótesis de capacidad. Revisar tiempos reales cada dos semanas. Limitar el trabajo simultáneo a un cambio numérico y otro de producto o infraestructura.
- Si se alcanza el extremo alto, diferir primero la ampliación de redes #235–237 y el siguiente lote de #369. Con un único mantenedor a la misma dedicación quedan 120 días. Concentrarse en A y B, #221, I33 y el primer intercambio de #208. Mantener cualquier resultado sin revisión etiquetado como experimental.
- El conjunto completo de propuestas de 2027 suma 294–500 días-persona. No cabe entero. Las cuatro ideas del bloque F se revisan en marzo de 2028, sin capacidad reservada. El soporte de archivos Wasm y una ruta CPU funcional deben existir antes de adoptar un compilador mayor, GPU o aplicación instalable.

## Primeras entregas

| Revisión | Qué comprobar | Decisión si falla |
| --- | --- | --- |
| 8 ene | #358. IpDFT por defecto, cambio a hann-v1 y reanudación en la misma carpeta. Dos variantes del mismo estimador deben tener salidas distintas o rechazarse antes de correr. | Rechazar la reanudación incompatible y aislar resultados previos. |
| 15 ene | #359. Publicar el mapa de fallo con tono de 50,5 Hz, 12 fases y tres arranques. I05. Registrar disponibilidad de referencia, permisos y custodio. | Mantener EPLL como diagnóstico en el dominio afectado. Si falta referencia, planificar un ensayo sintético de la cadena y mantener abierto #208. |
| 22 ene | #373. Guardar, descartar o cancelar al salir del editor. Validar la vuelta y el uso por teclado sin almacenar borradores sin consentimiento. | Detener la promoción del editor a usuarios nuevos. |
| 29 ene | Revisar #371, los límites del modo experimental y los tickets de A. Congelar entradas y candidatos del piloto. | Dejar la versión en vista previa con una lista pública de limitaciones. |
| 12 feb | #374 y #274. Ensayar archivo y actualización posterior del sitio. Repetir auditoría y revisar distribución en un árbol exacto. | Posponer la firma si hay un bloqueo. La evaluación local del laboratorio puede continuar. |
| 26 feb | #363, #364 y #366. Verificar el protocolo y los casos negativos. I06. Publicar el inventario de reglas que se pueden evaluar. | Una diferencia sin explicación impide cambiar el motor de referencia. |
| 26 mar | #367 y #241. Probar el sitio desplegado y el recorrido completo con cinco personas ajenas al desarrollo. | Registrar dónde abandonan y repetir la prueba después de corregir la fricción. |

## Auditoría del proyecto

**Alcance.** Se revisaron `main` en [2277d35](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/commit/2277d35a9459249b4186beb235f21a36984fc5a3), el laboratorio en [4ea71d1](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/commit/4ea71d120e27c90a94559dff3ec4aefc33b52926), GitHub Pages, tickets, distribución, documentación, flujos de CI y pruebas dirigidas. No se revisó línea por línea cada archivo ni se ejecutó una campaña completa nueva. El recorrido de navegador fue automatizado. No se entrevistó a investigadores.

### Fallos observados y riesgos

| Evidencia | Consecuencia | Acción |
| --- | --- | --- |
| Reproducido en `main`. [Las pruebas de identidad](../../tests/unit/test_policy_identity.py) caracterizan la reutilización al cambiar la política de IpDFT y la colisión de dos variantes. La prueba de identidad de smoke sigue como fallo esperado. | Dos algoritmos pueden acabar representados por un solo resultado. Un test de caracterización verde conserva la evidencia del fallo. | #358. La clave debe incluir parámetros efectivos, versión, entrada y protocolo. Rechazar claves desconocidas o hacer visible su tratamiento. |
| Reproducido en `main`. En EPLL, 12/12, 6/12 y 1/12 fases superaron 10 Hz de RMSE final al arrancar a 45, 50 y 60 Hz. Todas las muestras de la ventana final se declararon válidas. | La marca de validez actual no demuestra que el lazo siga la señal. | #359. Verificar la detección en tonos cercanos, rampas y saltos. Informar tanto errores graves como falsos rechazos. |
| Reproducido en #371. Editar Python, ir al catálogo y regresar elimina el cambio sin advertencia. El editor explica que el borrador vive en la pestaña. | El usuario puede perder trabajo sin salir de la pestaña. | #373. Probar Guardar, Descartar y Cancelar y mantener separadas la identidad del método preparado y la del texto en edición. |
| Cribado automático en Chromium con axe-core 4.10.3 a 320, 390 y 1.280 px. Señaló desplazamiento de CodeMirror y el objetivo de 13 × 13 px de la casilla de aceleración. En comparación rápida señaló la región horizontal. | Riesgo para teclado y pantalla táctil. El foco del editor y la etiqueta pueden cambiar la interpretación. | I03. Verificar manualmente con teclado y lector, comprobar el área activable y las excepciones de [WCAG 2.2, 2.5.8](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html). Sin dictamen general de accesibilidad. |
| Auditoría local del 28 dic. `pip-audit` resolvió 31 distribuciones en este entorno de Windows y señaló Pillow 13.0.0, [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9). El aviso no indicaba versión corregida al consultar. | #274 sigue bloqueado por la política de publicación del proyecto. El hallazgo en una dependencia no demuestra que el producto active la operación afectada. | Examinar la cadena de gráficos y los perfiles opcionales. Si se separan dependencias, auditar también los extras publicados. Repetir sobre el artefacto candidato. |
| Riesgo por inspección de [Pages](../../.github/workflows/pages.yml) y [su prueba](../../tests/unit/test_pages_opt_in.py). Tras existir el tag 0.5.0, el flujo exige igualdad entre su commit y la punta que despliega. | El commit posterior rompería esa igualdad. Es una previsión del flujo, no un incidente ocurrido. | #374. Distinguir publicación de la versión, archivo inmutable y despliegue de documentación posterior. Mantener las verificaciones de firma y procedencia. |
| Inventario de Git con `git ls-tree -r -l`. De 531,9 MiB de archivos rastreados en el árbol de referencia, 499,2 MiB pertenecen a `legacy_sgsma`. Hay 92 archivos bajo `node_modules`. | Resulta difícil distinguir el mínimo ejecutable de los datos históricos. Es tamaño lógico, no una medición de transferencia. | I15. Crear un manifiesto con permisos y hashes, ensayar instalación ligera y conservar la reproducción histórica. No modificar el historial como parte de la limpieza. |

**Cómo reproducir EPLL.** Para cada frecuencia inicial usar `EPLLEstimator(config={"fs":10000.0,"nominal_hz":inicio})`, reiniciar y llamar a `update(v,t)` en 30.000 muestras. Fijar t = k/10.000 s y v = sin(2π · 50,5 · t + φ) pu. Recorrer φ de 0° a 330° cada 30°. Medir RMSE frente a 50,5 Hz y fracción de `valid` en las últimas 2.000 muestras. Es una caracterización de #359, no una prueba normativa.

**Pruebas de este corte.** 183 aprobadas, un fallo esperado por la identidad de smoke y una advertencia de ventana sin datos finitos durante la prueba de gráficos. Para repetirlas en un entorno de desarrollo compatible se usó este subconjunto.

```sh
python -m pytest -q -rx -o addopts='' tests/unit/test_policy_identity.py tests/unit/estimators/test_epll.py tests/test_timing221.py tests/integration/test_iec_screen.py tests/integration/test_reference_cli.py tests/unit/test_cmi_reference.py tests/unit/test_iec_2018.py
python -m pip_audit . --progress-spinner off --format json
```

La [prueba de navegador del PR](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/52219870453) cubrió 2.400 señales de 8.001 muestras, ocho juegos de pruebas del evaluador y las trazas ZCD. El error máximo de tensión frente a Python fue de 5,64 × 10⁻¹⁴ pu y el de referencia de 7,11 × 10⁻¹⁵ Hz. ZCD coincidió sobre entradas idénticas. Las diferencias de redondeo pueden producir hashes distintos. La campaña conjunta del nuevo motor requiere 38.400 evaluaciones de control o 40.800 si se añade un candidato.

### Experiencia de usuario y arquitectura

| Persona | Decisión que debe poder tomar | Prueba de producto |
| --- | --- | --- |
| Primer visitante | Elegir entre demostración, estudio P03, catálogo diagnóstico y método propio. | En la portada, conservar la animación de fasores y el acceso al artículo. Ofrecer rutas directas según tarea y distinguir el tamaño del catálogo del tamaño del experimento. |
| Autor de métodos | Saber qué datos ve el algoritmo, cuánto descargará y qué botón incluye su código. | El botón de ejecución debe indicar 16 controles o 17 métodos. Mostrar un bloque de ejemplo, estado de preparación, errores por línea, memoria y descarga antes de la campaña. |
| Revisor de un artículo | Ver si dos resultados son comparables y dónde difieren. | Abrir archivos sin ejecutar código. Identificar primera diferencia en entrada, versión, soporte, reloj y métrica. Exportar tabla y figura con las mismas unidades. |
| Ingeniero de protección | Entender una excursión breve y el retraso con el que llega cada dato. | Mostrar tensión, frecuencia, RoCoF cuando exista, error, señal retenida y referencia en ejes sincronizados. Ofrecer zoom al evento y descarga de los números usados. |
| Desarrollador | Añadir un método sin copiar código de otro ejecutor. | Un vector de contrato prueba CLI, navegador y reportes. Comprobar reinicio, NaN, unidades, latencia y rechazo de parámetros que no se consumen. |
| Laboratorio y mantenedor | Distinguir qué se midió de lo que puede reproducirse. | Identificar versión, licencia, entorno, referencia y revisor. Dar una ruta segura para datos restringidos y publicar solo derivados autorizados. |

**Arquitectura objetivo.** Un contrato versionado describe señal, reloj, algoritmo, parámetros efectivos, ventana, máscara y herramienta. El núcleo numérico debe poder probarse sin DOM ni red. Los adaptadores enlazan CLI, Wasm, entrada de archivos y los motores de simulación. La interfaz gestiona borradores y el almacenamiento de resultados por separado. Los informes leen los mismos registros, con versiones explícitas para cambios en las definiciones.

Mantener Python como referencia y SDK mientras se verifica cada puerto. Migrar primero los cálculos medidos como costosos. Separar del coste de estimación el arranque, transferencia, calentamiento y escritura. Conservar JS para interoperar con navegador, editor y almacenamiento cuando aporte valor. El servidor distribuye archivos estáticos. No requiere cuentas, ejecución remota del código del investigador ni un ranking público.

### Qué automatizar antes de crecer

1. **Identidad y recuperación.** Invalidar caché ante cambios relevantes. Confirmar que cancelar y reanudar con 1, 2 y 4 trabajadores conserva la misma colección ordenada de bloques, sin duplicados ni pérdida de fallos.
2. **Calidad científica.** Conservar controles de nominal constante, señal congelada, retraso, corrección retrospectiva, referencia equivocada y salida ausente. Verificar el límite del panel con 4.749 frente a 4.750 muestras válidas de 5.000. No trasladar ese umbral a otras reglas.
3. **Publicación.** Probar una instalación desde el wheel fuera del checkout y la web bajo un subdirectorio. Comparar caché fría, actualización de versión, desconexión y recuperación. Medir la duplicación de CI entre push y PR antes de cambiar controles.
4. **Datos y evidencia.** Revisar un recibo compacto sin ejecutar fuentes. Un recibo con métricas agregadas solo permite comprobar estructura y consistencia interna. Recalcular requiere predicciones y una referencia confiable. Reproducir requiere volver a ejecutar una implementación identificada. El procesamiento por pasos en Python no prueba por sí solo la causalidad si el proceso puede inspeccionar el bloque completo.

## Una vía de adopción en el entorno IEEE

**Contribución defendible.** Investigar si la aparente ventaja de un estimador se mantiene cuando se igualan la señal, los instantes de informe y los datos realmente disponibles, incluidos los períodos sin estimación nueva. Una salida retenida puede ser finita sin representar una medida nueva. Un candidato que omite muestras difíciles puede mejorar artificialmente los errores de otros métodos. Estos dos fenómenos justifican ensayos que se puedan repetir fuera del proyecto.

**Experimento propuesto.** Registrar por adelantado un caso estacionario, una rampa, una discontinuidad de fase, una perturbación compuesta y un control con huecos. Especificar la referencia en la discontinuidad. Congelar políticas, ventanas, límites de validez, contraste primario y semillas reservadas. Comparar soporte común fijo de los controles, soporte de cada pareja y soporte al incluir al candidato. Conservar cobertura individual, retención, latencia, pico y diferencias pareadas con incertidumbre. Repetir con dos implementaciones independientes y publicar discrepancias. La matriz de pruebas normativas debe tener su propio reloj, criterios y nivel de evidencia.

| Referencia pública | Aplicación al proyecto |
| --- | --- |
| [IEC/IEEE 60255-118-1:2018](https://webstore.iec.ch/en/publication/28722) | Referencia de medición. El [módulo actual](../../src/openfreqbench/metrics/iec_2018.py) implementa comprobaciones parciales de frecuencia y RoCoF directo, a 50 o 60 Hz, clases P y M, un informe por ciclo. Inventariar por separado TVE, FE, RFE, tasas, exclusiones y respuestas dinámicas. El RMSE exploratorio no determina por sí solo el resultado de una prueba normativa. |
| [IEEE C37.242-2021](https://standards.ieee.org/ieee/C37.242/6276/) | Orientar el plan de sincronización, calibración y ensayo de campo con un laboratorio asociado. Registrar trazabilidad, incertidumbre y límites de instrumentación. |
| [IEEE C37.118.2-2024](https://standards.ieee.org/ieee/1453/7077/) | Intercambio de datos. Empezar con registros reproducibles y calidad del tiempo. Verificar tramas y verificar la magnitud medida son trabajos distintos. |
| [IEEE SA · P60255-118-1](https://standards.ieee.org/ieee/60255-118-1/12318/) | La ficha consultada muestra un proyecto activo y el grupo C59. Revisar el estado antes de presentar evidencia. Conservar la edición de cada perfil. Un proyecto en curso no reemplaza una edición publicada. |
| [IEEE ICAP para PMU](https://standards.ieee.org/products-programs/icap/programs/pmu/) y [especificaciones de ensayo](https://standards.ieee.org/products-programs/standards-related/tss/) | Estudiar procedimientos de evaluación formal con personal competente. Evitar sellos de aprobación o certificación de un dispositivo por ejecutar una simulación. |
| [IEEE PES PSRC](https://ieee-pes.org/technical-activities/committees/power-system-relaying-and-control-committee-psrc/) y [proceso de desarrollo de estándares](https://standards.ieee.org/develop/) | Proponer una nota breve de evidencia al grupo pertinente tras la réplica. Describir el problema, el ensayo mínimo, contraejemplos, impacto e incertidumbre. La decisión de incorporarlo pertenece al proceso del comité. |

Se consultaron fichas y documentación públicas. La verificación cláusula por cláusula queda a cargo de revisores con acceso autorizado al texto aplicable. No se asume acceso a datos privados, un aval de IEEE ni la participación confirmada de un laboratorio.

## Cómo medir adopción

| Fecha de revisión | Meta propuesta | Evidencia y condición de parada |
| --- | --- | --- |
| 26 mar 2027 | 4 de 5 investigadores nuevos completan el ejemplo sin ayuda en 5 minutos. | Sesiones consentidas, reloj desde que se abre la página, navegador y equipo registrados. Si no llegan, separar espera de descarga, cómputo y confusión de interfaz. |
| 25 jun 2027 | Un segundo grupo reproduce un subconjunto fijado y detecta tres alteraciones introducidas. | Intercambiar la misma entrada y modificar a propósito política, reloj y máscara. Documentar cada discrepancia. |
| 24 sep 2027 | Un informe con referencia de terminal simultánea, presupuesto de incertidumbre y revisión técnica. | Si falta acceso, publicar solo la validación sintética que se pueda defender. Conservar el estado pendiente. |
| 17 dic 2027 | Dos laboratorios externos participan en una comparación ciega. Una receta y un paquete de evidencia se pueden citar por versión. | Registrar intentos fallidos y límites de divulgación. Abrir una discusión técnica solo sobre conclusiones reproducidas. |

Medir además repeticiones por terceros, instituciones que vuelven a usar el protocolo, citas de versiones concretas y contribuciones externas revisadas. No recoger telemetría del navegador ni datos de investigadores por defecto.

## Cómo usar el inventario

El [CSV](roadmap-2027.csv) es la lista detallada. Filtrar por periodo y ruta antes de ordenar por prioridad. Se conservan los códigos I01–I36 para localizar las propuestas originales. La columna `github` enlaza cada ficha con su ticket y sus criterios de aceptación. Consultar allí los responsables, las pruebas y el estado actual. Una revisión técnica automática no reemplaza las aceptaciones humanas pendientes en #221, #225, #226, #234–238 y #241–243.

La revisión mensual debe comparar cada avance contra el criterio de su ficha, actualizar la fecha de corte y documentar cualquier cambio de protocolo. Para #369, limitar cada PR a una familia y una versión de contrato. Para #208, separar la disponibilidad de datos, el diseño del ensayo y la aceptación de la medición.
