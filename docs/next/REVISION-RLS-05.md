# Revisión de diagnóstico y RLS · hito 0.5

Árbol local `55b20c6c3fa5bcc3d8735c5ec6c46dbd2e1a7b60`. Las fuentes históricas se identifican en cada protocolo. Se preservaron los valores predeterminados y las campañas anteriores.

## #230 · Diagnóstico de valores extremos

Se revisaron los controles de interpolación y tiempo refractario ZCD, selección de polos y energía Prony, historial y condicionamiento RLS, y diferencias escalares y vectoriales TKEO. La [evidencia 230-v1](DIAGNOSTICO230.md) conserva salidas originales, máscaras y ventanas de soporte propio y común. Los casos incluyen ruido, cambio de signo, continua decreciente, tono casi degenerado, rampas y escalón.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/test_outlier_audit.py tests/test_outlier_prony.py tests/test_outlier_tkeo.py tests/test_outlier_zcd.py -q
```

32 pruebas aprobadas y una omitida inicialmente por falta de `OFB_P03_REPO`. La prueba omitida se ejecutó después con P03 fijado y pasó. Los controles respaldan los mecanismos específicos. Los resultados deterministas no prueban superioridad general.

## #249 · Historial medido

La opción `measured-v1` espera dos observaciones decimadas. Con decimación 50 y media 20, los índices 49 y 99 envejecen el prior y 149 inicia el ajuste. La primera salida válida se desplaza de 999 a 1099, es decir, 10 ms adicionales a 10 kHz. El tono nominal histórico produce 40,250766 Hz en 2106 y el historial medido produce 60 Hz. Las pruebas cubren entradas breves, reinicio, bloques irregulares y otras cadencias. La validez indica el llenado de la media y no garantiza excitación.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/unit/estimators/test_rls_startup_policy.py tests/unit/estimators/test_rls_covariance_policy.py tests/test_rls_policies.py -q -k "not actual_registry_matches_replay"
```

33 pruebas acumuladas aprobadas en esta revisión. La comparación integral de las 60 filas se excluyó de esta invocación para evitar carga concurrente. La [tabla registrada](evidencia/rls-249-250.csv) y el protocolo [RLS249](RLS249.md) conservan los resultados originales y candidatos. El caso de cambio de signo entre instantes decimados expone una limitación de observación.

Con `PYTHONPATH=src`, `OFB_P03_REPO=C:/Users/walla/Documents/Github/paper-P03-sgsma-frequency-estimators-benchmark` y los hilos OMP, OpenBLAS y MKL limitados a uno, se ejecutó además `build/v224/Scripts/python.exe -m pytest tests/test_outlier_audit.py::test_pinned_study -o addopts='' -q`. Una prueba integral aprobada en 56,70 s.

## #250 · Covarianza normalizada

La opción Joseph añade `KKᵀ` fuera de la división por λ con varianza de observación normalizada unitaria. Se contrastaron parámetros y covarianza con mínimos cuadrados ponderados por prefijo para λ de 0,85, 0,99 y 1 y ambos arranques. Una prueba independiente verifica también la identidad de actualización de rango uno para λ de 0,9 y 1.

Los controles cubren finitud, definición positiva, regresores casi nulos, reinicio y secuencias largas. Los límites y la salida entregada se conservan en la campaña. La reducción del error en algunos casos coexiste con mayor error de salto de fase y retraso en escalón. Se mantiene la opción explícita. Las dos pruebas independientes nuevas y las 33 pruebas enfocadas anteriores pasaron.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/test_review_filters05.py -o addopts='' -q
```

La revisión no recomienda promover valores predeterminados. El resultado depende de excitación y de la normalización elegida.

## #255 · Historial y proyección

Las pruebas de ramas comparan el estado previo a la intervención y verifican la solución ponderada independiente de la recursión sin realimentación. La reproducción completa se ejecutó con la fuente P03 exportada del commit `1f0a249989574fd7be402192597ed5a9b46ab220` y un hilo numérico. Se generaron el resumen y los arreglos en un directorio temporal. El árbol de trabajo actual de P03 no coincidía con la huella fijada, por lo que se usó `git archive` mediante `export_tree`. La instalación principal carecía de Numba. La reproducción se ejecutó con `build/v224`.

En el compuesto histórico, cambiar λ desde el inicio y desde un prefijo común da trayectorias distintas. Las ramas sin realimentación persistente carecen de ángulo crudo durante 200 ms. Las salidas proyectadas siguen disponibles. El [protocolo RLS255](RLS255.md) distingue ambas máscaras y mantiene pendiente la atribución cuantitativa entre sesgo de modelo, ruido y realimentación.

```powershell
.venv-ofb/Scripts/python.exe -m pytest tests/test_rls_history.py -o addopts='' -q
build/v224/Scripts/python.exe -m scripts.rls_history --source <fuente-p03-exportada>/src --output <directorio-nuevo>
```

Siete pruebas aprobadas. La reproducción integral generó su resumen y completó las comprobaciones de estado y soporte. Los resultados son diagnósticos deterministas. Se requiere validación independiente antes de cambiar el estimador.
