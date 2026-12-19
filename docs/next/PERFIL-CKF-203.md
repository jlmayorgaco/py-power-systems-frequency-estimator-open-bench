# #203 · Perfil retrospectivo de CKF

El [registro de ejecución](evidencia/profile203.json) compara las fuentes Git `80c0a80eb127961cbd0795d1f894996470e951ad` y `a643abc36b56cb776dc1b6c20dfa97821477b1d3`. El script exporta cada árbol de fuentes a un directorio temporal y ejecuta cada versión en un intérprete separado. Se limitan los hilos numéricos a uno. La huella de entrada usa bytes float64 little endian de la tensión.

```sh
python -m scripts.profile203 --output profile203.json
python -m pytest tests/test_profile203.py -q
```

El perfil `cProfile` de la versión anterior cubre 50 000 actualizaciones del tono de 60 Hz. `_ckf_step` acumuló 4,167 s de los 4,396 s del perfil. Las operaciones de productos exteriores y Cholesky aparecieron entre los costes acumulados. El perfil se tomó después de seleccionar el objetivo y sus tiempos incluyen la instrumentación.

| Medida | Anterior | Vectorizada |
| --- | ---: | ---: |
| Mediana de cinco bucles calientes | 3,013 s | 1,861 s |
| Una ejecución de matriz completa | 6,851 s | 5,722 s |

El bucle incluye las llamadas por muestra y los objetos de salida. La matriz ejecuta la CLI de CKF con tono, ruido y rampa, una realización y un trabajador. Incluye arranque del proceso, generación, cálculo, exportación y verificación. La matriz se midió una vez por versión. Las dos medidas tienen alcances distintos. El cociente de medianas del bucle es 1,62×. Las cifras de matriz son observaciones locales sin intervalo de incertidumbre.

Las máscaras coincidieron y la diferencia máxima observada fue 0 Hz en los tres escenarios. El tono tiene 49 667 salidas válidas y los otros dos 19 667 cada uno. El cambio de geometría de UKF queda excluido. Los controles de paridad rechazan máscaras y valores alterados. La selección previa de CKF carece de un perfil registrado anterior al cambio. Este perfil retrospectivo no reconstruye esa decisión histórica.
