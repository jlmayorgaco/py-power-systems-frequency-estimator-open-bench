# SIMD con hilos en WebAssembly

El ensayo compara términos cuadrados f64 de `ofb_terms` sobre 1, 8, 32 y 128 flujos de 8.001 muestras. Usa las mismas entradas de `scripts.accel244.fixtures` que la prueba nativa. El núcleo explícito usa pares f64x2 y divide flujos independientes entre 1, 2 o 4 hilos. Los hilos se crean y unen en cada lote desde el grupo de Emscripten. El módulo reserva 64 MiB de memoria compartida y prepara cuatro trabajadores.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
& ./.venv-ofb/Scripts/python.exe -B scripts/threads244.py --output artifacts/program/threads244/replay
```

Se requiere Docker con `emscripten/emsdk:4.0.20`, Node, Playwright y el Chromium local indicados en `scripts/threads244.cjs`. Los módulos portables y SIMD proceden de `artifacts/program/web`. El servidor temporal escucha en un puerto local libre y aplica COOP y COEP. Una página sin aislamiento comprueba el rechazo. El ensayo termina el navegador y el servidor al finalizar. El código de prueba bloquea el hilo principal durante la unión de hilos y sirve para medición offline.

Se verifican términos, posiciones ausentes y resultados de reducción ordenada con conteos y edad máxima. Las cinco repeticiones calientes rotan el orden. El tiempo incluye copias de entrada y salida, ejecución y reducción en JavaScript. La carga de archivos y la compilación de módulos figuran en los tiempos iniciales. La construcción incluye el contenedor. Los tiempos dependen de la carga y la política energética.

En Chromium 151, Windows, 22 CPU lógicas, la última ejecución dio para 128 flujos medianas de 6,950 ms portable, 6,685 ms SIMD y 8,880, 6,495 y 6,805 ms con 1, 2 y 4 hilos. La ejecución anterior dio 4,290 ms SIMD y 5,785 ms con cuatro hilos. Los tiempos iniciales de carga e inicialización fueron 4,93, 3,75 y 28,53 ms para portable, SIMD y la versión con hilos. El modo energético quedó sin registrar.

Se conserva SIMD sin hilos para esta carga. Las diferencias calientes son variables y el grupo añade coste inicial. El ensayo cubre la puntuación de términos independientes y no mide estimadores recursivos. Las tablas, hashes y resultados de paridad están en `artifacts/program/threads244/final`.
