# Reducción de la matriz de catálogo

El perfil #238 conserva los 1.120 pares originales de escenario y método, además de dos variantes. Los bloques estocásticos son 60 y los controles deterministas se ejecutan una vez. El lector verifica el digest de cada archivo, la identidad del corredor y de cada entrada, el inventario, el orden de métodos y la cuadrícula temporal. La reducción consume trazas guardadas. El primer comando de simulación recupera los ficheros de la revisión `90a25922c2a7f8473055fcd285785f0e8573708f` con `git archive` desde un clon con ese historial. El registro de esa revisión conserva las versiones de RLS y Hilbert_IF de la campaña original. El ejecutor histórico comprueba la identidad de la implementación y de cada punto de control. En un destino nuevo se generan todos los registros. En una carpeta con trazas verificadas solo se calculan los bloques ausentes. La reducción posterior comprueba los contenidos y reconstruye las tablas.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$py = './.venv-ofb/Scripts/python.exe'
& $py -B -m pytest tests/test_reduce238.py -q
& $py -m scripts.reproduce238 --output artifacts/program/qualify238 --workers 9
& $py -B scripts/reduce238.py --evidence artifacts/program/qualify238 --output artifacts/program/reduced238-v2
& $py -m scripts.audit238
```

Cada diferencia es el RMSE del candidato menos el de ZeroCrossing sobre las mismas muestras finitas de referencia y ambas salidas. Se exige 95 % de la ventana prevista y 95 % de los bloques planificados para publicar una media. El error estándar usa la desviación entre diferencias de bloque dividida por la raíz del número de bloques elegibles. Un control único carece de error estándar estimable. Los percentiles absolutos, máximos y cambios de signo describen diferencias por bloque. Los presupuestos de 200 y 800 muestras filtran la latencia estructural declarada del candidato. El ancla conserva su papel de comparación aunque exceda el presupuesto.

Los resultados separan nominal, calibración, dominio y acceso. `blocks.csv` conserva estados y cobertura, `cells.csv` conserva denominadores y resultados omitidos, `strata.csv` suma denominadores. La sensibilidad promedia primero escenarios por método y luego métodos o familias con pesos iguales. Los resultados son exploratorios, con conjuntos de métodos elegibles distintos según estrato. La figura resume celdas publicadas por presupuesto.

El registro histórico y los fallos permanecen separados de esta campaña. Los resultados requieren revisión independiente de ingeniería antes de formular conclusiones físicas.

## Denominadores y vigencia

Los bloques planificados se cuentan por escenario y método. Los pares incompatibles, sin referencia independiente o sin partición de entrenamiento tienen cero bloques planificados. El control negativo conserva su planificación y se retiene de la comparación. Los límites de latencia y cobertura retienen resultados de métodos planificados, por lo que permanecen en el denominador. Los estados de clasificación y las filas de bloques permiten distinguir las causas.

La cobertura mide la fracción de muestras con salidas finitas de ambos métodos y referencia. En TKEOBackwardV1 y ZeroCrossing.measured-v1 una salida válida puede mantenerse indefinidamente después de la primera medición aceptada. La cobertura incluye esas salidas retenidas y no estima la frecuencia de mediciones nuevas. El ancla ZeroCrossing conserva su política histórica de validez, que puede emitir el valor inicial antes de medir un período. La variante measured-v1 se informa por separado.

Los tiempos corresponden a la cuadrícula de 10 kHz desde el reinicio. Las ventanas son intervalos de índices semiabiertos. La ventana posterior comienza una muestra después del evento nominal. En escenarios sin evento se usa el origen temporal convencional del protocolo. Las diferencias de RMSE son comparaciones pareadas sin desplazamiento temporal.

## Auditoría numérica

En la corrida con 558 entradas se verificaron 281.232 filas por bloque y 14.112 resúmenes por celda y ventana. Un segundo cálculo comprobó las salidas de tres métodos en 1.673 ejecuciones. No se detectaron diferencias numéricas. La reducción con una instalación nueva de la rueda reprodujo los CSV, el JSON y la figura. Se excluyó la reproducción de señales sin referencia analítica. Esta comparación queda separada del panel de 16 métodos de #209.

## Exploración sin conexión

Después de verificar los resultados, genere el informe en una carpeta nueva.

~~~sh
python -m scripts.explore238 --evidence artifacts/program/qualify238 --results artifacts/program/reduced238-v2 --output artifacts/program/explorer
~~~

Abra `index.html` con los archivos adyacentes. Cada escenario carga únicamente su bloque 0 y toma el tiempo del evento registrado como origen. El gráfico muestra de −50 a +250 ms, o de −20 a +60 ms al ampliar. El selector de ventana modifica el resumen de todos los bloques. Las filas con cero intentos conservan su estado. Los tres CSV del pie permiten comprobar las cifras sin el navegador. Solo use resultados revisados del protocolo registrado.
