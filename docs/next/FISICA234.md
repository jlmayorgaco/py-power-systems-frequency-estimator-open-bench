# Intercambio físico

El formato `ofb-physical-v1` contiene metadatos JSON y matrices NumPy sin objetos en un archivo NPZ. `save_record` crea un archivo nuevo y devuelve el SHA-256 del contenido lógico. `load_record` verifica el digest y valida los ejes. Conservar el digest por separado permite detectar sustituciones del archivo completo.

Los dominios son tensión analítica, abc instantánea, tensión reconstruida, fasor, informe PMU y medición. Las matrices tienen forma (muestras, canales). Los fasores usan números complejos y declaran magnitud RMS o pico. La tensión en pu requiere una base en voltios. La convención especifica seno o coseno y orden de fases. Se declaran bus, canales, revisión, digest de origen, reloj en segundos, cadencia, paso del solver, eventos, remuestreo, incertidumbre y transformaciones. La máscara booleana indica muestras utilizables. Los saltos de reloj conservan la cuadrícula declarada.

La referencia en Hz requiere un eje idéntico al de entrada. Una referencia independiente permite evaluar exactitud, una analítica permite medir error frente al objetivo y un proxy permite describir acuerdo. Sin referencia no hay puntuación. Una fase estimada a partir de la entrada no puede declararse independiente. El adaptador debe declarar honestamente la procedencia y las transformaciones. El digest protege integridad, no certifica independencia física.

Una reconstrucción desde fasores pertenece al dominio reconstruido y requiere una cadena de transformación. No representa una simulación electromagnética. El tiempo de ejecución del simulador debe registrarse por separado del coste del estimador.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
& ./.venv-ofb/Scripts/python.exe -B -m pytest tests/test_physical.py -q
```

## Informe de frecuencia

`frequency_report(record, time, estimates, comparison="target_error", valid=mask)` conserva la procedencia en `input`, las muestras previstas en `expected` y el número de pares válidos en `score.n`. El RMSE en Hz usa la intersección de la máscara de referencia, la de salida y las estimaciones finitas. La resta se calcula en doble precisión antes de elevar al cuadrado. Los registros con máscaras implícitas de NumPy se rechazan para evitar que se pierda la máscara al guardar.

El esquema `ofb-physical-score-v1` admite los argumentos opcionales `simulator_elapsed_s` y `estimator_elapsed_s` medidos por el llamador. Cada tiempo ausente queda como `null`. El paso del solver y el intervalo de muestreo pertenecen a la señal, y no sirven para deducir el coste de ejecución. El contrato previo de `score_frequency` se mantiene.
