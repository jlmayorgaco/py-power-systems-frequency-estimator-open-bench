# Inventario de figuras y experimentos de P03

## Método y límites

Inspección estática del árbol local de P03 en modo de solo lectura. Revisión Git comprobada en `d5abb987b2c3f0710a7efc69a446fa526abdae47`. Esta revisión de recetas no volvió a ejecutar los estudios de P03. Los nombres de salida indican rutas que el código escribe, su presencia en una receta no acredita que la figura se haya publicado. `paper/paper.md`, `paper/README.md` y el PDF raíz son referencias editoriales. No se encontró el directorio de figuras indicado por `PAPER_FIGURES_DIR` en este árbol.

Las rutas siguientes son relativas a P03. `B` representa `BENCHMARK_OUTPUT_DIR`, por defecto `artifacts/full_mc_benchmark`, modificable con `BENCHMARK_OUTPUT_DIR`. Los destinos NEXT pertenecen al producto local.

## Matriz de experimentos y migración

[Plan](PLAN.md) · [Catálogo completo de IDs](P03-CATALOGO.md) · [Ejemplo nuevo con datos Q1](MOTOR.md)

Las rutas de la primera columna se entienden desde `src/` salvo las de `configs/`. Los identificadores NEXT enlazan con el [tablero](README.md). La etapa actual documenta el origen de cada familia. Para declarar una reproducción hace falta comparar los valores fuente, las transformaciones de los paneles y sus salidas con una realización identificada.

| Flujo de P03 | Entrada y resultado que hay que conservar | Control de migración |
|---|---|---|
| `openfreqbench/runner.py::run_benchmark_config` y `configs/phase2-paper-grade.yaml` | Política default, 14 escenarios × 17 métodos × 30 semillas desde 20260609, 12 campos solicitados, `capture_signals: false`. Las variantes preview y windowed tienen otra receta. | NEXT-008 y 062. Reconstruir la clave de cada una de las 7.140 posiciones y revisar por separado las 510 filas IBR. El resumen no basta para volver a dibujar series. |
| `pipelines/full_mc_benchmark.py` | Fase 1 ajusta por pareja con Optuna, calcula Monte Carlo y guarda especificaciones. Fase 2 agrega medias y desviaciones. Fase 3 genera paneles. | NEXT-011 a 019 y 024. El nuevo flujo separa ajuste, predicción, medición de coste y figuras. Validar conteos y denominadores antes de agregar. |
| `pipelines/full_mc_tuning_matrix.py::run_matrix` | Objetivos por defecto m1 RMSE y m5 tiempo fuera de banda. Una selección por objetivo y pareja con sus parámetros y artefactos de reproducción. | NEXT-029 y 069. Excluir oráculos del conjunto confirmatorio. No mezclar la selección por coste de protección con la de RMSE. |
| `pipelines/parametric_family_sweeps.py` y `analysis/parametric_sweep_analysis.py` | Familias de barridos y regresión. Los módulos `amplitude_step*`, `voltage_step*`, `magnitude_step*`, `frequency_step*`, `freq_ramp_rocof*` y `rocof_sweep*` distinguen perfiles, magnitud, signo y política. | NEXT-030, 034 y 069. Una malla declarativa por familia, física y unidad. Separar políticas fijas y oráculos. Conservar el origen de resultados fusionados y reconstruidos. |
| `pipelines/atlas_sweep.py` | Mapas por método, regiones, umbrales críticos, asimetría, curvas de deterioro, Pareto y PDF multipágina. | NEXT-030 y 034. Fijar frontera y referencias por punto. Un intervalo sin soporte queda vacío. |
| `analysis/advanced_benchmark_analysis.py` y `openfreqbench/scientific.py` | Bootstrap, fracción de victorias, Friedman, Wilcoxon, dominancia, fallos, sensibilidad al ranking y robustez IBR. | NEXT-025, 053 y 068. Identificar bloques estadísticos, hipótesis y sesgo de seleccionar al mejor antes de contrastar. |
| `analysis/train_pi_gru.py` y análisis de generalización de `scientific.py` | Pesos, datos de entrenamiento, normalización, familias reservadas, procedencia y resultados clásicos de control. | NEXT-029, 037 y 068. Si no hay modelo verificable, excluir de resultados científicos y registrar el motivo. |
| `pipelines/andes_ieee39.py::run_andes_ieee39` | Falla trifásica despejada, pérdida de generación, escalón de carga y contingencia N−1. El código distingue `andes_dynamic` y `synthetic_fallback`. | NEXT-057 y 070. Conservar el origen en cada evento. Verificar si existe tensión instantánea apta para el método. |
| `pipelines/validate_canonical_artifacts.py`, `run_quality_gate.py` y `sync_paper_artifacts.py` | Validación, comprobaciones de calidad y traslado de archivos editoriales. | NEXT-036 a 040. Exigir huella por panel y vincular versión, manifiesto, datos fuente y exportación antes de afirmar identidad editorial. |

La primera entrega cubre un ejemplo de la cadena en Q1. El zoom de tensión y seguimiento parte de una única traza elegida antes de ver el resultado. El análisis usa diferencias por semilla. Los tres paneles se renderizan sin cargar estimadores. Las Figuras 1 y 2 históricas tienen trabajo propio en NEXT-065, 066 y 067.

## Generación y figura 1

`src/pipelines/full_mc_benchmark.py::run_phase_3` invoca `src/plotting/benchmark/generate_mega_dashboards.py::generate_benchmark_figures` cuando existe el CSV global y la ejecución no está filtrada. La función llama a `plot_megadashboard1` y `orchestrate_dashboard2`. La primera lee `B/<escenario>/<escenario>_scenario.csv`, columnas `t_s`, `v_pu` y `f_true_hz`. Guarda `B/Fig1_Scenarios_Final.png`, su PDF y `B/megadashboard1.png`.

En `src/plotting/benchmark/mega_dashboard1.py` los pares de columnas son tensión y frecuencia frente a tiempo. Las filas usan, en orden, `IEEE_Mag_Step`, `IEEE_Freq_Ramp`, `IEEE_Modulation`, `IEEE_Phase_Jump_60`, `IBR_Multi_Event` e `IBR_Power_Imbalance_Ringdown`. Los límites y marcas de evento son explícitos en `GRID_SPECS`. `_resolve_scenario_csv` permite una raíz heredada cuando se autoriza. Migrar señales y marcas a TraceStore y mantener procedencia de cada ventana mediante NEXT-015 y NEXT-031.

## Figura 2 y paneles

`orchestrate_dashboard2` consume `B/global_metrics_report.csv` y `B/benchmark_full_report.json`, en particular `raw_run_records`. El generador guarda `B/Fig2_Mega_Dashboard.png`, PDF, SVG, EPS y `B/megadashboard2_reordered.png`. Los módulos `src/plotting/benchmark/mega_dashboard2_pXX.py` exponen `md2_subplot_XX`. Los índices indican fila y columna de una cuadrícula de ocho paneles. La disposición antigua en `tests/montecarlo/mega_dashboard2.py` es distinta.

| Panel | Entrada, transformación y ejes | Destino |
|---|---|---|
| 00 | `IEEE_Phase_Jump_60`, señales por estimador, alineación con `t_jump_s` o cero, tiempo relativo de −0,06 a 0,24 s frente a frecuencia en Hz. | NEXT-032 |
| 01 | `IEEE_Freq_Ramp`, `t_start_s` o cero, −0,05 a 0,20 s y Hz. | NEXT-032 |
| 10 | `IBR_Multi_Event`, `t_event_s` o 0,5 s, −0,03 a 0,85 s y Hz. | NEXT-031, NEXT-032 |
| 11 | `IBR_Power_Imbalance_Ringdown`, `t_event_s` o 1 s, −0,18 a 0,62 s y Hz. | NEXT-032 |
| 20 | Registros crudos, `m1_rmse_hz` por estimador y familia, cajas en Hz con escala logarítmica. Excluye LKF2. | NEXT-033 |
| 21 | `IBR_Harmonics_Large`, tiempo absoluto de 0,10 a 0,20 s y Hz. | NEXT-032 |
| 30 | CSV global, medias de `m2_mae_hz_mean` y `m13_cpu_time_us_mean`, CPU en µs/muestra frente a MAE en mHz, ambos logarítmicos. | NEXT-034 |
| 31 | CSV global, medias de `m5_trip_risk_s_mean` y CPU, µs/muestra frente a segundos. El código dibuja ceros en un piso gráfico. | NEXT-034 |

Los paneles temporales leen `B/<escenario>/<estimador>/<escenario>__<estimador>_signals.csv`. `plot_clean_tracking_panel` llama a `aggregate_aligned_curves` en `mega_dashboard2_time_utils.py`. Interpola cada ensayo sobre 900 puntos, conserva NaN fuera del soporte y calcula medianas por punto. Las columnas principales son `run_idx`, `t_s`, `f_hat_hz` y `f_true_hz`. La referencia procede del primer estimador. Los paneles 30 y 31 usan `_pareto_mask` para dominancia y muestran barras basadas en desviaciones agregadas. Migrar con máscaras explícitas, conteos y coste compatible mediante NEXT-024, NEXT-025 y NEXT-034.

## Diagnósticos de falla y EKF

`tests/scenarios/ibr_multi_event/test_ibr_multi_event_plot.py::test_ibr_multi_event_plot_and_csv` llama a `IBRMultiEventScenario.run` de `src/scenarios/ibr_multi_event.py`. Produce `tests/scenarios/ibr_multi_event/artifacts/ibr_multi_event.csv`, `ibr_multi_event2.png` e `ibr_multi_event_zoom.png`. El CSV contiene tiempo, tensión y frecuencia verdadera. La prueba fija semilla 42, evento a 0,5 s, salto de 45°, amplitud posterior 0,75 pu y RoCoF de −2 Hz/s durante 1 s. El zoom abarca desde 80 ms antes hasta 350 ms después del evento. Superpone una senoide de referencia, sombrea regiones y anota caída, salto, continua y pendiente. La referencia usa un arco seno que puede perder el cuadrante de fase. NEXT-031 debe obtener la fase del modelo y verificar las anotaciones.

`tests/estimators/ekf/test_ekf_plot.py::test_ekf_vs_zcd_visual_diagnostic` genera en su carpeta `artifacts` el PNG `ekf_vs_zcd_diagnostic.png`. Construye una señal de 50 a 52 Hz a 0,1 s, 10 kHz, ruido gaussiano con semilla 42 y desviación 0,005. `ZCDEstimator.estimate` y `EKF_Estimator.estimate` alimentan el panel de frecuencia junto a la referencia. Es diagnóstico visual. NEXT-032 añade errores y validez.

`tests/estimators/ekf/test_ekf_optimal_plot.py` recorre una malla de parámetros sobre esa señal. Escribe `ekf_rmse_sweep_results.csv`, `ekf_best_params_rmse.txt` y `ekf_vs_zcd_best_rmse_sweep.png` en la misma carpeta. La selección por RMSE sobre una sola realización requiere validación separada antes de afirmar generalización mediante NEXT-029.

## Monte Carlo, replay y ATLAS

`src/analysis/monte_carlo_engine.py::MonteCarloEngine.run_once` genera el escenario y evalúa el método. `sample_params` usa `base_seed + run_idx`. `save_csv` escribe `<escenario>__<estimador>_summary.csv` y `_signals.csv`. Las trazas incluyen parámetros y muestras cuando `capture_signals` está activo. NEXT-015 y NEXT-025 deben conservar identidad de realización, emparejamiento y cobertura.

`configs/journal-paper-replay.yaml` declara 32 escenarios, 100 ensayos, semilla base 12345, `artifact_tuned` y `capture_signals: false`. Requiere artefactos de ajuste en `artifacts/full_mc_benchmark`. `src/openfreqbench/tuning_trace_plots.py::build_tuning_trace_plots` lee `selected_replay/<objetivo>/<escenario>/<estimador>/run_spec.json` y reconstruye estimaciones mediante `_estimate_trace`. `_plot_trace_group` y `_plot_rmse_summary` producen figuras en `<run_root>/plots/ieee`, CSV `trace_summary_ieee_mhz.csv` y manifiesto `ieee_plot_manifest.json`. Son diagnósticos de replay con ventana configurable y límites de error gráficos. NEXT-017, NEXT-029 y NEXT-036 deben conservar especificaciones, escala y procedencia.

`src/pipelines/atlas_sweep.py::build_atlas_scenarios` crea barridos de severidad. `save_rmse_family_plot`, `save_method_map`, `save_sign_asymmetry` y `save_pareto_plot` consumen el CSV global y escriben PDF y PNG de deterioro, mapa, asimetría y Pareto. El Pareto usa medianas de RMSE, CPU y latencia estructural por estimador y barrido. `save_multipage_dashboard` genera el PDF de páginas múltiples. `docs/ATLAS_PIPELINE.md` describe políticas default, fixed_policy y oracle. NEXT-030 y NEXT-034 deben distinguir políticas y equipos, conservar signos y mostrar celdas ausentes.

## Reportes e hipótesis

`src/openfreqbench/reports.py::build_report_outputs` lee el JSON de benchmark, clasifica alcance y escribe tablas CSV, gráficos en `report/plots`, `analysis_summary.json` y `analysis_summary.md`. Los gráficos incluyen `pareto_rmse_cpu.png`, `scenario_rmse_heatmap.png`, `family_rmse_boxplot.png`, intervalos de RMSE y CPU, fallos, sensibilidad de ranking y diferencia IBR. `_save_signal_traces` lee CSV señalados en el informe y crea `trace_<escenario>__<estimador>.png`. NEXT-035 debe consumir resultados guardados y declarar ausencias.

Otra ruta, `src/pipelines/report_builder.py::build_benchmark_report`, lee JSON de ejecución y estadísticas opcionales. Escribe `benchmark_report.md`, `benchmark_report.html`, `benchmark_appendix_tables.csv` y `benchmark_run_manifest.json` con huellas SHA-256. El HTML contiene texto preformateado. Las dos rutas de reporte tienen contratos distintos.

`configs/hypotheses_preregistered.yaml` declara hipótesis, métricas, grupos, alfa y corrección. `src/pipelines/stats_hypotheses.py::run_hypotheses` valida el esquema, selecciona registros crudos, calcula Mann–Whitney, delta de Cliff e intervalo bootstrap, y aplica Holm o BH. Escribe `statistical_tests_report.json`, CSV y Markdown. La CLI de `src/openfreqbench/cli.py` permite una entrada no canónica al pasar `require_canonical_input=False`. NEXT-025 debe tratar explícitamente el emparejamiento y NEXT-017 registrar el contrato elegido.

## Brechas y decisiones

- No se ejecutaron figuras ni se verificó su equivalencia visual o publicación editorial. Las rutas de código y las salidas previstas sirven como inventario.
- La raíz heredada de señales se busca en `resolve_signal_csv` incluso si el orquestador desactiva su fallback. Evitar mezclar raíces sin un manifiesto.
- El panel 20 anuncia N=60 de forma fija. Obtener el número real de ensayos y cobertura. El piso de riesgo del panel 31 debe identificarse como representación gráfica.
- La función antigua de prueba de dashboard fabrica curvas cuando faltan trazas. No admitir curvas simuladas como evidencia de estimadores.
- El resumen de frecuencia de `IBR_Multi_Event` admite `freq_post_hz`, mientras la fase sigue la rampa RoCoF. La referencia puede discrepar de la derivada de fase. Separar versiones físicas y revisar resultados antes de publicar.
- La prueba de zoom combina referencia estimada por arco seno y posiciones de anotación fijas. Validar fase y solapes con NEXT-031.
- La receta de replay desactiva captura de señales. Los gráficos temporales requieren archivos compatibles o una reconstrucción identificada. No equiparar ambas procedencias.
- Los contrastes de P03 agrupan registros por selectores. Revisar independencia, multiplicidad y separación entre ajuste y prueba antes de trasladar conclusiones.
- La mención de formatos vectoriales describe exportaciones del código. La aceptación editorial y las huellas del artefacto publicado siguen pendientes de comprobar.
