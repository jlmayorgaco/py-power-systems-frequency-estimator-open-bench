# Procedencia de los modelos y condición de precisión · 281-v1

**Decisión.** Cada modelo aprendido lleva una ficha de procedencia versionada. Una puerta decide si una evaluación puede presentarse como evidencia de precisión y devuelve todos los motivos de rechazo. Hoy ningún modelo aprendido la supera: ocho carecen de partición confirmatoria registrada y PI_GRU carece además de escalado verificado y de partición de entrenamiento identificada. Los valores predeterminados y los catálogos publicados se conservan.

**Alcance.** Solo `ofb models` consulta la puerta. Quien construye un estimador desde el registro la elude, y las rutas de matriz, panel y publicación tampoco la llaman. Exigirla allí es una decisión pendiente.

La base es la [auditoría de identidad](MODELOS231.md) de #231. Se reutilizan su inventario, sus huellas y su detector de copias.

## Reproducción

```sh
ofb models -o auditoria-281
ofb models --weights legacy_sgsma/pi_gru_pmu.pt -o auditoria-281-pesos
python -m pytest tests/test_model_provenance.py tests/test_model_audit.py
```

La orden imprime las tablas de esta nota. `manifest.json` guarda por modelo los bloques `provenance`, `qualification`, `memory` y `heldout`. El informe HTML los muestra en tablas separadas del tiempo de ejecución. El manifiesto usa el esquema `ofb-model-audit-v2`, que añade esos bloques y `failures` a la versión 1.

Si un modelo lanza una excepción, `failures` guarda la etapa, el tipo y el mensaje. Las demás etapas y los demás modelos continúan.

## Contenido de la ficha

El esquema es `ofb-model-provenance-v1`.

| Campo | Contenido |
| --- | --- |
| `architecture` | Nombre, dimensiones, codificador y biblioteca |
| `preprocessing` | Configuración, paso, escalado, características y huella. En PI_GRU consta como `unverified` |
| `parameters` | Huella de los arreglos ajustados o cargados |
| `weights` | `no_weights_file` con su motivo, o huella esperada, huella observada y motivo de indisponibilidad |
| `code` | Huella del conjunto de fuentes que ya registra el inventario |
| `revision` | Commit y estado del árbol de trabajo. Nulo en una instalación sin repositorio. Es informativo y la puerta no lo compara |
| `splits` | Entrenamiento, calibración y confirmación. Un valor nulo significa que no hay partición identificada. En los ocho ajustes la calibración figura como `not_used`, porque la penalización ridge es fija |
| `candidate_training` | Guiones que pudieron producir los pesos de PI_GRU, con estado `unverified` |
| `permitted_uses` | `diagnostic` para todos. Los ocho ajustes admiten también `synthetic-stationary-tone` |

La ficha es un archivo editable y la puerta no se fía de ella. Vuelve a derivar cada campo del inventario y del modelo cargado, y exige igualdad. Solo la confirmación y una calibración añadida proceden de la ficha. Una calibración registrada añade restricciones y nunca retira ninguna.

## Motivos de rechazo

| Código | Condición |
| --- | --- |
| `weights_unavailable` | Archivo ausente, alterado o incompatible, o PyTorch sin instalar |
| `parameters_unavailable`, `model_unavailable` | Sin huella de parámetros o sin modelo construido |
| `preprocessing_unverified`, `preprocessing_changed` | Preprocesamiento sin verificar o distinto del registrado |
| `parameters_changed`, `code_changed` | La huella ejecutada difiere de la ficha |
| `record_altered`, `model_mismatch` | Otro campo de la ficha difiere del valor derivado, o el modelo no es el registrado |
| `parameters_not_reproduced` | Repetir el ajuste sin caché da otros parámetros |
| `split_malformed`, `split_reused` | Partición sin identificador, huella válida o segmentos, o confirmación con el contenido del entrenamiento o la calibración |
| `published_data` | Semilla, forma de onda o frecuencia de los tonos de #197, o semilla o forma de onda de los estímulos de esta auditoría |
| `training_split_unknown` | Entradas de entrenamiento sin identificar |
| `waveform_overlap`, `seed_overlap`, `seed_undeclared` | Copia de una ventana de entrenamiento, reutilización de su semilla o semilla sin declarar |
| `training_tone_reused` | Una frecuencia de referencia coincide con la de un tono de entrenamiento a menos de 10⁻⁶ Hz |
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
| Ocho ajustes por características aleatorias | `diagnostic_only` | `confirmation_unregistered`, `published_data` |
| PI_GRU sin PyTorch | `diagnostic_only` | `weights_unavailable`, `preprocessing_unverified`, `training_split_unknown`, `use_not_permitted`, `confirmation_unregistered`, `published_data`, `model_unavailable` |
| Koopman_RKDPMU | `not_applicable` | `not_a_learned_model` |

El detalle de `weights_unavailable` fue `missing_checkpoint` sin archivo, `missing_torch` con el archivo admitido y `incompatible_v2_checkpoint` con el archivo v2. Esa ejecución carecía de PyTorch.

En un segundo entorno, con PyTorch 2.10.0 en CPU y NumPy 2.3.5, el archivo admitido se cargó y su huella coincidió. PI_GRU superó los controles de reinicio y de salida constante. Siguió en `diagnostic_only` por `preprocessing_unverified`, `training_split_unknown`, `use_not_permitted`, `confirmation_unregistered` y `published_data`. No se calculan errores reservados para un checkpoint sin partición de entrenamiento.

El ejemplo ajustado de las pruebas es MLP_Window. Con ocho tonos nuevos registrados solo dentro de la prueba, alcanza `accuracy_qualified`. Los mismos tonos con una ventana de entrenamiento insertada se rechazan aunque la partición esté registrada.

`published_data` aparece en todos los modelos aprendidos porque `ofb models` consulta la puerta con los tonos de #197.

## Origen de los pesos de PI_GRU

El repositorio contiene dos guiones que escriben `pi_gru_pmu.pt`. Ninguno acredita qué ejecución produjo el archivo publicado. La ficha los cita con su huella y estado `unverified`.

| | `legacy_sgsma/pigru_train.py` | `legacy_sgsma/train_pigru.py` |
| --- | --- | --- |
| SHA-256 | `ea0178c0…d03da` | `7b7acb9f…7f37e` |
| Arquitectura frente al archivo | Coincide en nombres y dimensiones, con 128 unidades | No coincide |
| Semilla escrita en el guion | 42 | 42 |
| Datos | Ventanas sintéticas de 100 muestras, frecuencia base de 55 a 65 Hz | Ventanas de 100 muestras de `get_test_signals()` |
| Escalado | División por 1,414 veces el RMS de la ventana | Filtro paso banda y normalización RMS |
| Validación | Ninguna. Guarda los pesos con menor pérdida de entrenamiento | División aleatoria 80/20 de ventanas solapadas |

El archivo `pi_gru_pmu_config.json` coincide con la configuración que escribe el primer guion. En ese guion los escalones y oscilaciones pueden sacar el objetivo del intervalo de 55 a 65 Hz.

Si los pesos procedieran del segundo guion, el entrenamiento habría usado los escenarios del benchmark heredado y cualquier error sobre ellos tendría fuga de datos. Su validación también la tendría, porque las ventanas de ambas partes comparten muestras. La arquitectura del archivo publicado contradice ese origen, pero no lo excluye para versiones anteriores del guion.

El estimador registrado recibe tensión sin normalizar. Los dos guiones entrenan con entrada normalizada. La salida de PI_GRU puede depender por ello de la amplitud. El estimador declara además validez de 40 a 80 Hz, más amplia que la frecuencia base del primer guion.

El checkpoint incluido de PI_GRU tiene dos capas GRU de 128 unidades. El
descriptor de ajuste expone solo `hidden_dim=128`; las dimensiones 32, 64 y 256
no pueden cargar estos pesos. Esto cambia el descriptor y la enumeración de
candidatos, pero no la configuración predeterminada, el checkpoint ni los
resultados históricos. Las reproducciones que usan la rejilla completa deben
registrar la revisión del código, ya que ese conjunto de candidatos depende de
la revisión.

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

Los errores de los ocho ajustes coinciden con los [publicados en 0.4.0](validation/learning-040.md). Son senos estacionarios de la misma familia que el entrenamiento. No permiten ordenar arquitecturas ni anticipar el error en señales de campo. Koopman figura como referencia numérica. A 30 dB da salida válida en 62 de 64 trazas, con RMSE de 5,07 Hz y error máximo de 39,8 Hz. Ese RMSE excluye las dos trazas inválidas.

## Límites

- `accuracy_qualified` acredita que la evaluación es admisible. No fija un error máximo ni una cobertura mínima.
- El detector encuentra copias, escalados, inversiones y conversiones a precisión simple. No reconoce una ventana desplazada una muestra, con un desvío continuo de 10⁻³ o con ruido. La comparación de frecuencias cubre esos casos si la referencia declarada es la original. Con una referencia falsa o alterada más de 10⁻⁶ Hz, la copia pasa.
- La puerta no comprueba que las referencias registradas sean correctas. La huella de confirmación cubre tensiones y referencias, pero no los segmentos, la semilla ni la frecuencia de muestreo.
- Los datos publicados que se reconocen son los tonos de #197 y los estímulos de esta auditoría. Otros escenarios del repositorio no se identifican.
- La comparación detecta fichas editadas. No protege frente a código que altere los métodos del modelo durante la ejecución.
- El control de salida constante usa un umbral de 10⁻⁸ Hz. Un valor nominal con ruido añadido lo supera.
- La evaluación admite una frecuencia de referencia por traza. Rampas, escalones y registros de campo necesitan ampliar el esquema.
- La huella de parámetros puede cambiar en otra pila numérica. La ficha se genera al ejecutar y no se compara con una huella fijada en el repositorio.

## Decisiones pendientes

1. Quién registra las particiones de confirmación y dónde. El mecanismo exige identificador y huella de entradas y referencias. Los datos publicados o de ajuste no cuentan.
2. Si las rutas de matriz y publicación deben exigir la puerta.
3. Si se entrena de nuevo PI_GRU con particiones identificadas o se conserva como `diagnostic_only`, su estado actual.
4. Qué usos se aceptan además de `synthetic-stationary-tone`.

Una primera revisión independiente pidió cambios, que esta versión incorpora. Falta una nueva revisión.
