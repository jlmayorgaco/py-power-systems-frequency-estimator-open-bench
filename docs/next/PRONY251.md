# 251-v1 · Selección de polos Prony

Experimento sintético independiente. No modifica los estimadores ni la campaña 209-v1. La referencia es la derivada de fase del fundamental generado. La selección de un polo ajustado sigue siendo una hipótesis numérica.

## Reproducción

Desde la raíz del repositorio, con el entorno de desarrollo instalado y Git disponible, usar un directorio nuevo.

```powershell
python -m pytest tests/test_prony_selection.py -q
python -m scripts.prony_selection --output artifacts/prony251/study
```

El proceso limita BLAS a un hilo. study.json registra revisión, huella del script, versiones, diagnóstico, cruce factorial y métricas. Cada NPZ contiene tiempo, tensión, referencia, salida de ambos selectores, máscaras de validez, actualización y retención, índices de actualización y ledger_json con los polos de cada ajuste, incluidos los descartados. La máscara scheduled señala intentos de ajuste. Las máscaras update_mask y held_mask por selector distinguen medidas nuevas y retenidas. Las dos son falsas en ausencias. El campo stream_seconds mide el cálculo conjunto de ambos selectores por flujo y calendario, sin escritura de archivos. El tiempo depende del equipo.

## Procedimiento

Se conserva el ajuste P03 descrito en [230-v1](DIAGNOSTICO230.md). La matriz Hankel usa floor(N/2) filas y la SVD retiene hasta el orden solicitado con umbral relativo 10⁻⁶ y rango mínimo dos para una matriz no nula. El desplazamiento se ajusta por mínimos cuadrados con rcond 10⁻⁶. El selector histórico toma el mayor radio entre polos positivos de 10 a 120 Hz y radios de 0,5 a 1,5, con el primer polo en caso de empate.

251-energy-v1 ajusta conjuntamente todas las exponenciales complejas sobre la misma trama. Cada columna se divide por su norma euclídea y el ajuste usa rcond 10⁻¹⁰. Un candidato debe cumplir la banda y el radio anteriores y tener un conjugado a distancia compleja máxima 10⁻⁷. Cuando la log-amplitud final supera 300 se centra la exponencial en la última muestra antes de normalizar, para evitar desbordamientos. Se suma el módulo al cuadrado de los coeficientes de la pareja. Entre puntuaciones con diferencia relativa hasta 10⁻¹⁰ se elige la frecuencia menor y luego el índice menor. Sin candidato admisible la salida queda ausente. El registro conserva el motivo de exclusión y las marcas de selección para ambos métodos.

Las columnas no son ortogonales. Las potencias de las parejas no constituyen una descomposición aditiva de la energía de la señal. El selector puede favorecer interferencias fuertes o modos mal condicionados.

## Diseño y lectura

En 230-v1 la tensión cae a 0,75 pu en la muestra 2000. El análisis de referencia cierra en la muestra 2069. La selección por radio da 110,723873 Hz y la selección por potencia ajustada 59,953446 Hz. Se cruzan independientemente órdenes 2, 4 y 6, longitudes 333 y 512 y cierres 2047 y 2069. El caso de rango casi deficiente de 230-v1 se conserva sin ruido añadido.

Las semillas 25131 y 25179 fijan fase, frecuencia y ruido de las perturbaciones sintéticas. Se incluyen tono, rango casi deficiente, modo amortiguado, escalón de amplitud, armónico, interarmónico y señal nula. El tono de 93 Hz de 10⁻⁷ pu queda por debajo del ruido en los flujos perturbados. Las pruebas incluyen además un tono no nulo fuera de banda.

Cada flujo tiene 4001 muestras a 10 kHz. Se usa una ventana de 333 muestras y orden cuatro con dos calendarios. El primero actualiza en 339, 349 y siguientes, como el cierre de P03. El segundo actualiza en 511, 543 y siguientes, como el calendario del registro. Se mantienen los mismos polos del ajuste P03 para aislar el selector. No se reproduce el solver del registro. Antes de la primera actualización y cuando no hay candidato se registra ausencia. Una entrega válida se retiene hasta la siguiente actualización.

La cobertura usa todos los índices del flujo o todos los instantes de actualización según scope. El pico y P95 usan errores absolutos donde hay salida y referencia. error_exceedance_1hz cuenta errores mayores de 1 Hz. confusion_rate compara la distancia al fundamental con la distancia al componente competidor conocido y cuenta los casos más próximos al competidor. Su denominador confusion_slots incluye solo muestras válidas con ambos componentes definidos. Los empates favorecen al fundamental. Sin competidor o sin salida válida la tasa queda ausente.

Los resultados son diagnósticos deterministas con perturbaciones reservadas para esta evaluación. No establecen rendimiento confirmatorio ni generalización a registros reales.

## Resultados ilustrativos

Para la semilla 25131 y calendario de 10 muestras, la cobertura de ambos selectores es 91,53 % en señales no nulas. En la señal nula es 0 %. La tabla resume errores sobre las salidas válidas, en Hz.

| Señal | Selector | Confusión | Pico | P95 |
|---|---|---:|---:|---:|
| Amortiguado | Radio | 21,03 % | 34,330 | 34,066 |
| Amortiguado | Potencia | 0 % | 1,128 | 0,299 |
| Escalón | Radio | — | 46,992 | 0,364 |
| Escalón | Potencia | — | 1,888 | 0,200 |
| Interarmónico | Radio | 54,61 % | 23,066 | 23,066 |
| Interarmónico | Potencia | 0 % | 0,00025 | 0,00019 |

En el cruce de la caída con orden cuatro, los cierres 2047 y 2069 dan respectivamente 60,119 y 110,724 Hz por radio con 333 muestras. Con 512 muestras dan 111,231 y 105,541 Hz. El selector por potencia entrega aproximadamente 60 Hz en las cuatro combinaciones. La sensibilidad al cierre y a la longitud sigue presente en los polos.

Los resultados completos de ambas semillas y calendarios se calculan en study.json. El calendario de 32 muestras es una prueba de sensibilidad temporal del mismo ajuste, sin equivalencia de extremo a extremo con el estimador del registro.

En un control adicional de 60 y 83 Hz con igual amplitud, la regla de desempate elige 60 Hz. Al elevar a 1,25 pu la componente de 83 Hz queda seleccionada la interferencia. Una potencia ajustada alta no identifica por sí sola el fundamental.
