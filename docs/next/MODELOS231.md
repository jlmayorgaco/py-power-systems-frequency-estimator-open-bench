# Identidad de los modelos · 231-v1

El [plan](RUTA_STREAM.md) exige conocer qué cálculo y qué pesos produjeron
una estimación. Esta auditoría local cubre las diez entradas de la familia
`monophasic/f4_data_driven`. Es independiente de los resultados históricos.
Todos sus registros se marcan con `accuracy_evidence=false`.

## Comandos

Usar un proceso nuevo para cada medición. El catálogo estático no instancia
los estimadores. La auditoría crea un directorio nuevo y muestra el coste y
la disponibilidad observados. No busca pesos automáticamente.

```sh
python -m pip install -e ".[dev]"
ofb list models
ofb models -o audit-local
ofb models --weights legacy_sgsma/pi_gru_pmu.pt -o audit-pinned
ofb models --weights legacy_sgsma/pi_gru_pmu_v2.pt -o audit-incompatible
python -m pytest tests/test_model_inventory.py tests/test_model_audit.py tests/test_checkpoint_probe.py
```

Abrir `index.html`. `manifest.json` contiene las configuraciones, las versiones,
la procedencia y los resultados de los controles. `SHA256SUMS` registra cada
archivo. La carga de PI_GRU es opcional. Se comprobó por separado en CPU con
PyTorch 2.10.0. En el entorno sin PyTorch se espera `missing_torch` al indicar
el archivo admitido. Sin archivo explícito se espera `missing_checkpoint`.

## Qué ejecuta cada entrada

| Identificador | Procedimiento | Ventana / avance |
|---|---|---|
| BiLSTM_Regressor | Dos recorridos sobre los retardos ya adquiridos | 512 / 128 |
| EchoState_Reservoir | Reservorio fijo con estado tanh | 512 / 128 |
| GRU_Regressor | Codificador GRU fijo | 512 / 128 |
| LSTM_Regressor | Codificador LSTM fijo | 512 / 128 |
| MLP_Window | Proyecciones densas fijas | 512 / 128 |
| TCN_Freq | Convoluciones temporales causales | 512 / 128 |
| TemporalCNN | Codificador de convolución temporal | 512 / 128 |
| Transformer_Freq | Autoatención sobre retardos de la ventana | 512 / 128 |
| Koopman_RKDPMU | Operador EDMD ajustado en cada ventana con funciones radiales | 512 / 128 |
| PI_GRU | Convolución, GRU unidireccional, atención y cabeza de frecuencia | 100 / 1 |

Las primeras ocho entradas usan características aleatorias fijas y ajustan
por regresión ridge la salida y el intercepto. El modelo se identifica con
el sufijo `random-features-v1`. El nombre del codificador por sí solo resulta
insuficiente para describir el entrenamiento. A 10 kHz, el preprocesamiento
usa escala de pico y 16 autocorrelaciones simétricas con paso de 8 muestras.
Se concatenan los retardos de índices 0, 4, 8 y 12 con la salida del
codificador. La calibración usa 512 tonos sintéticos entre 40 y 80 Hz,
semilla 197040, codificador con semilla 197041 y penalización 10⁻⁵.
La receta declara Apache-2.0. No existe partición de validación en ese ajuste.

El identificador de la distribución incluye la huella de las entradas de
calibración y sus etiquetas. La auditoría rechaza ambas semillas reservadas y
busca copias de las ventanas de calibración, incluidas escala, inversión de
polaridad, inversión temporal y conversión a precisión simple. Esto detecta
coincidencias concretas. No demuestra independencia respecto de cualquier
transformación posible.

Koopman utiliza un problema numérico local y carece de un conjunto de pesos
entrenados externamente. Para PI_GRU se comprueba el SHA-256 de los bytes
antes de deserializar, con `weights_only=True` en CPU. Se verifican tensores
finitos, dimensiones y tipos. La cabeza de amplitud se valida y se excluye del
cálculo de frecuencia. El archivo v2 es incompatible y se rechaza sin cargar
otros pesos. La semilla, licencia de los pesos, escalado de entrenamiento y
separación de datos de PI_GRU siguen sin verificarse. El informe conserva
las huellas del archivo y del estado de inferencia. Los [guiones candidatos](PROCEDENCIA281.md#origen-de-los-pesos-de-pi_gru)
constan como no verificados. Los pesos de PI_GRU no se
copian al informe.

## Leer y reproducir un ajuste

```python
import json
from pathlib import Path
from openfreqbench.application.model_audit import read_fitted_arrays, stimulus

folder = Path("audit-local")
report = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
row = next(r for r in report["models"] if r["name"] == "MLP_Window")
arrays = read_fitted_arrays(folder, row)
x = stimulus(57, row["probes"][0]["n"], report["seed"])
print(arrays["readout"].shape, row["weight_identity"]["sha256"])
```

Cada NPZ contiene los pesos `encoder.i`, el vector `readout` y el escalar
`intercept`. El lector compara la huella del archivo y la identidad de los
arreglos ordenados por nombre, con tipo, forma y bytes en orden C y little
endian. Las fuentes se identifican con SHA-256 sobre UTF-8 y saltos LF.
La regeneración en otra pila numérica puede cambiar algunos bits. Conservar
los NPZ originales para recuperar exactamente el ajuste.

## Alcance de las pruebas

Cada participante recibe tonos de 57, 60 y 63 Hz a 10 kHz en flujo escalar,
con semilla 231420. Cada ejecución empieza con estado limpio. En el tono de
60 Hz se modifica el sufijo después de la ventana más ocho muestras y se
comprueba el prefijo de salida y validez. El soporte anterior a la primera
ventana, la ausencia de medidas, una respuesta constante a los tres tonos
o una dependencia futura impiden marcar el modelo como disponible. Se excluye
cualquier ficha declarada fuera de la vía causal. Esta comprobación describe
el acceso en los ejemplos probados. No autoriza una comparación de precisión.

El reloj de preparación incluye construcción o verificación y carga. El de
inferencia mide el bucle de entrega, la recogida de resultados, el arranque y
las retenciones. Se excluyen reinicios, prueba de sufijos y escritura. El
coste por entrada depende del equipo, las bibliotecas, la caché y el avance.
Las ventanas y los avances difieren. Para medir aceleración usar el protocolo
de #232. Para validar precisión se requieren los controles de #221. Los flujos
anteriores de matriz y publicación conservan sus contratos.
