# Protocolo 224-v1 · Auditoría de correspondencias

18 de diciembre de 2026. Protocolo fijado antes de comparar trazas. La pregunta es si dos
implementaciones con sus configuraciones originales entregan la misma secuencia de
frecuencias. La diferencia entre dos salidas no mide la exactitud frente a la red.
El estudio [209-v1](PANEL209.md) permanece separado y congelado.

## Identidades

Usar el código base de OpenFreqBench en `4e6bc9f9883c5f97b0e378f32def2c48004dc410`
y las 16 clases y configuraciones IBR_Multi_Event de P03 verificadas por el cargador de
209-v1. Mantener los valores predeterminados de cada lado. El inventario inicial del
[#224](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/224)
propone 15 parejas. Priorizar EKF, RA-EKF, Prony, ZCD y SOGI-FLL. Ensayar también las
otras diez. Dejar Type-3 SOGI-PLL sin candidato y los otros 25 métodos locales sin
control asignado. No sustituir un modelo por otro. Separar los pesos, la procedencia
del entrenamiento y las dependencias opcionales.

## Entradas compartidas

Una fase de tensión en pu de pico, tiempo en segundos, frecuencia en Hz. Una instancia
nueva por registro. Entregar exclusivamente tiempo y tensión. Usar doble precisión,
4.001 muestras, 10 kHz y tiempo inicial cero. La fase inicial es 0,37 rad. Para
todas las señales usar el coseno y una portadora de 60 Hz salvo en el tono de 59,3 Hz.
El evento comienza en la muestra 2.000, a los 200 ms. Sea u el tiempo desde el evento
limitado inferiormente a cero.

| Caso | Variación |
| --- | --- |
| nominal | Tono limpio |
| off_nominal | Tono limpio de 59,3 Hz desde el inicio |
| ramp_up, ramp_down | Sumar a la fase π r u² con r de +2 o −2 Hz/s |
| phase_step | Sumar π/4 rad desde la muestra del evento |
| sag | Reducir la amplitud a 0,75 pu desde el evento |
| composite | Rampa negativa, salto positivo, hueco y 0,15 exp(−u/0,03) pu de continua desde el evento. Añadir en todo el registro ruido gaussiano con desviación 0,01/√2 pu y PCG64 de semilla 22401 |

## Decisión fijada de antemano

- Comparar muestras entregadas en el mismo índice, desde el arranque, sin interpolar,
  descartar transitorios, alinear retrospectivamente ni optimizar ganancias.
  Exigir máscaras de finitud idénticas, al menos un valor finito compartido y
  diferencia absoluta máxima de 1e-8 Hz, sin tolerancia relativa. Este umbral de
  diagnóstico de software no es un límite de PMU.
- P03 entrega valores y OpenFreqBench también entrega un indicador de validez.
  Guardarlos por separado. Informar el máximo bruto, índice y tiempo, y el máximo
  con validez local a partir del evento. No interpretar una salida finita como una
  observación nueva. Las salidas retenidas se mantienen.
- Comprobar los primeros 2.000 valores, sus máscaras y la validez local ante dos
  futuros diferentes, salto y hueco, contra el prefijo del tono nominal. Repetir
  el tono sin cambiar parámetros. Un error en la ejecución, la repetición o el
  prefijo bloquea una decisión positiva. Conservar el fallo y su caso.
- Una discrepancia basta para refutar la intercambiabilidad de esas configuraciones.
  La coincidencia numérica de los siete registros solo habilita revisión del
  contrato. No acredita igualdad de ecuaciones, tiempos físicos ni causalidad global.
- Controles independientes de la comparación. Comprobar una señal contra sí misma
  y exigir que una copia de una rampa desplazada una muestra falle. Contrastar
  los cruces del tono de 59,3 Hz por interpolación directa. Se espera que P03
  actualice tras dos cruces ascendentes y el registro local tras dos cambios de
  signo de la media móvil de cinco muestras.


## Resultados del 18 de diciembre de 2026

Protocolo fijado en `909e977`. Se ejecutó el paquete construido desde el código de
[`b2a0944`](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/tree/b2a0944d8a0f340c70ddeae934574bf83bd606bf)
con Python 3.13.9 en Windows, sin PyTorch en el entorno de la comparación.
Los únicos cambios respecto a la base en el código de cálculo son los del auditor.
Los estimadores y el generador 209-v1 se conservaron.

- [Contratos físicos y fuentes de las 15 parejas](CONTRATOS224.md).
- [Identidades, parámetros efectivos, latencias, versiones y controles de repetición](evidencia/identidades-224.json).
  Este extracto de `audit.json` omite solo el desglose de las huellas de todos los
  módulos Python. La salida local completa conserva ese desglose.
- [105 comparaciones por configuración y señal](evidencia/auditoria-224.csv).
  Las rutas NPZ son relativas al informe local generado por la CLI. Un cambio de entorno
  puede afectar los últimos dígitos y las huellas de archivos.

**Las 15 parejas se distinguen con los parámetros predeterminados.** En 102 de los
105 casos las salidas o sus máscaras de finitud difieren. Las tres coincidencias
corresponden a TKEO en tono nominal, salto de fase y hueco. Al restringir el cálculo
a índices desde el evento con dos frecuencias finitas y validez local, quedan 96
casos con alguna diferencia por encima del umbral. Cada una de las 15 parejas
conserva al menos un contraejemplo en ese intervalo. No se ha establecido una
equivalencia que permita sustituir un método en el panel histórico.

### Revisión numérica

Un recálculo escalar independiente revisó 420.105 pares de muestras. En 415.849
ambas frecuencias eran finitas y en 4.256 la finitud difería. Los 15 controles
de repetición nominal y los prefijos con futuros distintos coincidieron.
En 60 de las 105 filas la salida local era inválida en el máximo bruto.
Por ejemplo, en TFT con tono nominal el máximo de 128,45 Hz ocurre al arrancar.
Al considerar solo salidas con validez local, la diferencia de ese caso queda
dentro de la tolerancia. Los siguientes casos requieren interpretaciones distintas.

| Caso | Hallazgo y decisión |
| --- | --- |
| ZCD a 59,3 Hz | El registro indica validez desde el índice 47 pero mantiene 60 Hz hasta el 118 inclusive. Cambia a 59,300019 Hz en el 119. P03 actualiza por primera vez en el 286. Un cálculo por ceros analíticos e interpolación local reproduce ambas trazas con error inferior a 7 × 10⁻¹³ Hz. |
| RLS compuesto | En el índice 2.106, P03 entrega 1.161,1861 Hz y el registro 40,1827 Hz. Investigar la identificación de polos, el acondicionamiento y la limitación de frecuencia en [#230](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/230). No atribuir el pico a un mecanismo sin aislarlo. |
| Prony y ESPRIT nominales | La diferencia de finitud se concentra en el arranque. El acuerdo en los índices finitos de esos tonos no se conserva en todos los transitorios. Los fallos de descomposición del estudio anterior requieren [#229](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/229). |
| SOGI-PLL | La máxima diferencia con ambos conjuntos de valores predeterminados es de 0,747 mHz. En un análisis exploratorio posterior se sustituyó únicamente la ganancia local √2 por el 1,414 de P03. El máximo de las 28.007 diferencias bajó a 1,85 × 10⁻¹³ Hz. El ensayo queda fuera de las 105 filas. Las latencias declaradas siguen siendo diferentes y P03 carece de indicador de validez. |

Las comprobaciones opcionales de PI-GRU se hicieron por separado. Con PyTorch
2.10.0 para CPU, `pi_gru_pmu.pt` cargó en la clase registrada y produjo valores
válidos desde la muestra 99 en tonos de 57, 60 y 63 Hz. La carga estricta de
`pi_gru_pmu_v2.pt` falló por diferencias de claves y dimensiones. Ningún peso
participa en el contraste de 15 parejas. El origen de la partición de entrenamiento
queda pendiente en [#231](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/231).

### Reproducción

Desde el repositorio de OpenFreqBench, con una copia Git local de confianza de P03
que contenga la revisión histórica, usar una carpeta de resultados nueva.

```sh
python -m pip install ".[panel]"
ofb panel audit --p03 ../paper-P03-sgsma-frequency-estimators-benchmark -o audit224
python scripts/check_control_traces.py audit224
```

El segundo comando revisa ZCD y el ensayo exploratorio de SOGI-PLL.
Abrir `audit224/index.html` permite consultar las dos curvas, su diferencia y la
validez local. En `comparison.csv`, `first_difference` incluye diferencias en
finitud. El máximo numérico considera únicamente índices finitos compartidos.
Una señal sin muestras finitas compartidas con validez local desde el evento
queda sin comparación suficiente. Se conserva el fallo con código de salida 3.
Una discrepancia comprobada es un resultado válido de la auditoría.
La huella del perfil 209-v1 se conserva en el campo `panel_sha256`.
