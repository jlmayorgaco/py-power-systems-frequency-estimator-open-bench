# Procedencia de los modelos y condición de precisión · 281-v1

**Decisión.** Cada modelo aprendido lleva una ficha de procedencia versionada. Una puerta decide si una evaluación puede presentarse como evidencia de precisión y devuelve todos los motivos de rechazo. Hoy ningún modelo aprendido la supera: ocho carecen de partición confirmatoria registrada y PI_GRU carece además de escalado y partición de entrenamiento conocidos. Los valores predeterminados y los catálogos publicados se conservan.

La base es la [auditoría de identidad](MODELOS231.md) de #231. Se reutilizan su inventario, sus huellas y su detector de copias.

## Reproducción

```sh
ofb models -o auditoria-281
ofb models --weights legacy_sgsma/pi_gru_pmu.pt -o auditoria-281-pesos
python -m pytest tests/test_model_provenance.py tests/test_model_audit.py
```

La orden imprime las tablas de esta nota. `manifest.json` guarda por modelo los bloques `provenance`, `qualification`, `memory` y `heldout`. El informe HTML los muestra en tablas separadas del tiempo de ejecución.

## Contenido de la ficha

El esquema es `ofb-model-provenance-v1`.

| Campo | Contenido |
| --- | --- |
| `architecture` | Nombre, dimensiones, codificador y biblioteca |
| `preprocessing` | Configuración, paso, escalado, características y huella. En PI_GRU consta como desconocido |
| `parameters` | Huella de los arreglos ajustados o cargados |
| `weights` | `no_weights_file` con su motivo, o huella esperada, huella observada y motivo de indisponibilidad |
| `code` | Huella del conjunto de fuentes que ya registra el inventario |
| `splits` | Entrenamiento, calibración y confirmación. Un valor nulo significa que no hay partición identificada |
| `permitted_uses` | `diagnostic` para todos. Los ocho ajustes admiten también `synthetic-stationary-tone` |

## Motivos de rechazo

| Código | Condición |
| --- | --- |
| `weights_unavailable` | Archivo ausente, alterado o incompatible, o PyTorch sin instalar |
| `parameters_unavailable`, `model_unavailable` | Sin huella de parámetros o sin modelo construido |
| `preprocessing_unknown`, `preprocessing_changed` | Preprocesamiento sin establecer o distinto del registrado |
| `parameters_changed`, `code_changed` | La huella ejecutada difiere de la ficha |
| `training_split_unknown` | Entradas de entrenamiento sin identificar |
| `waveform_overlap`, `seed_overlap` | Copia de una ventana de entrenamiento o reutilización de su semilla |
| `segment_overlap`, `segments_undeclared` | Muestras compartidas de una grabación u origen sin declarar |
| `use_not_permitted` | Uso fuera de la lista de la ficha |
| `confirmation_unregistered`, `confirmation_mismatch` | Sin partición confirmatoria o con otras entradas o referencias |
| `reset_not_clean` | La salida depende de muestras anteriores al reinicio |
| `stub_output` | Sin salida válida o con salida constante para dos frecuencias |
| `evaluation_input_invalid`, `execution_failed` | Entrada inadecuada o error durante la ejecución |

La búsqueda de copias regenera el corpus de entrenamiento y no depende de lo que declare el evaluador. Los segmentos sí dependen de esa declaración. Koopman_RKDPMU resuelve un problema numérico por ventana y figura como `not_applicable`.

## Exclusiones observadas

| Modelo | Estado | Motivos |
| --- | --- | --- |
| Ocho ajustes por características aleatorias | `diagnostic_only` | `confirmation_unregistered` |
| PI_GRU sin PyTorch | `diagnostic_only` | `weights_unavailable`, `preprocessing_unknown`, `training_split_unknown`, `use_not_permitted`, `confirmation_unregistered`, `model_unavailable` |
| Koopman_RKDPMU | `not_applicable` | `not_a_learned_model` |

El detalle de `weights_unavailable` fue `missing_checkpoint` sin archivo, `missing_torch` con el archivo admitido y `incompatible_v2_checkpoint` con el archivo v2. Esa ejecución carecía de PyTorch.

En un segundo entorno, con PyTorch 2.10.0 en CPU y NumPy 2.3.5, el archivo admitido se cargó y su huella coincidió. PI_GRU superó los controles de reinicio y de salida constante. Siguió en `diagnostic_only` por `preprocessing_unknown`, `training_split_unknown`, `use_not_permitted` y `confirmation_unregistered`. No se calculan errores reservados para un checkpoint sin partición de entrenamiento.

El ejemplo ajustado de las pruebas es MLP_Window. Con ocho tonos nuevos registrados solo dentro de la prueba, alcanza `accuracy_qualified`. Los mismos tonos con una ventana de entrenamiento insertada se rechazan aunque la partición esté registrada.

## Memoria

Bytes de una ejecución en Windows AMD64 con Python 3.13.14 y NumPy 2.5.5. Los máximos son asignaciones de Python y NumPy según `tracemalloc`, medidas fuera de la pasada cronometrada. Se excluye la memoria nativa restante.

| Modelo | Parámetros | Máximo del ajuste | Máximo de 512 muestras |
| --- | ---: | ---: | ---: |
| BiLSTM_Regressor | 10.216 | 4.270.536 | 34.069 |
| EchoState_Reservoir | 1.384 | 4.270.536 | 33.644 |
| GRU_Regressor | 3.880 | 4.270.536 | 33.644 |
| Koopman_RKDPMU | — | — | 226.636 |
| LSTM_Regressor | 5.128 | 4.270.536 | 33.653 |
| MLP_Window | 2.824 | 4.270.536 | 33.644 |
| TCN_Freq | 14.056 | 4.629.204 | 36.000 |
| TemporalCNN | 3.880 | 4.618.551 | 35.979 |
| Transformer_Freq | 10.984 | 14.244.273 | 56.309 |

Los tiempos figuran en la primera tabla del informe y dependen del equipo.

## Tonos reservados

Se repite la partición publicada con #197, semilla 197042, con 64 tonos por condición. Sus resultados ya se conocían, por lo que tiene valor diagnóstico y no confirmatorio. Errores en mHz.

| Modelo | Válidos sin ruido | RMSE | Máximo | Válidos a 30 dB | RMSE | Máximo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BiLSTM_Regressor | 64/64 | 1,714 | 7,806 | 64/64 | 36,651 | 88,777 |
| EchoState_Reservoir | 64/64 | 1,843 | 9,159 | 64/64 | 36,531 | 82,089 |
| GRU_Regressor | 64/64 | 1,052 | 3,624 | 64/64 | 33,833 | 71,699 |
| Koopman_RKDPMU | 64/64 | 0,023 | 0,052 | 62/64 | 5068,377 | 39784,262 |
| LSTM_Regressor | 64/64 | 1,881 | 8,689 | 64/64 | 37,295 | 92,199 |
| MLP_Window | 64/64 | 1,994 | 9,253 | 64/64 | 37,009 | 87,556 |
| TCN_Freq | 64/64 | 2,290 | 9,227 | 64/64 | 25,168 | 62,888 |
| TemporalCNN | 64/64 | 2,044 | 6,335 | 64/64 | 40,563 | 107,287 |
| Transformer_Freq | 64/64 | 2,006 | 3,990 | 64/64 | 39,754 | 103,149 |

Los errores de los ocho ajustes coinciden con los [publicados en 0.4.0](validation/learning-040.md). Son senos estacionarios de la misma familia que el entrenamiento. No permiten ordenar arquitecturas ni anticipar el error en señales de campo. Koopman figura como referencia numérica. Su RMSE a 30 dB incluye al menos un tono con error cercano a 40 Hz y excluye los dos inválidos.

## Límites

- `accuracy_qualified` acredita que la evaluación es admisible. No fija un error máximo ni una cobertura mínima.
- El detector encuentra copias, escalados, inversiones y conversiones a precisión simple. Una ventana de entrenamiento con ruido añadido o remuestreada puede pasar.
- El control de salida constante usa un umbral de 10⁻⁸ Hz. Un valor nominal con ruido añadido lo supera.
- La evaluación admite una frecuencia de referencia por traza. Rampas, escalones y registros de campo necesitan ampliar el esquema.
- La huella de parámetros puede cambiar en otra pila numérica. La ficha se genera al ejecutar y no se compara con una huella fijada en el repositorio.
- Las rutas de matriz, panel y publicación conservan sus contratos y no consultan la puerta.

## Decisiones pendientes

1. Qué partición sirve de confirmación, quién la registra y dónde. El mecanismo exige identificador y huella de entradas y referencias.
2. Si los ocho ajustes necesitan una partición de calibración. Su penalización ridge es fija y la ficha declara la calibración como nula.
3. Si `synthetic-stationary-tone` es un uso admisible y qué otros usos se aceptan.
4. Si las rutas de matriz y publicación deben exigir la puerta.
5. Si se conserva PI_GRU sin procedencia o se entrena de nuevo con particiones identificadas.

La revisión independiente que pide #281 sigue pendiente.
