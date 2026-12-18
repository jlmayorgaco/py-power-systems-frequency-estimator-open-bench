# Medición SIMD y trabajadores

Se comparan términos cuadrados f64 para 1, 8, 32 y 128 flujos independientes de 8.001 muestras. La referencia NumPy, el escalar C++, el vector explícito de 128 bits y el ABI de producción reciben las mismas matrices. La compilación desactiva la vectorización automática y la contracción de operaciones para aislar el vector explícito. Los trabajadores son hilos independientes. Se incluye asignación de buffers, llamadas, máscaras, reducción ordenada y creación y cierre del grupo. Se excluye generar las señales.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$py = './.venv-ofb/Scripts/python.exe'
& $py -B -m pytest tests/test_accel244.py -q
& $py -B scripts/accel244.py --compiler build/native-tools/ziglang/zig.exe --production artifacts/program/stream.dll --output artifacts/accel244/replay
```

La salida contiene CSV de cinco repeticiones, resumen con rangos, primeras llamadas tras paridad, coste de compilación, errores, muestras ausentes y edad máxima en muestras. La compilación puede usar caché del compilador. La figura muestra las curvas calientes. La primera llamada por configuración ocurre después de verificar los términos y tiene calentamiento previo. Se necesitan procesos nuevos para medir arranque frío completo.

En Windows 11, 22 CPU lógicas Intel, Python 3.13.9 y NumPy 2.5.5, las medianas de 128 flujos con un trabajador fueron 10,21 ms para NumPy, 11,88 ms escalar, 10,90 ms SIMD y 10,54 ms ABI. SIMD con dos y cuatro trabajadores tardó 19,99 y 19,37 ms. La carga y el modo energético no se controlaron. Los términos y máscaras coincidieron exactamente. Se conserva NumPy y el ABI existente para esta carga. La comparación no mide el motor recursivo completo.

GPU queda sin evaluar. En equipos sin compilador compatible se puede usar NumPy o el ABI disponible. No se habilita una ruta GPU automática. Se requiere una segunda máquina antes de generalizar.
