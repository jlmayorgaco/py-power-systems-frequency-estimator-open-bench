# TKEO ante ruido y caducidad de una estimación

**Decisión experimental.** Conservar la implementación de #252 como control. El filtrado causal reduce el error en los 30 grupos con ruido. En señales limpias el RMSE medio aumenta de 0,081 a 0,454 Hz. Los ensayos no justifican sustituir el estimador predeterminado.

## Reproducción

El [protocolo 259-v1](protocols/conditioning259.json) quedó fijado en 182eb2f. El ejecutor comprueba su digest. Desde la raíz, con las dependencias de desarrollo, utilice una carpeta nueva.

~~~sh
python -m scripts.conditioning259 --output artifacts/program/final259
python -m pytest tests/test_conditioning259.py
~~~

Se cruzan dos nominales (50 y 60 Hz), cinco señales (tono, salto de +3 Hz, rampas de ±4 Hz/s y hueco a 0,3 pu) y cuatro exposiciones (limpia, gaussiana, AR(1) y ráfagas agrupadas). Las tres exposiciones de ruido usan 40 dB de potencia esperada. Los 60 bloques tienen fases e innovaciones compartidas entre condiciones. Los contrastes son pareados dentro de cada condición. Los 2.400 registros no son 2.400 réplicas independientes.

## Tratamiento causal

Se muestrea a 10 kHz. La rama FIR usa 101 coeficientes, ventana Hamming, corte de diseño a 120 Hz y estado inicial nulo. El retardo de grupo es de 50 muestras (5 ms), conservado en la evaluación al instante de entrega. Las dos ramas aplican la misma inversión por energía hacia atrás y el mismo suavizado exponencial de coeficiente 0,01. Se excluyen las primeras 2.000 muestras y el evento comienza en el índice 3.000. El intervalo puntuado contiene 4.000 muestras por registro. Los controles de escala multiplican la amplitud por 0,5, 1 y 2 y conservan las energías antes de invertir el ángulo.

La edad se mide desde la última estimación nueva. Se entrega una estimación inicializada hasta el límite inclusive de 100, 500 o 2.000 muestras. Una pérdida de tensión borra el estado. Con tensión plana no hay estimaciones nuevas. El control nominal congelado tiene cobertura total y ninguna actualización. El caso con pérdidas tiene 2.497 entregas de 4.000 y expone la recuperación y el hueco terminal.

## Resultados

Cada contraste requiere al menos un 95 % de muestras compartidas. A 10 ms de caducidad pasan 1.190 de los 1.800 bloques con ruido. A 50 y 200 ms pasan los 1.800. La tabla muestra medias descriptivas del RMSE en Hz por registro a 50 ms de caducidad, con el soporte de cada rama. Consulte `summary.csv` para los contrastes que usan exactamente el soporte compartido.

| Exposición | Directo | Con FIR |
| --- | ---: | ---: |
| Limpia | 0,081 | 0,454 |
| Gaussiana | 17,540 | 0,606 |
| AR(1) | 22,080 | 0,497 |
| Ráfagas | 20,042 | 0,632 |

El archivo `blocks.csv` incluye el número de actualizaciones, la mayor secuencia retenida, los huecos, el arranque, los rechazos, el P95 y el pico. Las diferencias FIR menos directo en `pairs.csv` se resumen con 2.000 remuestreos de bloques por condición e intervalos puntuales del 95 %. Los controles están en `controls.csv` y `scaling.csv`. Inspeccione `coverage.svg`, `paired.svg` y las trazas en `fixtures/`.

El indicador registrado de desfase con signo usa el error medio dividido por la pendiente e incluye la parte previa de la ventana. El suplemento `post-lag.csv` restringe el cálculo a las 3.000 muestras de la rampa. A 500 muestras de caducidad se obtienen −9,8 y −14,5 ms en limpio, −129,9 y −12,1 ms con ruido gaussiano, −124,2 y −14,4 ms con AR(1), −153,9 y −15,3 ms con ráfagas, respectivamente para la rama directa y la filtrada. Un valor negativo es compatible con retraso bajo una rampa ideal. Este cociente también recoge sesgos del estimador.
