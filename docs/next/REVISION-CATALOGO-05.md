# Revisión del catálogo 05

Revisión local del árbol `438c7acb670758c810c50793cd33a04722443d65` y sus cambios de trabajo. P03 se consultó en un repositorio Git separado, con la revisión `1f0a249989574fd7be402192597ed5a9b46ab220`. Los comandos siguientes se ejecutan desde la raíz del proyecto. `P03` representa la ruta al repositorio de confianza.

## #224 · Correspondencias

La reproducción produjo 105 comparaciones de 15 parejas. Hubo 102 diferencias de valores o máscaras y tres coincidencias. Los 15 pares conservaron un contraejemplo con validez local después del evento. El control analítico de cruces reproduce la primera divergencia a 11,9 ms y las trazas con ganancia SOGI de 1,414 coinciden dentro de 1,85 × 10⁻¹³ Hz. La ganancia modificada queda fuera de la matriz original.

La revisión de 40 identificadores y 16 controles deja Type-3 sin pareja y distingue LKF de LKF2. Los archivos locales actuales de Hilbert_IF, RLS y ZeroCrossing tienen huellas distintas de `registro-224.csv`. Las conclusiones de ese inventario corresponden a su revisión fijada. Repetir la comparación cuando cambie una implementación. El candidato Type-3 de #228 se mantiene en un registro experimental separado y optativo.

```sh
ofb panel audit --p03 P03 -o audit224
python scripts/check_control_traces.py audit224
```

Recomiendo conservar el panel 209-v1 y las parejas como hipótesis de correspondencia. La diferencia observada depende de las configuraciones y del dominio probado. La coincidencia en un tono no demuestra equivalencia general.

## #229 · Recuperación de ESPRIT

La reproducción local volvió a registrar abortos de P03 en N03-14 y N03-47. La política instrumental sin reintento entregó 7.822 muestras por registro y el respaldo entregó 7.832. Las diez muestras añadidas corresponden a una actualización. Los valores compartidos coincidieron. El error de las muestras recuperadas fue de 0,575 y 26,131 mHz respectivamente. La reproducción depende de LAPACK y del entorno.

```sh
python -m scripts.esprit_recovery --p03 P03 -o prueba229
python -m pytest tests/unit/test_esprit_recovery.py tests/test_review_catalog05.py
```

El control independiente fuerza el fallo de ambos drivers en una ventana y comprueba que la siguiente vuelve al driver principal. Recomiendo conservar los dos fallos históricos y la política `esprit-229-v1/gesdd-gesvd` como experimento. El reintento exige comprobaciones de reconstrucción, subespacio y frecuencia. Los tiempos de un aborto temprano no permiten concluir aceleración.

## #231 · Identidad y acceso de modelos

El inventario distingue ocho ajustes por características aleatorias, un método numérico por ventana y un checkpoint opcional. Los ensayos con y sin PyTorch verifican las rutas disponibles. El nuevo control reconstruye una primera predicción MLP a partir de los arreglos ajustados, con productos de autocorrelación independientes. El checkpoint modificado se rechaza antes de cargarlo. El checkpoint admitido sigue sin procedencia de entrenamiento, escalado y licencia de pesos verificados.

```sh
ofb list models
ofb models -o audit-local
ofb models --weights legacy_sgsma/pi_gru_pmu.pt -o audit-pinned
ofb models --weights legacy_sgsma/pi_gru_pmu_v2.pt -o audit-incompatible
python -m pytest tests/test_model_inventory.py tests/test_model_audit.py tests/test_checkpoint_probe.py tests/test_review_catalog05.py
```

Recomiendo mantener `accuracy_evidence=false` para estas sondas. Las pruebas de prefijo cubren los ejemplos ejecutados. Los controles de semillas y copias detectan formas concretas de contaminación. La evaluación confirmatoria requiere un conjunto separado y procedencia verificable de pesos.
