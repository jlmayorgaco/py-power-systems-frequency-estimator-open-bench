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
