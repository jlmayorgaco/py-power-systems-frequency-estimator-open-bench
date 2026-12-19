# Revisión física de controles 224

Fuente P03 fijada en el commit 1f0a249989574fd7be402192597ed5a9b46ab220. Los nombres de candidato proceden del inventario de controles. La revisión es estática del código y sus parámetros declarados. Los resultados numéricos se documentan por separado en el [protocolo 224-v1](AUDITORIA224.md). Las frecuencias son Hz salvo indicación. La validez describe las condiciones de entrega del código, sin certificar precisión. El tiempo estructural y el establecimiento dinámico son distintos.

## Pares revisados

### EKF_Freq

[P03 · EKF_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/ekf.py) · [Local · EKFFreqEstimator](../../src/openfreqbench/estimators/monophasic/f1_kalman/ekf_freq.py)

P03 rota componentes alfa/beta con omega y estima DC. Suaviza omega en Hz con EMA. Local usa fase y omega, amplitud EMA y límites amplios de omega. Entrega por muestra, válida tras dos ciclos y dentro de 40–80 Hz.

### ESPRIT

[P03 · ESPRIT_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/esprit.py) · [Local · ESPRITEstimator](../../src/openfreqbench/estimators/monophasic/f5_parametric/esprit.py)

P03 usa ventana de un ciclo nominal y subespacios deslizantes. Local usa ventana e intervalo de salto de 512 y 32 muestras, descomposición de subespacio y selección modal en banda. Retiene salida entre soluciones.

### IpDFT

[P03 · IPDFT_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/ipdft.py) · [Local · IpDFTEstimator](../../src/openfreqbench/estimators/monophasic/f2_window/ipdft.py)

P03 usa dos ciclos y decimación configurable, interpolación espectral y control de límites. Local usa ventana de 1024 muestras y salto de 512 con interpolación de DFT. Salida tras llenar ventana, con límites de validez.

### Koopman_RKDPMU

[P03 · Koopman_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/koopman.py) · [Local · KoopmanRKDPMUEstimator](../../src/openfreqbench/estimators/monophasic/f4_data_driven/koopman_rkdpmu.py)

P03 usa ventana de 1,5 ciclos y calcula cada diez muestras si hay señal suficiente. Local usa ventana y salto configurables (512 y 128 por defecto). Identificación de modos y validez por solución.

### LKF

[P03 · LKF2_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/lkf2.py) · [Local · LinearKalmanEstimator](../../src/openfreqbench/estimators/monophasic/f1_kalman/linear_kalman.py)

P03 estima DC y dos componentes con referencia móvil y A identidad. Obtiene frecuencia integrando diferencias de fase envueltas, con LPF opcional. Local LKF usa tres estados y referencia temporal, estima omega como estado. La validez exige una frecuencia finita dentro de 40–80 Hz tras el arranque de un ciclo. No confundir LKF2 con el LKF de dos componentes de P03.

### SRF_PLL

[P03 · PLL_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/pll.py) · [Local · SRFPLLEstimator](../../src/openfreqbench/estimators/monophasic/f0_pll/srf_pll.py)

P03 usa detector de fase, PI y suavizado de salida, con tiempo de establecimiento configurable. Local usa SRF monofásico con fase interna y PI. La frecuencia se entrega por muestra tras la latencia declarada.

### Prony

[P03 · Prony_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/prony.py) · [Local · PronyEstimator](../../src/openfreqbench/estimators/monophasic/f5_parametric/prony.py)

P03 ajusta polos por SVD en ventana de dos ciclos nominales por defecto y usa un intervalo configurado de diez muestras. Local resuelve predicción lineal con orden 4, ventana de 512 y salto de 32 muestras. Descarta rango insuficiente y selecciona modo en banda. Frecuencia por ventana, sin fase de salida.

### RAEKF

[P03 · RAEKF_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/ra_ekf.py) · [Local · RAEKFEstimator](../../src/openfreqbench/estimators/monophasic/f1_kalman/raekf.py)

P03 usa fase, omega, amplitud y ROCOF, tensión y derivada filtrada, ponderación robusta y Q selectiva. Limita a 40–80 Hz. Local usa fase y omega, amplitud RMS EMA, Huber y adaptación de R. Entrega por muestra con validez tras dos ciclos y banda 40–80 Hz.

El archivo [ra_ekf.py](../../src/openfreqbench/estimators/monophasic/f1_kalman/ra_ekf.py) también contiene una clase de cuatro estados denominada `RA_EKF`. El registro de 40 métodos enlaza `RAEKF` con `raekf.py`. La variante de cuatro estados queda fuera de esta matriz y requiere revisión independiente antes de registrarse.

### RLS

[P03 · RLS_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/rls.py) · [Local · RLSEstimator](../../src/openfreqbench/estimators/monophasic/f3_recursive/rls.py)

P03 identifica coeficientes recursivos con factor de olvido fijo de 0,995 en esta configuración, controla radios de polos y suaviza frecuencia. El registro diezma por 50, usa un factor de 0,99, limita la estimación a 40–80 Hz y promedia 20 actualizaciones. Retiene el último valor entre actualizaciones.

### SOGI_FLL

[P03 · SOGI_FLL_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/sogi_fll.py) · [Local · SOGIFLLEstimator](../../src/openfreqbench/estimators/monophasic/f0_pll/sogi_fll.py)

P03 integra SOGI por Euler semiimplícito, adapta omega con producto de error y cuadratura y limita a nominal ±10 Hz, sin suavizado de salida. Local integra por Heun, normaliza adaptación por energía filtrada, limita a 40–80 Hz y promedia un ciclo. Fase local basada en timestamp y omega.

### SOGI_PLL

[P03 · SOGIPLLEstimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/sogi_pll.py) · [Local · SOGIPllEstimator](../../src/openfreqbench/estimators/monophasic/f0_pll/sogi_pll.py)

Ambos mantienen estados SOGI y lazo de fase con PI, suavizado de frecuencia y límites de 50 a 70 Hz. P03 envuelve la fase al salir del intervalo de ±π y el registro la envuelve en cada paso. La ganancia SOGI predeterminada es 1,414 en P03 y √2 en el registro. Las latencias estructurales declaradas son 1.200 y 167 muestras respectivamente. Solo el registro devuelve una máscara de validez.

### TFT

[P03 · TFT_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/tft.py) · [Local · TFTEstimator](../../src/openfreqbench/estimators/monophasic/f2_window/tft.py)

P03 ajusta fasores Taylor en ventana nominal de dos ciclos con ponderación Hann. Local usa ventana Taylor de 512 muestras y salto de 256. Estima frecuencia desde evolución del fasor, con salida al completar ventana.

### TKEO_DESA2

[P03 · TKEO_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/tkeo.py) · [Local · TeagerKaiserEstimator](../../src/openfreqbench/estimators/monophasic/f6_time_frequency/teager_kaiser.py)

P03 usa energía de Teager y suavizado exponencial de frecuencia. Local usa operador de energía y diferencias para frecuencia, con validación numérica y filtrado. Entrega por muestra tras disponer de muestras vecinas.

### UKF

[P03 · UKF_Estimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/ukf.py) · [Local · UKFEstimator](../../src/openfreqbench/estimators/monophasic/f1_kalman/ukf.py)

P03 propaga puntos sigma de DC, alfa, beta y omega con parámetros de transformación y EMA de salida. Local usa puntos sigma para fase y omega y amplitud adaptativa. Salida por muestra con validación temporal y de banda.

### ZeroCrossing

[P03 · ZCDEstimator](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/zcd.py) · [Local · ZeroCrossingEstimator](../../src/openfreqbench/estimators/monophasic/f3_recursive/zero_crossing.py)

P03 interpola cruces positivos consecutivos y conserva frecuencia entre cruces, sin prefiltro. Local aplica media móvil de cinco muestras, interpola cruces de ambos signos y calcula frecuencia por semiperiodo. Conserva último valor admitido en 40–80 Hz. La validez puede comenzar con la salida nominal retenida antes de que existan dos cruces.

## Alcance y entrega

Las entradas son muestras escalares de tensión monofásica. P03 también expone series temporales y el candidato usa su interfaz de actualización. En estimadores recursivos no hay salto de ventana de análisis salvo indicación expresa. La salida por muestra puede conservar el último valor. Las ventanas requieren datos previos y los saltos determinan cuándo se recalcula. Los límites declarados en especificaciones pueden actuar como criterio de validez sin constituir saturación. Cuando no se describe fase, el objeto principal comparado es frecuencia.

Type-3 SOGI-PLL queda fuera de los 15 pares porque el inventario no identifica un candidato específico. Su [fuente P03](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/1f0a249989574fd7be402192597ed5a9b46ab220/src/estimators/type3_sogi_pll.py) se conserva como referencia. No se asigna a SOGI-PLL ni se extrapolan resultados.
