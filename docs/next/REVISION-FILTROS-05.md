# Revisión técnica de filtros y medición · hito 0.5

Revisión local del árbol `55b20c6c3fa5bcc3d8735c5ec6c46dbd2e1a7b60`. Las revisiones históricas se identifican por separado. No se modificaron implementaciones durante esta revisión.

## #204 · Geometría UKF

Se verificaron los momentos ponderados con una matriz correlacionada y un contraejemplo de filas de Cholesky. Una prueba independiente usa una covarianza con correlación negativa. `tests/unit/estimators/test_sigma_points.py` comprueba también reinicio y prefijos. La identidad de código cambia entre `80c0a80eb127961cbd0795d1f894996470e951ad` y `2f9736487cec7de15113004efabe31709a927ddf` y sus huellas constan en [la evidencia](evidencia/kalman212/controls.json).

Se exportaron ambos árboles con `scripts.frozen_source.export_tree` y se ejecutó el UKF por defecto a 10 kHz con 20 000 muestras. Para esta comprobación se usó fase cero y seno de fase integrada. Los valores son RMSE en Hz sobre muestras válidas.

| Entrada | Anterior | Corregido | Inválidas antes y después |
| --- | ---: | ---: | ---: |
| 59,5 Hz | 0,6008557851 | 1,1640188818 | 333 |
| 60 Hz | 1,0362469885 | 1,1521536288 | 333 |
| Rampa 59,5 + t Hz | 1,7575502046 | 1,1382026121 | 333 |

La construcción usa `sin(2*pi*phase)`, con fase en ciclos `59.5*t`, `60*t` o `59.5*t+0.5*t**2`. La distinta asociación de operaciones respecto de #212 explica las pequeñas diferencias numéricas en el tono. Se confirma la geometría y se documenta el cambio de comportamiento. El [estudio #212](CALIBRACION212.md) analiza el seguimiento de frecuencia. Estos controles no acreditan una mejora general.

Comprobaciones ejecutadas

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/unit/estimators/test_sigma_points.py -q
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_filters05.py -q
```

Resultado de esta etapa 3 y 1 pruebas aprobadas, respectivamente.

## #211 · ROCOF firmado de Taylor

DynamicPhasor y TFT usan el fasor de coseno `X=A−jB`. Con la base `τ^m`, la segunda derivada es dos veces el coeficiente cuadrático. El ROCOF es `Im(X″/X−(X′/X)²)/(2π)` en Hz/s. La frecuencia suma la nominal al término de fase de primer orden.

Las pruebas cubren ambas nominales, pendientes −1, 0 y +1 Hz/s, orden uno sin segunda derivada, silencio, valores no finitos, reinicio y equivalencia por lotes. Las pruebas adicionales comprueban que una ventana inválida borra el ROCOF retenido. Una salida retenida pertenece al último marco completo. Su tiempo de medición es el centro del marco y su disponibilidad llega al último índice del marco. La retención no incorpora muestras futuras.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/unit/estimators/test_taylor_ramp.py -q
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_filters05.py -q
```

14 pruebas de Taylor aprobadas y 7 acumuladas de revisión aprobadas. Las pruebas sintéticas no evalúan señales instrumentales. Fórmula y exclusiones en [la guía](../guide/protocols.md).

## #201 · Límites de frecuencia y ROCOF

Se comprobaron los cuatro perfiles P/M a 50/60 Hz, límites positivos y negativos, unidades, sesgo inyectado, referencia limpia, valores ausentes y no finitos. La cuadrícula conserva el número esperado y el válido. FE se expresa en mHz y RFE en Hz/s. Un método sin ROCOF directo queda sin resultado de RFE. La prueba de exportación confirma la ausencia de ROCOF para ZeroCrossing.

La referencia de límites y exclusiones está en [la guía](../guide/protocols.md), secciones 6.3 y 6.5 y tablas 3, 6 y 7 de la edición 2018. El límite genérico anterior conserva su identidad histórica. La revisión comprueba la implementación y la trazabilidad declarada, sin validar de forma independiente el texto completo de la norma. TVE, sincronización, instrumentación e incertidumbre quedan fuera. No se emite certificado PMU.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/unit/test_iec_2018.py tests/integration/test_iec_screen.py -q
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_screens05.py -q
```

10 pruebas de perfiles y exportación aprobadas, más 5 pruebas independientes de límites y denominadores. Criterios de software comprobados dentro del alcance indicado.

## #202 · Trayectorias deterministas y resultados

Se ejecutó dos veces `screen(..., [])` con los valores predeterminados del comando `ofb iec-screen`. Se obtuvieron 20 casos y 60 evaluaciones de DynamicPhasor, TFT y ZeroCrossing. Cada método recibe la misma señal del caso. Las rampas se integran en fase, incluyen ambos extremos y excluyen 2 o 7 informes por borde según la clase. La puntuación usa la última salida disponible sin desplazar el tiempo.

Los archivos de ambas ejecuciones coincidieron byte a byte. SHA-256 de `reports.csv` fue `b1c8aec5c0296e14e2674c2971b43b5466f06bf81cd4708802b757db3266af0f` y de `summary.json` fue `07915349305cf3024abe31b2f04f55abf595c09a781da0dcaebbab8da44708ec`. Los resultados de la rampa ascendente P de 60 Hz excedieron el límite FE de 10 mHz. Los máximos fueron 59,902, 59,526 y 13,048 mHz respectivamente. La [guía](../guide/protocols.md) conserva el ejemplo legible.

```powershell
.venv-ofb/Scripts/ofb.exe iec-screen -o artifacts/screen-a
.venv-ofb/Scripts/ofb.exe iec-screen -o artifacts/screen-b
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_screens05.py -q
```

La ejecución de revisión usó directamente `openfreqbench.application.iec_2018.screen` en dos directorios temporales. Las 6 pruebas independientes acumuladas pasan, incluida la conservación de informes ante fallos. Los archivos completos deben generarse en un directorio nuevo para inspeccionar configuraciones y huellas. La prueba usa señales deterministas de fase A y no mide incertidumbre instrumental.

## #203 · Rendimiento CKF y paridad

Se revisaron `scripts/benchmark_sigma.py`, el núcleo compartido y las revisiones `80c0a80` y `a643abc`. La comparación conserva máscaras y exige tolerancia absoluta de 10⁻⁸ Hz con tolerancia relativa cero. Los controles usan tono, ruido y rampa, semilla 123 y un hilo numérico. El tono tiene 50 000 muestras y los otros dos 20 000. Se conserva la huella de tensión y el entorno en [la evidencia original](PROTOCOL-EVIDENCE.md).

Los cinco tiempos originales del bucle CKF dieron medianas de 2,892 s y 1,817 s. La razón de 1,59× corresponde al bucle con objetos de salida. El cambio de geometría UKF queda excluido. Los tiempos de matriz completa dependen de otros métodos y de la exportación. La evidencia de ejecución de matriz de la guía usa otra carga y no permite atribuirle esta razón.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/unit/estimators/test_ckf.py -q
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_filters05.py -q
```

19 pruebas CKF y 8 pruebas acumuladas de revisión aprobadas. La prueba nueva compara la secuencia completa con ejecución por bloques y reinicio. El [perfil retrospectivo](PERFIL-CKF-203.md) complementa la revisión con dos matrices CLI y tiempos separados del núcleo. No documenta la selección histórica del objetivo.
