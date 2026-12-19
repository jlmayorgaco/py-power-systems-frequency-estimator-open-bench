# Revisión del motor y laboratorio · #264

Se revisaron #232, #233, #244, #239, #240, #241, #242 y #243. El alcance fue la ejecución local y la detección de resultados engañosos. No se modificaron fuentes C++ ni binarios.

## Correcciones

- #233 podía reanudar un registro válido copiado a la ruta de otro caso, backend o número de trabajadores. Ahora se comprueban esos tres campos. Las referencias existentes se reconstruyen y comparan en tipo y valores antes de usarse. El cambio de hash del script crea una identidad nueva para las mediciones. Las cifras anteriores de `NATIVO233.md` quedan como observaciones históricas.
- #239 podía emitir un informe sin resultados Wasm si el manifiesto estaba vacío. Se exige el esquema y el par portable/SIMD con nombres, tamaños y hashes válidos. Se comprueba la cobertura de trabajos y el ejecutor rechaza listas vacías. Los manifiestos incompletos o corruptos fallan antes de crear el directorio de salida.

## Comprobaciones y límites

- Las pruebas de perfil, stream, aceleración, conformidad, revisión privada, paridad y verificación del laboratorio pasaron en el entorno local. Las pruebas nuevas cubren reanudación cruzada, referencia corrupta, manifiesto incompleto, módulo corrupto y trabajos vacíos.
- La ejecución fresca de #233 y su reanudación terminaron correctamente. Los ocho grupos frescos tuvieron error máximo observado de 0 Hz. La reanudación queda marcada como no comparable para tiempos. En #239 se ejecutaron 16 trabajos por entorno en Node, Chromium y Firefox, con error máximo nativo/Wasm de 0 Hz.
- Se verificaron exportaciones reales de Chromium con 60 bloques y Firefox con candidato. El verificador confirma el cálculo sobre las muestras exportadas. Los resultados no acreditan por sí solos la ejecución del método.
- #232 conserva separados los costes de prefijo, continuación y reproducción. Sus tiempos dependen de la máquina y la carga. #244 mide términos cuadrados y no el estimador recursivo completo. GPU y hilos no justifican cambiar la ruta predeterminada.
- #240/#241 limitan cada trabajo y mantienen el estado en el navegador. #242 permite únicamente módulos locales con ABI y memoria acotadas. El aislamiento y el tiempo máximo siguen siendo necesarios para evitar bloqueos.
- #243 depende de la clave y del índice reciente obtenidos por un canal de confianza. El recibo de reproducción requiere una ejecución independiente evaluada por el revisor. El historial local requiere una cabecera anclada externamente para detectar una reescritura completa.

No se concede aprobación humana ni se acredita conformidad IEEE. La incorporación por un investigador nuevo y las mediciones en otra máquina siguen pendientes según el programa.
