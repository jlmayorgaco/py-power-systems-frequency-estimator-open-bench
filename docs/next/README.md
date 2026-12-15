# OpenFreqBench · tablero de ejecución

[Arquitectura y plan](PLAN.md) · [Instrucciones Luna](../../AGENTS.md)

**78 tickets** · 44 cerrados · 14 en curso · 0 listos · 20 en espera · 0 bloqueados.

Elige un ticket listo por agente. Verifica las rutas de escritura antes de paralelizar. P0 cubre validez y contratos, P1 el piloto y P2 ampliaciones. La condición de listo solo depende del grafo. Las decisiones externas siguen pendientes.

Desde la raíz usa `python scripts/next_tickets.py --ready`. Tras actualizar un ticket regenera el índice con `python scripts/next_tickets.py --write`. Comprueba coherencia con `python scripts/next_tickets.py --check`.

| ID | Objetivo | Prioridad | Agente | Estado | Depende de |
|---|---|---|---|---|---|
| [NEXT-001](tickets/NEXT-001.md) | Restablecer el contrato de escenarios y del ejemplo rápido | P0 | `luna_review` | Cerrado | — |
| [NEXT-002](tickets/NEXT-002.md) | Crear una falla IBR con referencia física coherente | P0 | `luna_science` | Cerrado | — |
| [NEXT-003](tickets/NEXT-003.md) | Medir ventanas de evento con cobertura explícita | P0 | `luna_science` | Cerrado | — |
| [NEXT-004](tickets/NEXT-004.md) | Ejecutar métodos emparejados por semilla | P0 | `luna_engine` | Cerrado | 002, 003, 005 |
| [NEXT-005](tickets/NEXT-005.md) | Distinguir esqueletos de estimadores disponibles | P0 | `luna_engine` | Cerrado | — |
| [NEXT-006](tickets/NEXT-006.md) | Verificar la CLI, las semillas y el control de 50 Hz | P0 | `luna_review` | Cerrado | 001 |
| [NEXT-007](tickets/NEXT-007.md) | Revisión del filtro lineal de Kalman | P0 | `luna_science` | Cerrado | 005 |
| [NEXT-008](tickets/NEXT-008.md) | Verificación de la referencia IBR histórica | P0 | `luna_science` | Cerrado | 002 |
| [NEXT-009](tickets/NEXT-009.md) | Paridad de cruces por cero | P0 | `luna_science` | Cerrado | 005 |
| [NEXT-010](tickets/NEXT-010.md) | Diagnóstico de faltantes en Prony | P0 | `luna_science` | Cerrado | 003 |
| [NEXT-011](tickets/NEXT-011.md) | Resolver una receta versionada antes de ejecutar | P0 | `luna_engine` | Cerrado | 004 |
| [NEXT-012](tickets/NEXT-012.md) | Separar protocolo de evaluación y predicción | P0 | `luna_engine` | Cerrado | 004 |
| [NEXT-013](tickets/NEXT-013.md) | Versionar la identidad de entradas y comparaciones | P0 | `luna_engine` | Cerrado | 011, 012 |
| [NEXT-014](tickets/NEXT-014.md) | Registrar equivalencias de P03 y perfiles históricos | P0 | `luna_science` | Cerrado | 003, 008, 059 |
| [NEXT-015](tickets/NEXT-015.md) | Guardar y recuperar trazas sin ejecutar métodos | P0 | `luna_engine` | Cerrado | 013 |
| [NEXT-016](tickets/NEXT-016.md) | Conservar fallos en el denominador del ensayo | P0 | `luna_engine` | Cerrado | 012 |
| [NEXT-017](tickets/NEXT-017.md) | CLI de recetas versionadas | P1 | `luna_engine` | Cerrado | 011, 015 |
| [NEXT-018](tickets/NEXT-018.md) | Reanudación por identidad | P1 | `luna_engine` | Cerrado | 015 |
| [NEXT-019](tickets/NEXT-019.md) | Paralelismo local determinista | P1 | `luna_engine` | Cerrado | 018, 016 |
| [NEXT-020](tickets/NEXT-020.md) | Integración de funciones Python externas | P1 | `luna_engine` | Cerrado | 012 |
| [NEXT-021](tickets/NEXT-021.md) | Importación de predicciones CSV | P1 | `luna_engine` | Cerrado | 012, 015 |
| [NEXT-022](tickets/NEXT-022.md) | Declaración y validación de causalidad | P1 | `luna_engine` | Cerrado | 012 |
| [NEXT-023](tickets/NEXT-023.md) | Tiempos de disponibilidad y plazos | P1 | `luna_engine` | En curso | 022 |
| [NEXT-024](tickets/NEXT-024.md) | Coste por fase y repetición | P1 | `luna_engine` | Pendiente | 023 |
| [NEXT-025](tickets/NEXT-025.md) | Bootstrap pareado por semilla | P1 | `luna_science` | Cerrado | 004 |
| [NEXT-026](tickets/NEXT-026.md) | Establecimiento con censura | P1 | `luna_science` | En curso | 003 |
| [NEXT-027](tickets/NEXT-027.md) | Distribución y colas del error | P1 | `luna_science` | En curso | 003 |
| [NEXT-028](tickets/NEXT-028.md) | RoCoF nativo y derivado | P1 | `luna_science` | Cerrado | 002, 003 |
| [NEXT-029](tickets/NEXT-029.md) | Separación del ajuste | P1 | `luna_science` | Cerrado | 005 |
| [NEXT-030](tickets/NEXT-030.md) | Barridos pareados ATLAS | P1 | `luna_science` | En curso | 025, 029 |
| [NEXT-031](tickets/NEXT-031.md) | Figura de falla IBR | P1 | `luna_evidence` | Cerrado | 015 |
| [NEXT-032](tickets/NEXT-032.md) | Comparación visual de EKF y ZCD | P1 | `luna_evidence` | En curso | 031 |
| [NEXT-033](tickets/NEXT-033.md) | Bandas y diferencias Monte Carlo | P1 | `luna_evidence` | Cerrado | 025, 015 |
| [NEXT-034](tickets/NEXT-034.md) | Mapa de severidad y Pareto | P1 | `luna_evidence` | Pendiente | 030, 024 |
| [NEXT-035](tickets/NEXT-035.md) | Informe HTML reproducible | P1 | `luna_evidence` | Pendiente | 032, 033 |
| [NEXT-036](tickets/NEXT-036.md) | Exportación para IEEE | P1 | `luna_evidence` | Pendiente | 035 |
| [NEXT-037](tickets/NEXT-037.md) | Procedencia y licencia del paquete | P0 | `luna_review` | Cerrado | — |
| [NEXT-038](tickets/NEXT-038.md) | Wheel limpio y CI multiplataforma | P1 | `luna_engine` | Cerrado | 017, 037 |
| [NEXT-039](tickets/NEXT-039.md) | Paquete privado de reproducción | P1 | `luna_evidence` | Pendiente | 015, 035 |
| [NEXT-040](tickets/NEXT-040.md) | Protocolo de piloto externo | P1 | `luna_review` | Pendiente | 038, 039 |
| [NEXT-041](tickets/NEXT-041.md) | Catálogo estático revisado | P2 | `luna_evidence` | Pendiente | 039 |
| [NEXT-042](tickets/NEXT-042.md) | Exportación local para publicación | P2 | `luna_engine` | Pendiente | 039 |
| [NEXT-043](tickets/NEXT-043.md) | Contrato declarativo de registro futuro | P2 | `luna_engine` | Pendiente | 041, 042 |
| [NEXT-044](tickets/NEXT-044.md) | Decidir qué núcleos pasan a producción | P1 | `luna_engine` | Pendiente | 024, 060, 064, 063 |
| [NEXT-045](tickets/NEXT-045.md) | Validación del piloto EKF | P0 | `luna_science` | Cerrado | 005 |
| [NEXT-046](tickets/NEXT-046.md) | Contrato por bloques de IpDFT | P1 | `luna_science` | En curso | 005, 022 |
| [NEXT-047](tickets/NEXT-047.md) | Validación temporal de TFT | P1 | `luna_science` | En curso | 005, 022 |
| [NEXT-048](tickets/NEXT-048.md) | RLS fuera de frecuencia nominal | P1 | `luna_science` | En curso | 005 |
| [NEXT-049](tickets/NEXT-049.md) | Integración de SOGI PLL | P1 | `luna_science` | En curso | 005, 037 |
| [NEXT-050](tickets/NEXT-050.md) | Catálogo dinámico versionado | P1 | `luna_science` | En curso | 002 |
| [NEXT-051](tickets/NEXT-051.md) | Perturbaciones aisladas del catálogo | P1 | `luna_science` | Pendiente | 050 |
| [NEXT-052](tickets/NEXT-052.md) | Receta del piloto comparativo | P1 | `luna_science` | Pendiente | 009, 045, 046, 047, 048, 049, 051, 017 |
| [NEXT-053](tickets/NEXT-053.md) | Contrastar hipótesis con el protocolo congelado | P1 | `luna_science` | Pendiente | 025, 052 |
| [NEXT-054](tickets/NEXT-054.md) | Comparar dos reglas sobre las mismas predicciones | P1 | `luna_science` | Pendiente | 012, 015, 026 |
| [NEXT-055](tickets/NEXT-055.md) | Alinear fasores y tasas de reporte de referencia | P2 | `luna_science` | Pendiente | 023, 028 |
| [NEXT-056](tickets/NEXT-056.md) | Trazar requisitos y propuestas de perfiles PMU | P2 | `luna_science` | Pendiente | 054, 055 |
| [NEXT-057](tickets/NEXT-057.md) | Consumir capturas reales con referencia opcional | P2 | `luna_engine` | En curso | 012, 021 |
| [NEXT-058](tickets/NEXT-058.md) | Trazar experimentos y figuras de P03 hasta sus datos | P0 | `luna_evidence` | Cerrado | 006 |
| [NEXT-059](tickets/NEXT-059.md) | Inventariar métodos, métricas y escenarios de P03 | P0 | `luna_science` | Cerrado | 005 |
| [NEXT-060](tickets/NEXT-060.md) | Probar núcleos C++ por bloque en Monte Carlo pareado | P0 | `luna_engine` | Cerrado | 004 |
| [NEXT-061](tickets/NEXT-061.md) | Diagnóstico local del cambio de orden por ventana | P0 | `luna_evidence` | Cerrado | 004, 060 |
| [NEXT-062](tickets/NEXT-062.md) | Congelar la matriz histórica y su alternativa corregida | P0 | `luna_science` | Cerrado | 008, 014, 059 |
| [NEXT-063](tickets/NEXT-063.md) | Identificar pares de P03 mediante archivos de contraste | P0 | `luna_science` | Cerrado | 009, 045, 059 |
| [NEXT-064](tickets/NEXT-064.md) | Validar la biblioteca opcional en integración continua | P1 | `luna_engine` | En curso | 060 |
| [NEXT-065](tickets/NEXT-065.md) | Reconstruir las seis filas de la Figura 1 | P1 | `luna_evidence` | En curso | 031, 058, 062 |
| [NEXT-066](tickets/NEXT-066.md) | Reproducir los cinco paneles temporales de la Figura 2 | P1 | `luna_evidence` | Pendiente | 032, 033, 058 |
| [NEXT-067](tickets/NEXT-067.md) | Completar la Figura 2 con distribución y fronteras de coste | P1 | `luna_evidence` | Pendiente | 034, 066 |
| [NEXT-068](tickets/NEXT-068.md) | Reproducir mapas y análisis de sensibilidad de P03 | P1 | `luna_evidence` | Pendiente | 025, 035, 054, 058 |
| [NEXT-069](tickets/NEXT-069.md) | Separar ajustes por objetivo y reproducción seleccionada | P1 | `luna_science` | En curso | 029, 015, 058 |
| [NEXT-070](tickets/NEXT-070.md) | Distinguir simulación dinámica y sustitución sintética en IEEE 39 | P2 | `luna_science` | Pendiente | 057, 058 |
| [NEXT-071](tickets/NEXT-071.md) | Reducir el tiempo del barrido IBR con CPU multinúcleo | P1 | `luna_engine` | Cerrado | 060, 061 |
| [NEXT-072](tickets/NEXT-072.md) | Medir el EKF en OpenCL de doble precisión | P1 | `luna_engine` | Cerrado | 071 |
| [NEXT-073](tickets/NEXT-073.md) | Extraer análisis, gráficos y reporte IBR fuera de los ejemplos | P1 | `luna_evidence` | Cerrado | 061, 071 |
| [NEXT-074](tickets/NEXT-074.md) | Consolidar el despliegue Docker de CPU | P1 | `luna_engine` | Cerrado | 071 |
| [NEXT-075](tickets/NEXT-075.md) | Reparar lectura y descubrimiento de la CLI de suites | P1 | `luna_engine` | Cerrado | 001, 005 |
| [NEXT-076](tickets/NEXT-076.md) | Comparar métodos externos con las mismas señales de un estudio | P1 | `luna_engine` | Cerrado | 017, 020, 021, 025 |
| [NEXT-077](tickets/NEXT-077.md) | Corregir el análisis de tipos de las rutas generales | P1 | `luna_review` | Cerrado | 075 |
| [NEXT-078](tickets/NEXT-078.md) | Normalizar el estilo sin alterar notación matemática ni registros | P1 | `luna_review` | Cerrado | 077 |
