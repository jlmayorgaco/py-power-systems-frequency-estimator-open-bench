# Controles históricos del UKF · #212

Se ejecutaron los dos árboles de Git mediante `scripts.frozen_source.export_tree` en directorios temporales independientes. Cada proceso importa el paquete archivado y verifica su ubicación. No se modificaron los valores predeterminados del estimador.

La entrada es una senoide de amplitud 1, fase inicial 0 y frecuencia 59,5 Hz, con 20 000 muestras a 10 000 Hz. El UKF usa `q_omega=1`, `r=0.01`, `alpha=0.001`, `beta=2` y `kappa=0`. Los parámetros internos de inicialización y las reglas de validez son los de cada revisión archivada. El RMSE se calcula sobre las salidas válidas respecto de 59,5 Hz.

| Revisión | RMSE (Hz) | Primera muestra válida (índice desde cero) | Muestras válidas |
| --- | ---: | ---: | ---: |
| `80c0a80eb127961cbd0795d1f894996470e951ad` | 0,6008550462 | 333 | 19 667 |
| `2f9736487cec7de15113004efabe31709a927ddf` | 1,1640188844 | 333 | 19 667 |

Ambas máscaras coinciden y son válidas desde el índice 333 hasta el final. La tolerancia respecto de los valores de aceptación es 10⁻⁶ Hz. El segundo árbol incorpora el cambio en la generación de puntos sigma y el cálculo compartido. Estos controles describen este estímulo concreto y no establecen una clasificación general.

La evidencia conserva los parámetros, las versiones de ejecución y las huellas SHA-256 de la señal, la máscara y cada archivo Python del paquete archivado en [controls.json](evidencia/kalman212/controls.json).

Desde la raíz, con las dependencias del entorno instaladas, se comprueba la evidencia mediante

```powershell
.venv-ofb/Scripts/python.exe -m scripts.controls212 --check
.venv-ofb/Scripts/python.exe -m pytest tests/test_controls212.py
```

La opción `--write` regenera el archivo después de validar los criterios. Se necesitan ambas revisiones en el repositorio local.
