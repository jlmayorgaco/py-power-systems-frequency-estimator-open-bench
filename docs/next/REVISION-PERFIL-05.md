# Perfil de producción · #232

## Alcance y revisión

Se ejecutó la campaña real de 2 700 registros con el corredor de producción y 12 trabajadores. La revisión base fue `6ebed2b55e56a1de43f1c0cf82fc9955dc001c80`. El instrumento local añade temporizadores sin modificar estimadores. El código P03 se extrae y verifica desde `1f0a249989574fd7be402192597ed5a9b46ab220`. El panel usa 16 métodos y muestras float64 a 10 kHz. Hay 43 condiciones de 8 001 muestras y dos de 6 001 (H01 y H02). Se mantienen las 45 condiciones y 60 bloques de #209.

Windows 11, Intel64 Family 6 Model 170, 22 CPU lógicas, Python 3.13.9, NumPy 2.5.5, OpenBLAS y un hilo nativo por trabajador. La tarjeta y los resultados están en el [resumen](evidencia/perfil232-produccion-resumen.json). Los campos de ruta de las bibliotecas se omitieron al publicar. Hubo carga compartida durante los primeros ~1 250 registros, incluidos controles de interfaz, otra reproducción y una instalación. Los tiempos son descriptivos.

## Campaña completa

| Medida | Resultado |
| --- | ---: |
| Extracción y verificación de fuentes | 1,85 s |
| Tiempo de pared del conjunto de trabajadores | 1 601,31 s |
| Rendimiento de pared | 1,686 registros/s |
| Pico RSS muestreado del árbol | 1 715 990 528 bytes |
| Validación posterior contra #209 | 55,04 s |
| Registros verificados | 2 700 |
| Máxima diferencia de frecuencia | 0 Hz |

La comparación verificó tiempos, tensión, referencia, máscaras, valores y etiquetas de fallo. Se conservaron los dos fallos históricos. El pico muestreado puede omitir máximos breves y contar páginas compartidas más de una vez. La validación queda fuera del tiempo del conjunto de trabajadores. Los archivos completos ocupan aproximadamente 3,26 GB.

La [tabla por registro](evidencia/perfil232-produccion-tiempos.csv) contiene tiempos de pared de cada trabajador. Las sumas siguientes se solapan entre procesos y no se suman al tiempo global.

| Etapa | Segundos acumulados de trabajadores |
| --- | ---: |
| Prony | 10 259,92 |
| Koopman | 5 659,39 |
| ESPRIT | 2 483,73 |
| Escritura NPZ | 515,12 |
| UKF | 43,11 |
| IPDFT | 36,31 |
| Huella de control | 34,95 |
| Generación de entrada | 3,14 |

Sobre los 19 167,09 s acumulados de ejecución por registro, Prony representa el 53,53 %, Koopman el 29,53 % y ESPRIT el 12,96 %. El próximo candidato para optimización es la descomposición de Prony. Cambiar el algoritmo requiere otra prueba de valores, máscaras y fallos.

El proceso de diagnóstico se ejecutó antes de la campaña y pudo preparar cachés de disco. La campaña fue una predicción nueva, con caché de compilación potencialmente preparada. El tiempo de compilación inicial no se puede deducir de su tiempo de pared.

## Diagnóstico y reporte

Un proceso independiente perfiló F34, bloque 0, con sobrecoste del perfilador. Se conservan sus [llamadas y tiempos](evidencia/perfil232-solver-diagnostico.json). Las categorías exclusivas aproximan tiempo visible a Python. Las llamadas inclusivas pueden anidarse. Los solvers dentro de Numba no quedan desglosados por cProfile. El [experimento sin JIT](REPETICIONES232.md) caracteriza el modelo de referencia por separado.

Se reprodujo el informe completo de #209 en 67,28 s. Lectura y reconstrucción verificadas ocuparon 49,86 s, puntuación 5,67 s, intervalos y efectos 3,64 s, persistencia y otros costes 3,32 s, figuras 4,07 s y HTML 0,31 s. El total de tablas incluye sus etapas internas. Esta reproducción no vuelve a calcular las predicciones. La medición original de 67,28 s precede a la escritura del inventario. El ejecutor actual guarda también el manifiesto enlazado desde el HTML y mide esa etapa aparte con la clave `inventory`.

Los [controles intercalados](evidencia/perfil232-produccion-controles.json) incluyen cinco repeticiones calientes de TKEO escalar y por bloque y de adquisición repetida y reutilización de ocho entradas. Se verifican valores, máscaras y estado antes de comparar. La mediana TKEO fue 21,21 ms frente a 15,64 ms. Dos trabajadores perdieron frente a uno en el [perfil anterior](PERFIL232.md). No se infiere una aceleración de toda la matriz a partir de estos controles.

## Reproducción

Requiere el entorno de panel y un checkout Git P03 fijado. El directorio de salida debe ser nuevo y disponer de espacio suficiente.

```powershell
$env:PYTHONPATH = 'src'
$py = './build/v224/Scripts/python.exe'
$paper = '../paper-P03-sgsma-frequency-estimators-benchmark'
& $py -B -m scripts.profile232_production --paper-repo $paper --baseline artifacts/209/run --output artifacts/profile232-full-new --workers 12 --full
& $py -B -m scripts.profile232_production --paper-repo $paper --baseline artifacts/209/run --output artifacts/profile232-report-new --workers 1 --replay
& $py -B -m scripts.profile232_production --paper-repo $paper --baseline artifacts/209/run --output artifacts/profile232-diagnostic-new --diagnostic-only
& $py -B -m pytest tests/test_profile232_production.py -o addopts='' -q
```

Tres pruebas de instrumentación aprobadas. Los fallos de validación se guardan antes de terminar con error. El modo completo ejecuta una sola campaña. Las cinco repeticiones corresponden a controles asequibles, con orden rotatorio. El perfilador no separa con precisión cada llamada nativa del solver. La caracterización sin JIT altera la ruta de ejecución y no estima su coste compilado.
