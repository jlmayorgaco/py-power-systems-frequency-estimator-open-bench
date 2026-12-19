# Plan de ejecución · estimadores en flujo

## Objetivo

Un investigador debe poder cambiar el tamaño de los bloques sin cambiar el
resultado de su método. La entrega de una frecuencia, su validez y la llegada
de información nueva se miden por separado. La ruta de integración se sigue
en [#227](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227).
Las pruebas numéricas reutilizan los controles de [230-v1](DIAGNOSTICO230.md).
La ejecución con [209-v1](PANEL209.md) es exploratoria porque esas señales ya
se examinaron. Conservar identificadores, salidas y configuración histórica.

## Orden de trabajo y criterios de salida

| Etapa | Tickets | Resultado mínimo verificable |
|---|---|---|
| 1 · TKEO | #252 | Diferencia hacia atrás con memoria persistente. Igualdad por muestra de salida, máscara, decisiones y estado final para cada partición. |
| 2 · ZeroCrossing | #253 | Distinguir arranque, medición nueva, retención y rechazo. Conservar el intervalo candidato, el instante avalado y la edad. |
| 3 · Cruces espurios | #254 | Aislar filtro y tiempo refractario en un diseño factorial sobre cruces ascendentes. Contar falsos positivos, omisiones y desplazamiento temporal. |
| 4 · Resto del catálogo | #251, #255, #231, #228, #212, #204, #211 | Separar orden y selección modal, historial de RLS y proyección, procedencia de modelos y controles de estimación restantes. |
| 5 · Validación | #221, #225, #226, #201, #208, #210, #238 | Congelar nuevas semillas, tiempos, ruido, entrada trifásica y relaciones con las referencias. Distinguir simulación, ensayo metrológico y cumplimiento. |
| 6 · Ejecución y simuladores | #232, #203, #207, #233, #244, #220, #234–#237 | Medir antes de acelerar. Verificar paridad de bloques, memoria, reanudación y procedencia de OpenDSS, ANDES y EMT. |
| 7 · Laboratorio local y web | #239–#243 | CLI reproducible y subconjunto WebAssembly en dos navegadores. Trabajo local, cancelación y comprobación de manifiestos sin ejecutar aportes en el servidor. |

Cada ticket incluye implementación o experimento aislado, pruebas positivas y
negativas, revisión independiente y evidencia enlazada. La aceptación científica
requiere nuevos datos de confirmación. Una revisión abierta o unos controles
de integración aprobados no equivalen a una versión publicada.

## Diseño fijado para las etapas 1 a 3

1. Reproducir los fallos en registros cortos. Para TKEO comparar una llamada,
   muestras individuales, longitudes 2, 3, 4, 64, 257, particiones aleatorias
   y vacías. Interrumpir, reiniciar y comparar con una instancia limpia.
2. Verificar cada una de las 2.400 entradas sintéticas de F01–F40, bloques
   0–59, contra el protocolo archivado. Comprobar la huella del archivo,
   el vector de tiempos, la tensión y la referencia. Mantener las muestras
   de arranque. Conservar las decisiones originales y los errores de dominio.
3. Evaluar 5.000 instantes de la ventana (0, 500] ms a 10 kHz. No desplazar
   las respuestas. Medir RMSE, pico, percentil 95, tiempo por encima de
   0,5 Hz, ausencias y actualizaciones nuevas. Informar el error de la salida
   numérica incluso si hasta ese instante sólo hay inicialización. Exigir al
   menos 95 % de soporte válido común por ensayo para un contraste pareado.
4. Promediar el RMSE de cada ensayo con igual peso por condición y bloque.
   Obtener intervalos puntuales al 95 % con 10.000 remuestreos de bloques
   completos y semilla 2092026. Separar los intervalos exploratorios de la
   evaluación de decisiones por evento. Mantener trazas y máscaras para revisión.
5. Generar tablas, figuras y un informe utilizable sin conexión. Publicar
   el código y la evidencia compacta en revisiones independientes. Mantener
   el material de trabajo local y los manuscritos fuera de las publicaciones.
