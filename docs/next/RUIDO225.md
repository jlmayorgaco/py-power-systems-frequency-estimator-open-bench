# Ruido a potencia esperada igual — 225-v1

El protocolo registrado está en [noise225.json](protocols/noise225.json). La reproducción usa señales sintéticas y no acredita desempeño en campo ni cumplimiento normativo.

Desde la raíz, con NumPy, SciPy, pandas y Matplotlib instalados:

~~~powershell
python -m scripts.noise225_report --split confirmation
python -m pytest tests/test_noise225.py
~~~

Para explorar la partición independiente de calibración, sustituya `confirmation` por `calibration`. No se ajustan parámetros ni se desplazan estimaciones. Los resultados quedan en `artifacts/noise225/<partición>/`.

## Diseño

Se comparan 60 bloques emparejados por condición, con fases e innovaciones comunes. Se varían SNR, espectro, agrupación temporal y severidad del evento. La potencia nominal de la senoide es 0,5 pu². El ruido se escala por potencia esperada sin normalizar cada realización. El canal tiene frecuencia de muestreo de 10 kHz y no aplica filtrado adicional ni recorte. La fracción que supera 1,5 pu es diagnóstica.

El ruido agrupado usa una cadena de dos estados inicializada en equilibrio. La ocupación esperada es 1 %, la duración media 5 ms y la varianza se reparte entre fondo gaussiano (20 %) y pulsos (80 %). El control disperso usa puertas Bernoulli independientes. Los ensayos sin pulsos se conservan. El estrés temporal coloca pulsos de 5 ms en cuatro desplazamientos, con fases estratificadas por cuadrante. Se informa por separado.

Las señales históricas F26–F30, F34, F35 y N01–N03 siguen disponibles mediante `openfreqbench.application.panel_signals.generate`. Se conservan sus definiciones y huellas. El presente experimento usa dos estimadores causales de demodulación con ventanas de 20 y 40 ms y compara cambios de ruido desde el inicio del registro y desde el evento.

## Lectura de resultados

`trials.csv.gz` conserva todos los bloques y ventanas, con RMSE, sesgo, percentil 95 del error absoluto, pico y exposición por encima de 0,5 Hz. `summary.csv` incluye el percentil 95 de RMSE entre bloques. `paired.csv` contiene diferencias frente a ruido gaussiano y sus intervalos percentiles del 95 % por remuestreo de bloques completos. Son intervalos puntuales. `paired.svg` muestra el resultado principal por SNR, ruido y estimador.

`diagnostics.csv.gz` registra potencia, SNR nominal y local realizada, correlación a un retardo, energía espectral bajo 100 Hz, ocupación y duración observadas. La SNR local esperada es 10 log10(potencia limpia local / potencia de ruido objetivo). La SNR local del diagnóstico corresponde al registro completo. `mc.json` recoge la validación independiente de potencia y ocupación con tolerancias prefijadas. Las comprobaciones escalares contrastan las sumas y los conteos vectorizados. Los pulsos en los bordes se excluyen del promedio de duración usado para validar.

Los pulsos bloqueados al evento son una prueba de estrés, sin interpretación de ocupación estacionaria. Los dos estimadores son demostrativos y las conclusiones se limitan a estas señales, ventanas y condiciones.

## Resultado confirmatorio

En el evento compuesto con ruido de registro completo a 40 dB, la diferencia media de RMSE frente al ruido gaussiano para demod20 fue +0,000130 Hz en ruido agrupado (intervalo del 95 % de −0,000714 a +0,000958 Hz) y −0,000546 Hz en AR(1) (de −0,001695 a +0,000589 Hz). Estos intervalos puntuales incluyen cero. Consulte las demás condiciones y las colas en las tablas generadas.

La potencia agrupada de la validación Monte Carlo fue 0,9568 veces la esperada, con ocupación 0,00935 y duración media de 4,843 ms. Las tres medidas quedaron dentro de las tolerancias registradas. La SNR nominal esperada se refiere al ruido activo, y en el modo de evento el tramo previo permanece limpio.
Use `--output` con una carpeta nueva. El resumen separa la SNR nominal del registro completo de la potencia observada respecto a la señal local tras el evento. Los pulsos sincronizados son pruebas de estrés sin SNR esperada asignada.
