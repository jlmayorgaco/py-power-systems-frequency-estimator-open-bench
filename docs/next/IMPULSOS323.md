# Frecuencia bajo ruido impulsivo

En las 60 entradas nuevas, RAEKF devolvió una estimación válida en el 98,33 % de los instantes y EKF_Freq en el 67,42 %. La diferencia fue de **30,91 puntos porcentuales**. En la semilla 8123753, RAEKF se quedó sin una sola estimación válida durante los 1,5 s evaluados. Ninguna repetición alcanzó el soporte común necesario para comparar precisión en esta condición.

![Porcentaje válido de cada repetición. RAEKF cae al 0 % en la repetición nueva de índice 53.](evidencia/impulse323.svg)

## Qué se midió

[Protocolo #323](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/323) sobre `79ed3fd`. Se usaron cinco condiciones de [research-v1](RESEARCHER.md), 60 realizaciones por condición y dos grupos de semillas. Cada realización entrega **la misma tensión** al [candidato secuencial](../../examples/raekf_candidate.py), a ZeroCrossing y a EKF_Freq. Se reinicia el estado y se conservan los parámetros registrados sin ajuste. El primer grupo reutiliza el diagnóstico de #277. El segundo se fijó antes de medirlo. Son datos simulados a 10 kHz y 60 Hz.

El resultado principal corresponde a G3_E13_Impulsive_Outliers, intervalo [0,5 s, 2 s). Cada grupo tiene 60 × 15 000 instantes planificados. Se restan las fracciones válidas de cada pareja y se remuestrean **realizaciones completas** 10 000 veces con semilla 40918. El intervalo bilateral del 95 % usa percentiles.

| Semillas | Válidas EKF_Freq | Válidas RAEKF | Diferencia en puntos porcentuales [IC 95 %] | Repeticiones aptas para precisión |
| --- | ---: | ---: | ---: | ---: |
| 41000–41059 | 608 329 | 900 000 | +32,41 [30,91 a 33,97] | 0/60 |
| 8123700–8123759 | 606 808 | 885 000 | +30,91 [26,96 a 33,63] | 0/60 |

En el diagnóstico, el EKF original rechazó 270 629 valores finitos inferiores a 40 Hz y 21 042 superiores a 80 Hz. La reproducción causal dio exactamente la máscara archivada. Un cálculo independiente de la actualización del EKF también reprodujo la máscara en los 900 000 instantes. Los límites de validez se mantuvieron intactos.

El RMSE calculado solo sobre las salidas válidas de cada método y promediado entre repeticiones fue 8,0785 Hz (60) y 1,0500 Hz (60) en el diagnóstico, y 8,1338 Hz (60) y 1,0525 Hz (59) en el grupo nuevo, en orden EKF_Freq y RAEKF. Los denominadores difieren. La comparación principal exige al menos el 95 % de muestras comunes a los tres métodos en **cada** repetición. En el grupo nuevo compartieron 596 862 de 900 000. Se retienen los dos contrastes de error de G3 en cada grupo, sin atribuir ventaja de precisión. La referencia de G3 es constante. Un método que devuelva siempre 60 Hz podría lograr error cero sin rastrear nada.

Cada grupo permite los otros 12 contrastes por ventana. Como resultado exploratorio, en los primeros 100 ms de IBR_Fault_v1 del grupo nuevo hubo 60 parejas aptas. La diferencia RAEKF menos EKF_Freq fue −539,08 mHz [−540,14 a −538,01]. Se trata de otra señal y de un intervalo individual sin corrección por multiplicidad. RAEKF cambia simultáneamente la inicialización de amplitud, la ponderación robusta y el tratamiento de la varianza. El ensayo no aísla cada mecanismo ni valida una PMU física.

## Reproducción

Desde la raíz del repositorio con una instalación de desarrollo, ejecutar en directorios nuevos. Guardar la huella de cada manifiesto impresa por el motor. Se conservan también las comparaciones sin soporte.

```sh
ofb benchmark examples/raekf_candidate.py --trials 60 --seed 41000 --workers 5 -o set-41000
ofb benchmark examples/raekf_candidate.py --trials 60 --seed 8123700 --workers 5 -o set-8123700
```

Asignar a `D1` y `D2` las dos huellas guardadas. El siguiente ejemplo usa una consola POSIX. El informe conserva las ventanas, los motivos de fallo, las tablas, las figuras y los denominadores. La comprobación se hace sin volver a ejecutar el candidato.

```sh
ofb candidate-report set-41000 --expected-sha256 "$D1" -o report-41000
ofb candidate-report set-41000 --expected-sha256 "$D1" -o report-41000 --check
ofb candidate-report set-8123700 --expected-sha256 "$D2" -o report-8123700
ofb candidate-report set-8123700 --expected-sha256 "$D2" -o report-8123700 --check
python -m scripts.impulse323 --replication --study set-41000 "$D1" --study set-8123700 "$D2" --output audit.json --svg availability.svg
python -m pytest tests/test_impulse323.py
```

En una réplica nueva se comprueban los dos estudios y se recalcula EKF_Freq. El campo `archive_sha256` queda vacío. Para comprobar además la igualdad exacta con los controles originales se sustituye `--replication` por `--archive RUTA_AL_ARCHIVO_277`. Esta modalidad exige los ficheros históricos locales con su huella original. Los archivos completos quedan fuera de Git. Los [resultados por repetición](evidencia/impulse323.json) incluyen las identidades de las 120 entradas G3 y las tres huellas de los manifiestos originales. Las huellas de una ejecución nueva pueden variar con el entorno.
