# Catálogo de migración de P03

## Procedencia y criterios

P03 corresponde a `paper-P03-sgsma-frequency-estimators-benchmark` en `d5abb987b2c3f0710a7efc69a446fa526abdae47`. Las etiquetas y claves proceden de `src/pipelines/benchmark_definition.py` y `src/openfreqbench/registry.py`. Las fórmulas deben contrastarse con `src/analysis/metrics.py` y los generadores de `src/scenarios/`. El listado externo de la auditoría local `plan/evidencia/p03/entorno.json` identifica el perfil `canonical-single-phase-v1` y la semilla 20260612.

Q1 designa la línea de desarrollo `q1-arch-final` de [py-power-systems-frequency-estimator-open-bench](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench). Las rutas de métodos se abrevian desde `src/openfreqbench/estimators/monophasic/`, las de escenarios usan IDs de `src/openfreqbench/scenarios/registry.py` y las métricas remiten a módulos de `src/openfreqbench/metrics/`. Una ruta indica una contraparte candidata y no una equivalencia demostrada. Ningún método se considera equivalente sin contrastar ecuaciones, configuración, entradas, máscaras y resultados. El guion indica ausencia de contraparte identificada. Los tickets señalan trabajo propuesto o seguimiento del inventario.

P03 se consulta por separado. No se deben importar simultáneamente las dos distribuciones llamadas `openfreqbench`. Los contrastes usarán archivos portables con procedencia y huellas. No se modifican el artículo ni los resultados históricos.

## Métodos activos

| Etiqueta P03 | Clave | Significado | Candidato Q1 y límite | Destino |
|---|---|---|---|---|
| `ZCD` | `zcd` | Cruces por cero | f3_recursive/zero_crossing.py · Candidato Q1 con paridad de bloques pendiente | NEXT-009 |
| `IPDFT` | `ipdft` | DFT interpolada | f2_window/ipdft.py; f5_parametric/ipdft.py · Dos rutas locales; validar cadencia y soporte. Resultados locales publicados con `legacy-v1`; `hann-v1` es opcional ([#291](IPDFT291.md)). Máscara publicada `validity_policy=legacy-v1` ([#304](VALIDEZ304.md)) | NEXT-046 |
| `TFT` | `tft` | Transformada Taylor-Fourier | f2_window/tft.py; f5_parametric/tft.py · Dos rutas; ventana y retardo pendientes | NEXT-047 |
| `RLS` | `rls` | Mínimos cuadrados recursivos | f3_recursive/rls.py · Seguimiento fuera de nominal pendiente | NEXT-048 |
| `PLL` | `pll` | Lazo de enganche de fase | f0_pll/srf_pll.py · SRF local requiere comprobar marco y señal de entrada | NEXT-014 |
| `SOGI-PLL` | `sogi_pll` | PLL con integrador generalizado de segundo orden | f0_pll/sogi_fll.py; f0_pll/srf_pll.py · Sin SOGI-PLL local identificado; FLL y SRF son distintos | NEXT-049 |
| `SOGI-FLL` | `sogi_fll` | Lazo de frecuencia con SOGI | f0_pll/sogi_fll.py · Candidato por familia; verificar ecuaciones y arranque | NEXT-014 |
| `Type-3 SOGI-PLL` | `type3_sogi_pll` | SOGI-PLL de tipo 3 | — · Sin contraparte específica identificada | NEXT-014 |
| `LKF` | `lkf` | Kalman lineal estrecho de dos estados | f1_kalman/linear_kalman.py · Modelo local de tres estados validado en seis casos estacionarios | NEXT-007 |
| `LKF2` | `lkf2` | Segundo filtro de la familia LKF | — · Sin LKF2 local identificado | NEXT-014 |
| `EKF` | `ekf` | Kalman extendido | f1_kalman/ekf_freq.py · Candidato EKF_Freq; validar escalones y modelo | NEXT-045 |
| `UKF` | `ukf` | Kalman con transformación de puntos sigma | f1_kalman/ukf.py · Registro local con advertencias históricas de esqueleto; verificar implementación | NEXT-014 |
| `RA-EKF` | `ra_ekf` | Kalman extendido robusto adaptativo | f1_kalman/raekf.py; f1_kalman/ra_ekf.py · Rutas distintas; ra_ekf declara aumento por RoCoF | NEXT-014 |
| `TKEO` | `tkeo` | Operador de energía Teager-Kaiser | f6_time_frequency/teager_kaiser.py · Candidato local; comprobar derivadas y latencia | NEXT-014 |
| `Prony` | `prony` | Estimación paramétrica mediante Prony | f5_parametric/prony.py · Faltantes históricos en caso extremo; validar cobertura | NEXT-010 |
| `ESPRIT` | `esprit` | Estimación espectral por invariancia rotacional | f5_parametric/esprit.py · Candidato paramétrico; validar ventana y orden | NEXT-014 |
| `Koopman (RK-DPMU)` | `koopman` | Estimación Koopman RK-DPMU | f4_data_driven/koopman_rkdpmu.py · La ruta local declara STUB y salida inválida | NEXT-014 |
| `PI-GRU` | `pi_gru` | GRU informada por física | f4_data_driven/pi_gru.py · Requiere pesos y procedencia; una realización histórica insuficiente | NEXT-014 |

## Métodos experimentales

P03 los excluye de la ejecución canónica por defecto. Q1 también registra esqueletos cuya disponibilidad científica exige comprobación.

| Etiqueta P03 | Clave | Significado | Candidato Q1 y límite | Destino |
|---|---|---|---|---|
| `CKF` | `ckf` | Kalman cubature | f1_kalman/ckf.py · Esqueleto registrado; validar antes de habilitar | NEXT-014 |
| `SR-UKF` | `sr_ukf` | Kalman de raíz cuadrada con puntos sigma | — · Sin clase específica identificada | NEXT-014 |
| `Adaptive-EKF` | `adaptive_ekf` | Kalman extendido adaptativo | f1_kalman/adaptive_ekf.py · Esqueleto registrado | NEXT-014 |
| `IMM-EKF/UKF` | `imm_ekf_ukf` | Mezcla de modelos EKF y UKF | — · Sin clase específica identificada | NEXT-014 |
| `Hinf-KF` | `hinf_frequency_kf` | Kalman de frecuencia H infinito | — · Sin clase específica identificada | NEXT-014 |
| `WLS-IpDFT` | `wls_ipdft` | DFT interpolada con mínimos cuadrados ponderados | — · IpDFT local no acredita ponderación equivalente | NEXT-014 |
| `Quinn-Fernandes` | `quinn_fernandes` | Estimación Quinn-Fernandes | — · Sin clase específica identificada | NEXT-014 |
| `Jacobsen-Interpolated-DFT` | `jacobsen_interpolated_dft` | DFT interpolada de Jacobsen | — · IpDFT local requiere contraste de fórmula | NEXT-014 |
| `Sliding-Least-Squares` | `sliding_least_squares` | Mínimos cuadrados deslizantes | f3_recursive/windowed_ls.py · Candidato por ventana; verificar contrato. Máscara local publicada `validity_policy=legacy-v1` ([#304](VALIDEZ304.md)) | NEXT-014 |
| `MUSIC` | `music` | Estimación espectral MUSIC | f5_parametric/music.py · Inspeccionar estado y coste; no hereda la validación P03 | NEXT-014 |
| `Matrix-Pencil` | `matrix_pencil` | Estimación por lápiz matricial | — · Sin clase específica identificada | NEXT-014 |
| `Hilbert-Phase-Derivative` | `hilbert_phase_derivative` | Derivada de fase de Hilbert | f6_time_frequency/hilbert_freq.py · Candidato local; verificar soporte temporal | NEXT-014 |

## Escenarios

Los 32 identificadores incluyen variantes parametrizadas. La coincidencia de fenómeno requiere contrastar parámetros, unidades, fase, referencia y realización de ruido. Los escenarios IBR históricos conservan sus referencias originales.

| Clave literal P03 | Significado | ID candidato Q1 | Límite | Destino |
|---|---|---|---|---|
| `IBR_Multi_Event` | Falla IBR compuesta | IBR_Fault_v1 | Caso simplificado sin modulación ni impulsos; conservar histórico | NEXT-002 |
| `IBR_Power_Imbalance_Ringdown` | Desequilibrio de potencia y oscilación amortiguada | IBR_MultiEvent | No reproduce la dinámica de reconexión | NEXT-008 |
| `IBR_Harmonics_Small` | Armónicos pequeños | G3_E14_Noise_Harmonics | Incluye ruido; aislar espectro y nivel | NEXT-051 |
| `IBR_Harmonics_Medium` | Armónicos medios | G3_E14_Noise_Harmonics | Nivel y ruido requieren contraste | NEXT-051 |
| `IBR_Harmonics_Large` | Armónicos grandes | G3_E14_Noise_Harmonics | Nivel y ruido requieren contraste | NEXT-051 |
| `IEEE_Freq_Step` | Escalón de frecuencia | G2_E1_FreqStep | Verificar magnitud, signo y continuidad | NEXT-050 |
| `IEEE_Modulation` | Modulación conjunta | G3_E10_AM_Modulation; G3_E11_FM_Modulation | Dos familias locales separadas; falta comprobar combinación | NEXT-050 |
| `IEEE_Modulation_AM` | Modulación de amplitud | G3_E10_AM_Modulation | Contrastar profundidad y frecuencia | NEXT-050 |
| `IEEE_Modulation_FM` | Modulación de frecuencia | G3_E11_FM_Modulation | Contrastar fase y frecuencia instantánea | NEXT-050 |
| `IEEE_OOB_Interference` | Interferencia fuera de banda | OOBIInterference | Verificar tonos y amplitudes | NEXT-051 |
| `IEEE_Phase_Jump_20` | Salto de fase de 20° | G3_E12_Phase_Jump | Parametrizar ángulo; validar referencia | NEXT-051 |
| `IEEE_Phase_Jump_60` | Salto de fase de 60° | G3_E12_Phase_Jump | Contrastar instante y convención | NEXT-051 |
| `NERC_Phase_Jump_60` | Salto de fase NERC de 60° | G3_E12_Phase_Jump | Coincide el fenómeno; perfil NERC sin validar | NEXT-051 |
| `IEEE_Single_SinWave` | Seno monofásico | G1_E1_1_Pure_60Hz; G1_E1_Pure_50Hz | Nominales y fase por comprobar | NEXT-050 |
| `IEEE_Mag_Step_1pct` | Escalón de magnitud de 1% | G2_E4_Voltage_Mag_Step_1pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Mag_Step_5pct` | Escalón de magnitud de 5% | G2_E4_Voltage_Mag_Step_1pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Mag_Step_10pct` | Escalón de magnitud de 10% | G2_E5_Voltage_Mag_Step_10pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Mag_Step_15pct` | Escalón de magnitud de 15% | G2_E4_Voltage_Mag_Step_1pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Mag_Step_25pct` | Escalón de magnitud de 25% | G2_E4_Voltage_Mag_Step_1pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Mag_Step_50pct` | Escalón de magnitud de 50% | G2_E4_Voltage_Mag_Step_1pct | Verificar signo, amplitud y fase | NEXT-051 |
| `IEEE_Freq_Ramp_0.25Hzs` | Rampa de 0.25 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_0.5Hzs` | Rampa de 0.5 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_1Hzs` | Rampa de 1 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_2Hzs` | Rampa de 2 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_5Hzs` | Rampa de 5 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_10Hzs` | Rampa de 10 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_15Hzs` | Rampa de 15 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IEEE_Freq_Ramp_20Hzs` | Rampa de 20 Hz/s | G2_E2_FreqRamp | Parametrizar pendiente y límite; derivar referencia de fase | NEXT-050 |
| `IBR_Power_Imbalance_Ringdown_Low_Noise` | Desequilibrio y oscilación con ruido bajo | — | Sin perfil local de reconexión y ruido equivalente validado | NEXT-008 |
| `IBR_Power_Imbalance_Ringdown_Normal_Noise` | Desequilibrio y oscilación con ruido normal | — | Sin perfil local de reconexión y ruido equivalente validado | NEXT-008 |
| `IBR_Power_Imbalance_Ringdown_Medium_Noise` | Desequilibrio y oscilación con ruido medio | — | Sin perfil local de reconexión y ruido equivalente validado | NEXT-008 |
| `IBR_Power_Imbalance_Ringdown_Severe_Noise` | Desequilibrio y oscilación con ruido severo | — | Sin perfil local de reconexión y ruido equivalente validado | NEXT-008 |

## Métricas

P03 registra 36 índices numerados y un campo auxiliar para la resolución de m5. Las correspondencias Q1 son funciones o módulos candidatos. No se presume igualdad de unidades, ventanas, límites ni tratamiento de datos inválidos. Las métricas de coste, cumplimiento y límites requieren instrumentación o contexto adicionales.

| Clave literal P03 | Significado | Candidato Q1 o ausencia | Destino |
|---|---|---|---|
| `m1_rmse_hz` | RMSE de frecuencia · Hz | frequency.rmse | NEXT-003 |
| `m2_mae_hz` | Error absoluto medio · Hz | frequency.mae | NEXT-003 |
| `m3_max_peak_hz` | Error absoluto máximo · Hz | frequency.fe_max_mhz | NEXT-003 |
| `m4_std_error_hz` | Desviación del error absoluto · Hz | frequency — desviación por contrastar | NEXT-014 |
| `m5_trip_risk_s` | Tiempo fuera de banda · s | protection.risk_total_time_s | NEXT-014 |
| `m5_trip_risk_resolution_s` | Resolución temporal de m5 · s | Periodo de muestreo, metadato | NEXT-014 |
| `m6_max_contig_trip_s` | Mayor violación continua · s | protection.max_contiguous_burst_s | NEXT-014 |
| `m7_pcb_hz` | Cota media absoluta más 3 desviaciones · Hz | compliance — fórmula por contrastar | NEXT-014 |
| `m8_settling_time_s` | Tiempo de establecimiento · s | frequency.settling_time | NEXT-026 |
| `m9_rfe_max_hz_s` | Percentil 99,5 histórico del error absoluto RoCoF · Hz/s | rocof.rocof_max_abs_error | NEXT-028 |
| `m10_rfe_rms_hz_s` | RMSE de RoCoF · Hz/s | rocof.rocof_rmse | NEXT-028 |
| `m11_rnaf_db` | Amplificación de ruido RoCoF · dB | — | NEXT-028 |
| `m12_isi_pu` | Susceptibilidad interarmónica · p.u. | — | NEXT-051 |
| `m13_cpu_time_us` | CPU media por muestra · µs | cost — medición por definir | NEXT-024 |
| `m14_struct_latency_ms` | Latencia estructural · ms | — | NEXT-022 |
| `m15_pcb_compliant` | Cumplimiento de PCB · booleano | compliance — umbral PCB sin validar | NEXT-014 |
| `m16_heatmap_pass` | Aprobación del mapa de calor · booleano | — | NEXT-014 |
| `m17_hw_class` | Clase de hardware por CPU · categoría | — | NEXT-024 |
| `m18_mem_peak_kb` | Memoria máxima · kB | cost — sonda por validar | NEXT-024 |
| `m19_mem_mean_kb` | Memoria media · kB | cost — sonda por validar | NEXT-024 |
| `m20_runtime_jitter_us` | Variación de tiempo por paso · µs | cost — medición por validar | NEXT-024 |
| `m21_startup_valid_samples` | Primera muestra válida · muestras | — | NEXT-005 |
| `m22_invalid_output_rate` | Fracción de salidas inválidas · razón | — | NEXT-016 |
| `m23_memory_key_count` | Claves del almacén de memoria · conteo | — | NEXT-024 |
| `m24_pre_event_rmse_hz` | RMSE previo al evento · Hz | event_windows — ventana previa por definir | NEXT-003 |
| `m25_post_1cy_rmse_hz` | RMSE primer ciclo · Hz | event_windows.score_window | NEXT-003 |
| `m26_post_3cy_rmse_hz` | RMSE tres ciclos · Hz | event_windows.score_window — tres ciclos por definir | NEXT-003 |
| `m27_post_100ms_rmse_hz` | RMSE primeros 100 ms · Hz | event_windows.score_window | NEXT-003 |
| `m28_post_event_peak_hz` | Pico en primeros 100 ms · Hz | event_windows.score_window | NEXT-003 |
| `m29_late_event_rmse_hz` | RMSE en ventana tardía · Hz | event_windows.score_window | NEXT-003 |
| `m30_event_settling_time_s` | Establecimiento desde evento · s | frequency.settling_time — revisar origen | NEXT-026 |
| `m31_freq_bound_hit_rate` | Fracción en límites de frecuencia · razón | — | NEXT-014 |
| `m32_freq_lower_bound_hit_rate` | Fracción en límite inferior · razón | — | NEXT-014 |
| `m33_freq_upper_bound_hit_rate` | Fracción en límite superior · razón | — | NEXT-014 |
| `m34_p95_error_hz` | Percentil 95 de error absoluto · Hz | frequency.percentile_abs | NEXT-027 |
| `m35_p99_error_hz` | Percentil 99 de error absoluto · Hz | frequency.percentile_abs | NEXT-027 |
| `m36_post_startup_invalid_rate` | Fracción inválida después del arranque · razón | — | NEXT-016 |

## Límites para la migración

- La referencia histórica de IBR puede discrepar de la derivada de fase durante la rampa. NEXT-008 debe conservar ambas referencias y cuantificar el efecto sobre los agregados.
- ZCD requiere paridad entre paso y bloque. El LKF local supera el control estacionario y mantiene errores en escalones. Falta establecer su equivalencia con P03. Prony requiere registrar faltantes y cobertura.
- La validación de ventanas, latencia, RoCoF y coste exige declarar soporte temporal y método de medición. Una salida finita por sí sola no acredita validez.
- PI-GRU necesita pesos identificados y condiciones de uso verificadas. Koopman local declara un esqueleto. Los métodos experimentales quedan fuera del piloto hasta disponer de evidencia.
- NEXT-014 debe guardar el mapa versionado y los perfiles históricos con diferencias explícitas. Las pruebas específicas de los tickets indicados siguen pendientes salvo evidencia registrada por sus responsables.
