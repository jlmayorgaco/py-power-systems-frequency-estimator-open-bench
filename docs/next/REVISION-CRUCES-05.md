# Revisión de cruces y energía · 05

Base local 55b20c6c3fa5bcc3d8735c5ec6c46dbd2e1a7b60 y cambios del árbol de trabajo. Se revisaron las implementaciones y los resultados locales disponibles. Los resultados históricos de las incidencias corresponden a sus revisiones indicadas. No se repitieron las campañas completas.

```sh
python -m pytest tests/test_prony_selection.py tests/unit/estimators/test_tkeo_backward.py tests/test_rising_crossings.py tests/unit/estimators/test_zero_crossing.py tests/regression/test_legacy_parity_zero_crossing.py tests/test_conditioning259.py tests/test_cycle260.py tests/test_review_crossings05.py -q
```

Resultado local · 112 pruebas satisfactorias. Los controles nuevos se encuentran en tests/test_review_crossings05.py.

## #251 · Selección Prony

La documentación conserva el ajuste y cambia el selector. Los cierres y longitudes cruzados muestran que el resultado depende de ambos. Las columnas ajustadas no son ortogonales. La potencia por pareja no identifica necesariamente el fundamental. El interferente fuerte constituye un control negativo explícito. Se inspeccionaron los archivos NPZ locales y el diseño del registro de candidatos.

Disposición propuesta · Aceptar como diagnóstico. Las dos semillas de perturbación permiten una comprobación limitada. Una afirmación general de identificación requiere una nueva evaluación independiente. Reproducción completa en PRONY251.md.

## #252 · TKEO en bloques

Las pruebas verifican paridad de salidas, decisiones y reinicio. La relación de energía para un tono se deriva de |exp(jω)−1|² = 4 sin²(ω/2). La paridad de bloque no demuestra exactitud. Los resultados publicados muestran que las retenciones dominan la entrega y que el control congelado puede parecer preciso en tonos nominales.

Disposición propuesta · Aceptar la corrección de flujo dentro del perfil. La campaña de 2.400 registros no se regeneró aquí. Riesgo alto de interpretar entrega como medición nueva. Reproducción en TKEO252.md.

## #253 · Estados del cruce

Se revisaron las políticas legacy, measured y fresh y las pruebas de frontera, reinicio y ceros. La máscara histórica incluye el valor nominal inicial antes de la primera medida. Una medida retenida carece de un límite de edad en measured-v1. La política fresh-v1 permite distinguir los instantes de aceptación.

Disposición propuesta · Aceptar el contrato optativo. La frescura no garantiza que el intervalo sea físicamente correcto. Revisar CRUCES253.md para la campaña de 2.400 registros.

## #254 · Filtro y espera

Las pruebas y los controles publicados mantienen las inversiones en 2090 y 2117. La espera puede aceptar un cruce falso y rechazar el siguiente verdadero. La frecuencia extrema se conserva. La media causal desplaza el instante de detección.

Disposición propuesta · Mantener experimental. El rechazo de una inversión aislada no garantiza rechazo de una secuencia de cruces falsos. La espera puede omitir ciclos. La reproducción figura en CRUCES253.md.

## #259 · Condicionamiento

Se inspeccionaron el protocolo fijado, el filtrado causal y los límites de edad. El retardo del FIR de 101 coeficientes es (101−1)/2 = 50 muestras, o 5 ms a 10 kHz. Se conserva al puntuar. Los resultados publicados muestran mayor disponibilidad con ruido y mayor error limpio. La edad máxima cambia la elegibilidad.

Disposición propuesta · Conservar el método original. La comparación usa bloques pareados y soporte común. Falta una nueva campaña ciega para adoptar el filtro. Véase TKEO259.md.

## #260 · Pérdida de ciclos

Se comprobó la raíz de cada cruce del escalón mediante la fase cerrada en ciclos, 60·min(t,0,2) + 80,1·max(0,t−0,2) + 0,37/(2π). Se verificó la polaridad con la paridad del entero doble de la fase. El test adicional de tangencia [1,0,1] produce un ancla ascendente sin cambio de signo. Es una limitación de la convención de cero y de la asociación de eventos.

En artifacts/cycle260/scores.csv para 10 kHz, 60 Hz y step:80.1, spacing conserva 2.500 muestras comunes y presenta 37,245 Hz de RMSE medio temporal en el registro. alternating260 conserva 118 muestras comunes y pierde 238,2 ms. Su diferencia pareada frente a raw es cero sobre ese soporte reducido. Esta cifra no describe el período invalidado. Los eventos guardados muestran el rechazo de los candidatos superiores al límite.

El control adicional con dos copias de una señal de 40,05 Hz produce idénticas decisiones. Una señal observada idéntica no permite inferir ciclos físicos suprimidos. La prueba muestra indistinguibilidad de la entrada, sin simular un mecanismo físico de pérdida.

Disposición propuesta · Mantener experimental. El umbral del 12 % sigue siendo exploratorio. El caso subarmónico puntúa contra la portadora, que puede diferir de la fundamental física. La [validación posterior](RESULTADOS260.md) fijó una partición independiente para el entorno del umbral. No se recomienda su adopción. El [análisis previo](CRUCES260.md) documenta los casos adicionales.
