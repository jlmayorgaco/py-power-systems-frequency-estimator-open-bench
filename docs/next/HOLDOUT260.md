# #260 · Validación prospectiva de cruces

El protocolo [holdout260-v1](protocols/holdout260.json) fija el diseño antes de observar la confirmación. El ensayo previo #260 fue exploratorio. Se conservan las reglas de #254 y #260 sin ajustar umbrales.

## Registro previo

Registrar en una revisión Git el protocolo, el ejecutor y scripts/cycle260.py. Conservar el identificador completo de esa revisión de manera independiente antes de ejecutar. El ejecutor exige que los tres archivos locales coincidan con los de la revisión. La comprobación local no demuestra por sí sola cuándo se fijó el diseño.

```sh
python -m pytest tests/test_holdout260.py tests/test_cycle260.py -q
python -m scripts.holdout260 --revision REVISION_COMPLETA --output artifacts/holdout260
```

La carpeta de salida debe ser nueva. No ejecutar la segunda orden hasta registrar la revisión. Conservar también el manifiesto y sus huellas junto a los resultados.

## Diseño

Los 60 bloques usan semillas 260700–260759. Cada bloque genera fase y amplitud independientes de los demás. La fase se comparte entre condiciones. Las innovaciones gaussianas son independientes por bloque, frecuencia de muestreo y nominal, y compartidas entre transiciones. La potencia esperada corresponde a 40 dB respecto a la señal sinusoidal. Se cruzan 10 y 12 kHz, nominales de 50 y 60 Hz, transiciones ascendentes y descendentes a 79,9, 80 y 80,1 Hz, y una transición de control a 40,05 Hz. Cada registro dura 450 ms. El evento ocurre a 200 ms. La ventana puntuada es [200, 450) ms.

Se comparan la interpolación ascendente, la espera mínima y la política de ambas polaridades. Se incluye una salida nominal congelada sin actualizaciones. La política alternante conserva la tolerancia de 12 % entre semiperíodos y el límite de 80 Hz con tolerancia aritmética de 10⁻⁸ Hz. El código de decisión recibe únicamente tensión. Las raíces analíticas de fase se usan solo para puntuar. La asociación exige polaridad idéntica y una distancia máxima de cinco muestras. Las políticas ascendentes y alternantes tienen distintos denominadores de eventos.

## Lectura de resultados

blocks.csv conserva identidad de entrada, cobertura, duración ausente y retenida, error RMSE, P95 y pico, actualizaciones, rechazos, falsas aceptaciones, aceptaciones sobre el límite y desplazamiento y demora máximos. El RMSE marginal usa las muestras disponibles. pairs.csv calcula diferencias contra la salida ascendente sobre instantes comunes. Cada bloque exige 95 % de cobertura común. Se retiene el contraste con menos de 57 bloques elegibles. Los intervalos puntuales del 95 % remuestrean bloques completos 2.000 veces con semilla 260999. No hay corrección por comparaciones múltiples.

example.png y example.pdf muestran el primer bloque preseleccionado de 60 Hz a 80,1 Hz limpio. coverage.png y coverage.pdf muestran la relación entre error y cobertura por ensayo. example.npz conserva la señal y las salidas de ese ejemplo. Un error bajo con cobertura escasa requiere lectura conjunta de ambas medidas.

## Límites

Los resultados corresponden a señales sintéticas y al ruido registrado en el protocolo. Una salida retenida puede tener información antigua. La asociación de eventos admite tolerancia temporal y los conteos de ambas polaridades son distintos. Si ambas polaridades desaparecen, las observaciones pueden ser indistinguibles de una frecuencia física menor. Los contrastes elegibles describen el soporte común observado. No autorizan una adopción predeterminada ni acreditan conformidad metrológica. Cualquier cambio de umbral exige un nuevo registro y nuevas semillas.
