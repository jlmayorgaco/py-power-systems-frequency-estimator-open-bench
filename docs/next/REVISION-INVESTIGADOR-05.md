# Revisión del flujo investigador · 05

## Alcance y reproducción

Base local 55b20c6c3fa5bcc3d8735c5ec6c46dbd2e1a7b60. Se revisó el árbol de trabajo actual, incluidos los cambios locales. La referencia histórica de las incidencias es d48d715. Esta revisión no certifica instrumentos ni resultados de campo.

```sh
python -m pytest tests/unit/test_research_method.py tests/unit/test_research_scores.py tests/unit/test_research_physics.py tests/integration/test_research_cli.py tests/test_review_research05.py -q
python -m pip wheel . --no-deps -w dist
ofb new-method method.py
ofb benchmark method.py --trials 2 --workers 2 -o report
ofb verify-benchmark report
```

Se ejecutaron 47 pruebas satisfactorias. Para la prueba instalada se copió el código a un directorio temporal, se construyó una rueda sin aislamiento de construcción y se instaló con --no-deps en un directorio independiente. Se reutilizaron las dependencias del entorno de desarrollo. Desde fuera del repositorio, el diagnóstico de dos ensayos produjo 12 contrastes diagnósticos y dos retenidos. La verificación devolvió 0. Repetir la salida devolvió 2. Añadir una línea a scores.csv hizo que la verificación devolviera 2. No se repitió aquí la campaña completa de 60 ensayos ni la matriz ampliada.

## #215 · Interfaz local

Se inspeccionó la carga de bytes, la identidad SHA-256 y la creación de módulos nuevos. Las pruebas existentes cubren mutación de entradas, nombres repetidos, máscaras, cero y estado nuevo. El control adicional demuestra que un estimador offline puede consultar muestras futuras. La clasificación offline debe conservarse al interpretar resultados. El código local tiene acceso al proceso, al sistema y a módulos importados. No hay aislamiento de seguridad.

Disposición propuesta · Aceptable para código de confianza. Riesgo medio de contaminación mediante dependencias o estado global compartido. Fijar entorno y ejecutar código revisado.

## #216 · Soporte compartido

El control independiente calcula el RMSE escalar sobre 990 muestras compartidas y contrasta los resultados en mHz. Otro control retira 40 de 1.000 muestras difíciles y cambia el signo del efecto aun con 96 % de cobertura. Las pruebas existentes cubren límites, duplicación, soporte nulo y bloques incompletos. El intervalo remuestrea realizaciones completas y se retiene con menos de 60 identidades independientes.

Disposición propuesta · Aceptable para el estimando sobre la intersección observada. Riesgo alto de interpretación si faltan muestras de forma selectiva. El umbral no elimina ese sesgo. Los controles están en tests/test_review_research05.py.

## #217 · Informe offline

La presentación consume las tablas y el ensayo planificado. La rueda produjo index.html y figuras SVG/PDF sin servidor. Se inspeccionaron las rutas de generación y los límites de escala. La evidencia incluye unidades, cobertura y resultados retenidos. El ensayo ilustrativo puede mostrar fallos.

Disposición propuesta · Aceptable con alcance limitado. No se repitió una inspección visual de todos los tamaños de pantalla ni se certificó accesibilidad. La revisión visual previa consta en research-review.md.

## #218 · Ejecución y verificación

La rueda ejecutó creación, comparación y verificación desde un directorio externo. Se comprobó el rechazo de sobrescritura y de un CSV modificado. El verificador reconstruye entradas y recalcula puntuaciones sin importar el candidato. El plan fija semillas, orden y parámetros de controles. El diagnóstico corto retiene incertidumbre.

Disposición propuesta · Aceptable para integridad local. Riesgo alto si se confía en un manifiesto que un atacante puede reescribir. Conservar el digest externamente y usar --expected-sha256. No se autenticaron las figuras binarias mediante regeneración independiente.

## #219 · Auditoría adversarial

Se contrastaron código, pruebas de física y puntuación y los controles independientes anteriores. La fase regular excluye el impulso instantáneo del salto de fase. Los resultados incluyen salidas retenidas. Los detalles de la reconstrucción previa y los intervalos están en research-review.md. Los 47 tests locales complementan esa revisión.

Disposición propuesta · Mantener revisión de las afirmaciones limitada al perfil sintético. Riesgo alto para afirmaciones metrológicas o de latencia. Las salidas retenidas pueden incluir valores mantenidos, sin medir antigüedad de información, coste de ejecución ni retardo de adquisición. La comparación offline es descriptiva. Los intervalos son puntuales y la selección de semillas no representa una validación ciega de campo. Se requiere referencia independiente y presupuesto de latencia para esa calificación.
