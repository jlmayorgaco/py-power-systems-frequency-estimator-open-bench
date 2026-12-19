# #260 · Resultados de la validación registrada

## Ejecución

Se ejecutó una vez el protocolo holdout260-v1 registrado en la revisión `6b101199e90605064f11dbdce267f71bacf303b3`. El ejecutor comprobó las huellas de los archivos registrados. Se procesaron 60 bloques independientes, con condiciones correlacionadas dentro de cada bloque. Se obtuvieron 13.440 filas de método y 112 contrastes por condición. No se modificaron umbrales después de observar los resultados.

```sh
python -m scripts.holdout260 --revision 6b101199e90605064f11dbdce267f71bacf303b3 --output artifacts/holdout260
```

Los resultados completos locales están en `artifacts/holdout260/`. Incluyen blocks.csv, pairs.csv, manifest.json, example.npz, example.png/pdf y coverage.png/pdf. La carpeta [evidencia](evidencia/holdout260/) conserva el manifiesto, las [filas por bloque](evidencia/holdout260/blocks.csv.gz), todos los contrastes, un ejemplo y un resumen descriptivo.

## Lectura

![Cobertura media por método y exposición](evidencia/holdout260/coverage.png)

La cobertura media de la política alternante fue 68,16 % en limpio y 54,73 % con ruido. El método ascendente y la espera entregaron el 100 % en la ventana. La política alternante no registró aceptaciones superiores a 80 Hz en los bloques evaluados. La interpolación ascendente registró 9.864 en limpio y 14.422 con ruido. La espera evitó esas aceptaciones en este diseño.

Se omitieron 51 de 112 contrastes por soporte insuficiente. La espera tuvo 60 pares elegibles en cada condición. La política alternante alcanzó el umbral en cinco condiciones limpias y en ninguna ruidosa. Sus cinco intervalos fueron negativos respecto al ascendente, con diferencias medias de aproximadamente −0,30 Hz. Estas diferencias describen sólo los instantes comunes que cumplen la regla del 95 %.

En 10 kHz, nominal 60 Hz y transición limpia a 80,1 Hz, la espera empeoró el RMSE pareado en 33,587 Hz, con intervalo puntual del 95 % [33,497; 33,678] Hz. La política alternante tuvo cero pares elegibles. Su cobertura media en esa condición fue 3,36 % y la ausencia media 241,59 ms. La menor magnitud de algunos errores marginales refleja una ventana de entrega muy reducida.

![Ejemplo preseleccionado del escalón a 80,1 Hz](evidencia/holdout260/example.png)

El ejemplo usa la primera semilla registrada. Los huecos de la línea alternante indican ausencia de entrega. La salida congelada nunca incorpora una medición nueva.

## Decisión y límites

Mantener la política experimental. La abstención evita aceptaciones por encima del límite en este conjunto y puede perder casi toda la ventana. La espera puede presentar la mitad de la frecuencia real. El ruido también genera intervalos ascendentes extremos. El máximo RMSE observado del método ascendente con ruido fue 2.678,34 Hz. Los valores no se recortaron.

Las medias de descriptive.csv dan igual peso a cada fila de ensayo dentro de exposición y método. Sus filas combinan condiciones correlacionadas y son descriptivas. Los intervalos de pairs.csv remuestrean bloques completos dentro de cada condición, sin corrección por comparaciones múltiples. Los resultados dependen de señales sintéticas y del criterio de asociación de cinco muestras. Las referencias y las raíces sólo se usan al puntuar. Una nueva política requiere otro registro prospectivo. No hay evidencia de conformidad metrológica ni de desempeño de campo.
