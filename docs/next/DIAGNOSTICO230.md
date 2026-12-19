# Diagnóstico 230-v1 · Cuatro estimadores y quince señales

El [#230](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/230)
busca explicar discrepancias en la [auditoría 224-v1](AUDITORIA224.md).
La [tabla posterior al punto de corte](evidencia/diagnostico-230.csv) conserva
las salidas originales y los ensayos de sensibilidad por separado. Las cifras
describen estos registros deterministas. La campaña [209-v1](PANEL209.md),
sus resultados y los algoritmos del registro quedan intactos.

## Reproducción desde el código fuente

Usar un directorio de salida nuevo y un repositorio Git de P03 que contenga
`1f0a249989574fd7be402192597ed5a9b46ab220`. El cargador verifica las huellas
de las fuentes y de la configuración antes de importar los módulos extraídos.
Invocar el script en su propio proceso desde la raíz de OpenFreqBench.

```sh
python -m pip install -e ".[panel,dev]"
python -m scripts.outlier_audit --paper-repo ../paper-P03-sgsma-frequency-estimators-benchmark --output study230
python -m pytest tests/test_outlier_audit.py tests/test_outlier_prony.py tests/test_outlier_tkeo.py tests/test_outlier_zcd.py
```

Definir `OFB_P03_REPO` con la ruta al repositorio para incluir la prueba integral
en pytest. Abrir `study230/index.html` sin conexión. Los cuatro gráficos SVG
muestran las entregas originales y omiten los puntos inválidos del registro.
Las tablas desplegables cubren todas las señales. En `traces/` hay 60 archivos
NPZ con segundos, tensión en pu de pico, referencia, frecuencias y máscara local.
`study.json` contiene huellas, versiones, configuraciones, eventos y estados.
Su escritura al final indica que el programa completó todas las reconstrucciones.

La ejecución de referencia usa la base `33534bbe079dda9d041e67deb59bb65bb1ce7806`,
Python 3.13.9, NumPy 2.5.5, SciPy 1.18.1 y Numba 0.68.1 con un hilo BLAS.
Las 28 parejas de trazas heredadas coinciden exactamente con la ejecución local
de 224-v1, incluidas las máscaras. La tolerancia de las reconstrucciones de salida
es de 10⁻⁸ Hz. Las huellas de los scripts y del paquete permiten identificar
qué código se ejecutó. El redondeo de otros entornos puede variar.

## Qué se midió

- Las siete entradas de 224-v1 se reutilizan directamente. Cada método recibe
  copias independientes de 4.001 muestras a 10 kHz. El tiempo cero del gráfico
  corresponde al índice 2000, a los 200 ms del inicio del registro.
- Se añade el cambio de signo de una única muestra en 2117, una componente
  continua de 0,15 pu con constante de 30 ms y un segundo tono de 93 Hz y
  10⁻⁷ pu para explorar el rango efectivo. El ruido aislado repite la realización
  PCG64 de 224-v1. Las rampas de ±20 Hz/s y el escalón de +1 Hz mantienen
  fase continua. El caso `phase_edge` añade 10⁻⁵ rad al salto de π/4.
- La referencia es la frecuencia de la fundamental programada. Un salto
  de fase se evalúa con la parte regular de la derivada. Se excluye el impulso
  matemático. El campo `onset_index` identifica el evento real o queda vacío
  en las entradas estacionarias. La perturbación de signo sucede a +11,7 ms.
- `metrics.csv` separa los índices 0–1999, 2000 y 2001–4000.
  `comparison` conserva la definición de 224, que incluye 2000 en su tramo final.
  Cada muestra ocupa 0,1 ms. Mediana, percentil 95 lineal y pico usan
  errores absolutos sin realinear. El tiempo sobre 0,5 Hz usa desigualdad
  estricta, como en 209-v1. Esta banda es un criterio de diagnóstico interno.
- Se cuentan valores finitos en P03 y finitos con validez declarada en el
  registro. Las retenciones y la inicialización finita permanecen visibles.
  `own` usa el soporte propio. `paired` usa la intersección de ambos controles
  originales. `excluded_finite` incluye puntos que el otro lado dejó fuera
  al emparejar. Una ventana vacía conserva su duración ausente y métricas
  de error vacías. Las 120 salidas originales cubren todo el tramo posterior
  en estas señales. La disponibilidad durante el arranque sí varía.
- Las variantes de RLS y los tamaños de bloque de TKEO son pruebas exploratorias.
  Se conservan máscaras, estados y recuentos de límites. Los diagnósticos de
  selección de Prony se calculan en un solo instante.

## RLS · separar el historial del evento

En la señal compuesta, P03 ya entrega 260,530 Hz en 1999. En 2001 la actualización
produce dos raíces reales, sin ángulo de par conjugado. La proyección al radio
mínimo 0,95 da 1.210,548 Hz instantáneos. En 2106 el radio previo es 1,008829,
el ángulo 0,744025 rad y la frecuencia 1.184,153 Hz. El límite superior de radio
lleva la frecuencia a 1.168,808 Hz. Después del suavizado se entregan 1.161,186 Hz.
El denominador de ganancia mínimo es 0,995 y el máximo número de condición de
P ronda 2.565. La observación por sí sola no prueba una singularidad.

| Intervención en P03 | Desde el inicio, Hz en 2106 | Desde 2001, Hz en 2106 |
|---|---:|---:|
| λ de 0,995 a 1 | 71,286 | 1.155,075 |
| Radio mínimo de 0,95 a 0,01 | 224,778 | 189,970 |

Las dos bifurcaciones desde 2001 conservan el estado hasta 2000. El historial
cambia la interpretación del ensayo de olvido. El radio afecta también a la
recursión futura. Queda abierta la separación entre error del modelo, ruido
en los regresores y realimentación de la proyección. Fijar λ en 1 desde el
inicio produce un error máximo de 8,42 Hz en el control nominal posterior.

El registro trabaja a 200 actualizaciones/s. En 2106 retiene el resultado de
2099. El ángulo del par indica 42,977 Hz. La fórmula local que presupone
radio unitario da 40,949 Hz antes del promedio de veinte valores limitados,
que entrega 40,183 Hz. El archivo de estados conserva ambos cálculos por
actualización y registra 33 límites activos en 80 actualizaciones.

En un tono limpio de 60 Hz, el registro entrega 40,251 Hz en 2106. La segunda
actualización ya ajusta un regresor con un cero artificial. Además, para
observaciones normalizadas de peso unitario, la actualización de Joseph
requiere `P = (I−Kuᵀ)P(I−Kuᵀ)ᵀ/λ + KKᵀ`. Falta el último término en el registro.
Se cruzan ambos cambios por separado y juntos. Una solución independiente de
las ecuaciones normales con prior envejecido verifica la variante completa.
Esperar dos muestras decimadas reales desplaza la primera salida de 999 a
1099 y añade 10 ms de ausencia. En la variante completa el tono nominal se
recupera, pero persisten errores dinámicos.

| Registro con historial completo y Joseph | Mediana, Hz | P95, Hz | Pico, Hz | Sobre 0,5 Hz, ms | Ausente, ms |
|---|---:|---:|---:|---:|---:|
| Compuesta | 0,275 | 0,378 | 0,387 | 0 | 0 |
| Rampa de +20 Hz/s | 1,858 | 3,083 | 3,219 | 174,9 | 0 |
| Rampa de −20 Hz/s | 1,856 | 3,068 | 3,202 | 174,9 | 0 |
| Escalón de +1 Hz | 0,769 | 0,997 | 1,000 | 194,8 | 0 |

## Prony · mismo conjunto de polos

En la caída a 0,75 pu, P03 usa 333 muestras hasta 2069. Con orden cuatro
hay dos candidatos positivos admisibles. El de 110,723873 Hz tiene mayor
radio (1,011171) y energía ajustada de 0,412. El de 59,953446 Hz tiene radio
0,999789 y energía ajustada de 79,481. El ajuste conjunto por mínimos
cuadrados normaliza las columnas exponenciales a norma unitaria. Las
contribuciones cuadráticas individuales no se suman como energías ortogonales.

Con el mismo extremo y orden dos, P03 estima 59,987660 Hz. En el tono limpio
y en el de rango casi deficiente queda un único candidato. En este último,
la tercera singular relativa es 6,94 × 10⁻⁸ y el rango utilizado es dos.
La tabla cambia el cierre y la longitud manteniendo el selector por radio.

| Última muestra | 333 muestras | 512 muestras |
|---|---:|---:|
| 2047 | 60,119 Hz | 111,231 Hz |
| 2069 | 110,724 Hz | 105,541 Hz |

El registro entrega 60,182991 Hz con su propio ajuste y una entrega retenida
desde 2047. El selector influye en el salto de P03. También importan la
posición de la ventana y el orden. Hace falta validar cualquier alternativa
en ventanas independientes.

## Cruces por cero · inicialización y retención

Con 59,3 Hz, ZeroCrossing declara validez desde 47. Los índices 47–118
contienen todavía la inicialización a 60 Hz. La primera medida de medio
periodo llega en 119 y la de periodo completo de P03 llega en 286.
Se verifican los instantes interpolados y todas las salidas reconstruidas.
Ningún lado tiene un periodo refractario explícito.

Tras invertir la muestra 2117, P03 acepta dos cruces ascendentes separados
por 2,206782 muestras y entrega 4.531,486 Hz. La media previa de cinco puntos
evita ese cruce extra en el registro. Un ensayo independiente en 2014 separa
el filtro de la regla estricta de 40 a 80 Hz. El salto original produce
79,999992 Hz y se acepta. Añadir 10⁻⁵ rad produce 80,000331 Hz y se conserva
la salida anterior con validez activa.

## TKEO · un bloque, varios bloques y flujo escalar

La espera de tres muestras en P03 usa un contador local a la llamada.
Cada llamada escalar vuelve a iniciar la espera. A 59,3 Hz, la salida escalar
permanece en 60 Hz y difiere del bloque completo en 3.998 muestras.
En la señal compuesta la diferencia máxima es 14,434 Hz. Partir esa señal
en bloques de 64 cambia el resultado hasta 0,2904 Hz.

Las versiones originales coinciden en tono nominal, salto de fase y caída de
amplitud, y difieren en las otras cuatro señales de 224. La diferencia hacia
atrás de P03 y la centrada del registro requieren factores angulares distintos.
Ambas recuperan el tono limpio. Las retenciones y el suavizado se reconstruyen
por separado. En la señal compuesta sólo 25 de 3.997 candidatos locales y
92 de 3.998 de P03 superan los filtros internos. Una ventana llena puede
contener casi exclusivamente valores retenidos.
