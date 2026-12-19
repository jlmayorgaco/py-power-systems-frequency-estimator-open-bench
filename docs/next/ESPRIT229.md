# Dos fallos de ESPRIT en el ensayo de pulsos

El panel [209-v1](PANEL209.md) registró dos abortos del control histórico ESPRIT.
Este experimento conserva ambos y estudia por separado una política de recuperación.
El registro de OpenFreqBench usa otra geometría para ESPRIT. Ninguno de esos dos
estimadores se modifica aquí.

## Reproducción

Desde la raíz del proyecto, con una copia Git local de confianza del repositorio
P03 que contenga la revisión `1f0a2499`, ejecutar en un proceso nuevo.

```sh
python -m pip install ".[panel]"
python -m scripts.esprit_recovery --p03 ../paper-P03-sgsma-frequency-estimators-benchmark -o prueba229
python -m pytest tests/unit/test_esprit_recovery.py
```

El comando genera `summary.json`, `windows.csv` y cuatro archivos NPZ con la señal,
la referencia y las tres series de salida. Registrar versiones y bibliotecas es
importante porque la no convergencia depende del entorno. Las pruebas unitarias
también inyectan fallos sin exigir una implementación concreta de LAPACK.

## Qué se contrasta

Cada registro contiene 8.001 muestras a 10 kHz. El tono limpio de 60,3 Hz es un
control adicional. F26-00 reproduce una oscilación amortiguada. N03-14 y N03-47
reproducen las señales con pulsos seleccionadas a partir de los fallos previos.
Estos casos sirven para el diagnóstico y no permiten estimar una tasa de fallos
en una población nueva.

- **209-v1/esprit.** Se ejecuta el método fijado con sus parámetros originales.
  Si aborta se registra el error y toda la predicción queda sin datos.
- **esprit-229-v1/gesdd.** La reproducción instrumental emplea 167 muestras,
  matriz de Hankel de 83 × 85 y dos vectores singulares izquierdos. Aplica el
  primer cálculo en el índice 169 y avanza diez muestras por turno. Un fallo
  deja el intervalo sin estimación y el reloj sigue avanzando.
- **esprit-229-v1/gesdd-gesvd.** Repite la misma ventana con `gesvd` únicamente
  si `gesdd` lanza una excepción de álgebra lineal. Un dato no finito invalida
  la salida de inmediato. Se rechazan rango insuficiente, segundo fallo o modo
  fuera de (40, 80) Hz. La compuerta de amplitud de 0,0001 pu conserva la salida
  previa solo si está disponible. El historial puede retener una frecuencia
  ante un modo rechazado. Por ello la comparación que aísla el reintento es
  entre las dos políticas instrumentadas.

La frecuencia se obtiene de los ángulos de los polos del operador de desplazamiento
estimado por mínimos cuadrados. Para aceptar el respaldo se exige un residuo de
reconstrucción relativo ≤ 10⁻¹⁰, distancia de Frobenius entre proyectores ≤ 10⁻⁸
y diferencia de frecuencia ≤ 10⁻⁷ Hz. La verificación diagonaliza H Hᵀ, resuelve
el desplazamiento con QR y recupera el ángulo por traza y determinante. Estos
umbrales son controles numéricos de esta prueba. Formar H Hᵀ puede agravar el
condicionamiento y el reintento puede quedar rechazado.

## Resultado observado

[Resumen de ejecución](evidencia/esprit-229.json) y [ventanas afectadas](evidencia/ventanas-229.csv).
El entorno de prueba fue Windows, Python 3.13.9, NumPy 2.5.5, SciPy 1.18.1 y un hilo BLAS.
El registro completo contiene 6.272 turnos programados entre ambas políticas.

| Caso | Índice de fallo | Frecuencia recuperada | Referencia al cierre | RMSE en las diez muestras añadidas |
| --- | ---: | ---: | ---: | ---: |
| N03-14 | 7.359 | 59,127273 Hz | 59,1282 Hz | 0,575 mHz |
| N03-47 | 5.839 | 59,457425 Hz | 59,4322 Hz | 26,131 mHz |

Los dos controles iniciales devolvieron 7.832 muestras finitas por método. En
los casos N03, P03 abortó y dejó cero muestras disponibles. El diagnóstico sin
reintento entregó 7.822 y el candidato entregó 7.832 por registro. Las diferencias
entre políticas sobre las muestras comunes fueron cero. En cada caso se recuperó
**una actualización** cuya salida se mantuvo durante diez muestras, 1 ms.
El error de los datos añadidos usa la frecuencia de referencia en cada índice,
sin desplazar las curvas. La recuperación mejora la disponibilidad observada.
El aborto de P03 impide una comparación de exactitud pareada con ese método
en los dos registros afectados.

El tiempo de pared corresponde a una ejecución tras un calentamiento breve,
incluido el registro de eventos de los métodos instrumentados. El aborto temprano
hace que los tiempos de P03 no sean comparables en N03. No se infiere aceleración,
conformidad normativa ni un cambio de orden entre métodos del panel original.
