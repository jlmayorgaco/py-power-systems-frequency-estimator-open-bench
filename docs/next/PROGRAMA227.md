# Plan de validación y ejecución local

El trabajo de [#264](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/pull/264) mantiene separados el estudio SGSMA de #209, la calificación exploratoria del catálogo, la validación con simuladores y el laboratorio. El objetivo es que un investigador pueda aportar un método y saber qué tensión recibió, cuándo produjo una salida, con qué referencia se comparó y qué observaciones se descartaron.

## Cómo empezar

1. Para inspeccionar una señal, siga el [laboratorio en el navegador](LAB240.md). Ejecute 60 bloques de la rampa con los dos controles. Exporte el JSON y compruebe el resultado en Python.
2. Para proponer un estimador use el adaptador de Python, o pruebe el [ejemplo C++](SDK242.md) en el navegador. Identifique el método, sus parámetros, el calentamiento y el tiempo físico de sus estimaciones. Mantenga los resultados privados hasta la revisión.
3. Para comparar algoritmos, fije una referencia, las semillas, los presupuestos de latencia, los criterios de validez y los contrastes **antes** de observar el conjunto de confirmación. Conserve errores de ejecución y casos sin cobertura. Use la [matriz registrada](CATALOGO238.md) para decidir qué comparaciones son interpretables.

## Entregas y revisión

| Prioridad | Entrega | Evidencia y condición para avanzar |
| --- | --- | --- |
| P0 | [#221 · Tiempos](TIEMPOS221.md) | 60 ensayos de confirmación, repetición en Windows y Linux. Solo un contraste admisible a 80 ms. Revisar independientemente los relojes y los límites de generalización. |
| P0 | [#225 · Ruido](RUIDO225.md) | 3.960 entradas por partición. Revisar colas, ocupación y potencia frente al [control Monte Carlo](evidencia/programa/ruido225-mc.json). |
| P1 | [#259 · TKEO](TKEO259.md) y [#260 · Cruces](CRUCES260.md) | Conservar las versiones históricas. El FIR perjudica los casos limpios y la abstención pierde cobertura. Reservar otra partición para probar los umbrales de cruce. |
| P1 | [#232 · Perfil](PERFIL232.md) y [Koopman](DESCOMPOSICION232.md) | Separar el tiempo de repetir la puntuación del coste de predecir. Verificar el coste en frío en una futura regeneración instrumentada. |
| P2 | [#233 · C++](NATIVO233.md) y [#244 · SIMD, GPU](SIMD244.md) y [Wasm con hilos](HILOS244.md) | Usar el backend nativo solo de forma explícita. Repetir en otra máquina antes de cambiar la ruta predeterminada. |
| P2 | [#234 · Contrato](FISICA234.md), [#235 · OpenDSS](DSS235.md), [#236 · ANDES](ANDES236.md), [#237 · EMT](EMT237.md) | El flujo de potencia, el fasor y la onda instantánea requieren referencias distintas. Verificar los modelos con fuentes externas antes de afirmar exactitud de frecuencia de bus. |
| P3 | [#238 · Catálogo](CATALOGO238.md) | Conservar las [1.120 clasificaciones](evidencia/catalog238.csv) y las dos variantes por separado. Verificar elegibilidad y los requisitos de #212 antes de promover resultados. |
| P3 | [#239 · Paridad](PARIDAD239.md), [#240 y #241 · Laboratorio](LAB240.md) | Validar la incorporación con un investigador nuevo. Mantener la guía pública en su ubicación actual. |
| P3 | [#242 · Métodos](SDK242.md), [#243 · Revisión privada](REVISION243.md) | Revisar el aislamiento y los procedimientos de moderación antes de cualquier servicio de publicación. |

## Lectura de los resultados

El catálogo tiene 558 entradas únicas. Hay nueve escenarios estocásticos con 60 bloques y 18 controles deterministas, más una reproducción sin referencia puntuable. Los [denominadores](evidencia/programa/estratos238.csv) por estrato contienen 22.877 ejecuciones planificadas en cada ventana y presupuesto, incluidos los controles negativos. Deben contarse una sola vez al comparar presupuestos.

| Presupuesto estructural | Intentos | Fallos | Retenidos sin comparación | Comparables tras el evento |
| --- | ---: | ---: | ---: | ---: |
| 20 ms | 22.877 | 27 | 17.829 | 5.021 |
| 80 ms | 22.877 | 27 | 3.234 | 19.616 |

La fracción de salidas finitas incluye valores retenidos. El presupuesto estructural del candidato tampoco mide el tiempo real de CPU. Ver [estados](evidencia/programa/matriz238.json), [auditoría numérica](evidencia/programa/auditoria238.json) y [sensibilidad por familia](evidencia/programa/sensibilidad238.csv). Para interpretar las diferencias de ruido, TKEO y cruces se incluyen los [intervalos](evidencia/programa/ruido225.csv), los [contrastes](evidencia/programa/tkeo259.csv) y el [detalle de casos](evidencia/programa/cruces260.csv). El informe es experimental. No acredita cumplimiento IEEE ni habilita una versión estable.

## Integración

La [revisión científica](REVISION-CIENTIFICA-264.md) y la [revisión del motor y el laboratorio](REVISION-MOTOR-264.md) cubren los 17 tickets de #264. El [estudio de Hilbert_IF](HILBERT214.md) reproduce los 27 fallos y evalúa una variante causal con semillas reservadas. Se mantiene el denominador histórico del catálogo.

Los datos privados y los insumos de terceros permanecen fuera del repositorio. La evaluación local y la revisión de metadatos son independientes. El cierre de #200 requiere verificar los artefactos publicados.
