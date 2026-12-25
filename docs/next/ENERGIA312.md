# Energía explicada y ventana renovada · #312

**La regla no pasó su confirmación y el paquete no la ofrece.** Exigía que un tono explicara al menos el 20 % de la energía de la ventana y que la ventana se renovara tras una caída. Elimina casi todas las entradas sin tono de [#304](VALIDEZ304.md) con las ventanas predeterminadas. Acepta, sin embargo, entre el 14 y el 42 % de un ruido de paso bajo, y el límite registrado era el 1 %.

`legacy-v1` e `in-band-v1` no cambian. Esta rama no modifica ningún archivo de `src`. La única implementación está en `scripts/energy312.py`, para repetir el estudio.

## Regla ensayada

Una muestra es válida si lo es con `in-band-v1` y cumple además dos condiciones.

- **Energía explicada.** Se ajustan un coseno y un seno a la frecuencia entregada, por mínimos cuadrados, sobre la misma ventana que usó el método. Es de Hann en `IpDFT` y `FFTPeak` y rectangular en `RDFT` y `WLS`. La energía del ajuste, dividida por la energía total de la ventana, debe alcanzar el umbral. El cociente no depende de la escala de tensión.
- **La media no se resta** y el ajuste no tiene término constante. Una componente continua cuenta como energía sin explicar. Ninguno de los cuatro métodos la modela.
- **Renovación.** Una muestra no finita, `reset()` o N muestras idénticas seguidas ponen la cuenta a cero. La validez exige que se hayan renovado todas las muestras de las que depende la estimación: N, o N + `phase_avg` en `RDFT`.

## Orden del registro

Cada paso se subió a GitHub antes de ejecutar el siguiente. Las horas son las de recepción en GitHub (UTC, 25 de diciembre de 2026) y se pueden consultar en la actividad de la rama.

| Paso | Commit | Hora |
| --- | --- | --- |
| [Primer protocolo](protocols/energy312.json) | `0b7ca90cb29c1aa86c92170fee865e4ad4066ae9` | 16:27:43 |
| Primera calibración, sin umbral | `d6e6c9dbf6f51509b7e964393b9dbaadeb68fd50` | 16:31:27 |
| [Segundo protocolo](protocols/energy312-v2.json) | `333b95e88bd5ad8f85dff0f950cf4c0faa06a1bb` | 16:31:31 |
| Umbral de 0,2 y código de la confirmación | `f72e4d2578f0974b2c44dbb525143e9398e7ec7e` | 16:34:20 |
| Confirmación | `6625c01ffb55cf6f2970c05ea350808fc06a16ed` | 16:35:53 |

GitHub acredita el orden de los envíos. No acredita que no hubiera ejecuciones previas sin publicar. Declaramos que no las hubo. Antes de confirmar, el código de esa fase solo se probó con los registros de calibración y con otro tono en los cortes.

**Hubo dos intentos.** El primero no encontró umbral. Todas las entradas sin tono quedaban por debajo de 0,1, el margen registrado llevaba a 0,2, y ahí `RDFT` conservaba el 94,46 % y el 94,50 % de su cobertura, con un límite del 95 %. Las muestras de `RDFT` retiradas tenían errores de 20,88 a 34,99 Hz (de 11,87 a 15,93 Hz con ciclos enteros). El criterio contaba como pérdida la retirada de lecturas erróneas.

El segundo protocolo cambió ese criterio por la cobertura de las muestras con error de hasta medio bin, con semillas y nombre de política nuevos. **Es un criterio más favorable, elegido después de ver los datos del primer intento.** El propio protocolo admite que se sabe que esos datos lo cumplen (*is known to pass on them*).

Medio bin es fs/(2N): 4,9 Hz en `IpDFT`, 9,8 Hz en `FFTPeak` y `WLS`, 19,5 Hz en `RDFT` y 10 Hz con `nominal-cycles-v1`. Es un límite muy amplio para una banda de 40 a 80 Hz. En `RDFT` queda justo por debajo de los menores errores retirados en el primer intento, 20,88 y 11,87 Hz.

El segundo protocolo también fijó que sería el último y que, si fallaba, no se añadiría ninguna política.

## Resultado

La nueva calibración seleccionó 0,2. El mayor cociente sin tono fue 0,0916, el de los tonos exteriores en `WLS`.

| Criterio, sobre registros nuevos | Celdas que pasan | Resultado |
| --- | ---: | --- |
| C1. Sin tono en la banda, como máximo el 1 % válido | 49 de 64 | **No se cumple** |
| C2. Se conserva al menos el 95 % de las muestras con error de hasta medio bin | 24 de 24 | Se cumple, solo con el criterio cambiado |
| Criterio original de cobertura, sin límite en el segundo protocolo | 21 de 24 | **Habría fallado otra vez** |
| C3. Tras un corte, ninguna muestra válida antes de renovar la ventana | 16 de 16 | Se cumple |

Con el criterio original, `RDFT` predeterminado vuelve a quedar por debajo del 95 % en las tres clases. Las seis configuraciones de los otros métodos conservan toda la cobertura.

| Cobertura conservada | Tono con ruido | Armónicos | Continua pequeña |
| --- | ---: | ---: | ---: |
| RDFT, criterio original | **0,928** | **0,923** | **0,920** |
| RDFT, C2 | 1,000 | 1,000 | 1,000 |
| RDFT con `nominal-cycles-v1`, criterio original | 0,957 | 1,000 | 1,000 |
| RDFT con `nominal-cycles-v1`, C2 | 1,000 | 1,000 | 1,000 |

Fracción válida en C1. Cada par es la configuración predeterminada y la corrección opcional.

| Entrada | IpDFT | FFTPeak | RDFT | WLS |
| --- | ---: | ---: | ---: | ---: |
| Ruido AR(1), coeficiente 0,95 | **0,280 / 0,289** | **0,343 / 0,419** | **0,237 / 0,137** | **0,372 / 0,380** |
| Paseo aleatorio | **0,013 / 0,016** | **0,013 / 0,021** | **0,022** / 0,006 | **0,019 / 0,019** |
| Niveles aleatorios | 0 / 0 | 0 / 0 | 0 / 0,002 | 0,006 / 0,006 |
| Ruido blanco, impulsos, decaimientos, tonos y barrido exteriores | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

**El ruido AR(1) no contiene ningún tono, pero el 20,4 % de su potencia está entre 40 y 80 Hz.** Un umbral de 0,2 difícilmente podía rechazarlo. No depende de que la ventana sea corta: la de `IpDFT` abarca unos 6 ciclos y acepta el 28 %. La calibración solo tenía ruido blanco y no podía revelarlo.

**«49 de 64» depende de la semilla.** Una [prueba posterior](evidencia/energia-312-revision.csv), sin registrar, repite las dos clases con 60 registros nuevos. El ruido AR(1) falla siempre, con medias entre el 14 y el 38 %. En el paseo aleatorio, `IpDFT` queda en 0,86 ± 0,32 %, por debajo del límite que había superado. `RDFT` y `FFTPeak` con su corrección siguen claramente por encima, con 2,11 ± 0,26 % y 2,72 ± 0,51 %. El margen es un error estándar.

**En C3, el resultado de `RDFT` con NaN es vacío.** Su fasor queda no finito y no da ninguna muestra válida hasta `reset()`, tampoco con `legacy-v1`. Son 2 de las 16 celdas.

**Con esta regla, ningún umbral de la rejilla cumple C1 y C2 a la vez.** Es un barrido hecho [después de la confirmación](evidencia/energia-312-barrido-posterior.csv) y no selecciona nada. C1 necesita 0,7 o más, por `FFTPeak`. C2 falla en `RDFT` desde 0,5. En `IpDFT`, `FFTPeak` y `WLS`, 0,7 y 0,8 cumplirían los dos en estos mismos registros. Haría falta confirmarlo con datos nuevos.

## Fallos de #304, antes y después

Son casos conocidos al diseñar la regla y no cuentan como confirmación. [Tabla completa](evidencia/energia-312-fallos304.csv).

| Entrada | `in-band-v1` | Regla ensayada |
| --- | ---: | ---: |
| WLS, continua con saltos de 1 ULP o 10⁻⁴, continua decreciente, rampa | 1 | 0 |
| WLS, tonos de 20, 100, 120 y 300 Hz | 1 | 0 |
| RDFT, continua con saltos de 10⁻⁴ | 0,835 | 0 |
| RDFT predeterminado, 100 Hz | 0,120 | **0,120** |
| RDFT predeterminado, 85 Hz | 0,244 | **0,244** |
| RDFT predeterminado, 39 Hz | 0,382 | **0,233** |
| Ruido blanco, los cuatro métodos | 0,344 a 0,761 | 0 |
| IpDFT, N = 128, 81 Hz | 0,541 | **0,541** |
| FFTPeak, N = 128, 20 Hz | 0,127 | **0,127** |
| IpDFT, N = 1024, 39,5 Hz | 1 | **1** |

En negrita, lo que sigue sin detectarse. Con 128 muestras, algo menos de un ciclo, el cociente no retira ninguna muestra de los tonos exteriores ensayados. La lectura de `RDFT` a 100 Hz tiene un error de unos 21 Hz.

### Cortes

Un corte de 0,3 s en 16 posiciones, como en #304. Peor error de una muestra válida en los 200 ms siguientes, en Hz. La última columna es el error máximo del mismo tono sin corte. [Tabla completa](evidencia/energia-312-cortes.csv).

| Método | `in-band-v1` | Regla ensayada | Sin corte |
| --- | ---: | ---: | ---: |
| IpDFT | 16,16 | 2,32 | 2,32 |
| IpDFT, `hann-v1` | 16,36 | 0,008 | 0,008 |
| FFTPeak | 10,91 | 0,347 | 0,347 |
| FFTPeak, `hann-three-point-v1` | 18,38 | 0,008 | 0,008 |
| RDFT | 19,98 | 17,72 | 17,72 |
| RDFT, `nominal-cycles-v1` | 19,99 | 0 | 0 |
| WLS | 17,22 | 0,893 | 0,906 |
| WLS, `real-ls-v1` | 17,42 | 0,00001 | 0,00001 |

El coste es que la validez vuelve más tarde. En `IpDFT` tarda entre 1023 y 1508 muestras, cuando antes tardaba entre 26 y 511.

La renovación no actúa si el corte contiene ruido o dura menos que la ventana. Con un residuo de ruido de 0,01, el peor error sigue siendo de 19,98 Hz en `RDFT`, 17,71 Hz en `WLS` y 11,89 Hz en `FFTPeak`. Un corte de 200 muestras deja en `IpDFT` y `WLS` los mismos errores que `in-band-v1`.

## Cobertura perdida en tonos legítimos

[Tonos](evidencia/energia-312-tonos.csv) · [Eventos](evidencia/energia-312-dinamica.csv). Cuatro fases iniciales por fila.

- **Bordes de la banda y ventanas de 128 y 256 muestras.** `IpDFT`, `FFTPeak` y `WLS` no pierden nada. `RDFT` sí pierde: a 40,5 Hz pasa de 0,406 a 0,256. Ninguna de esas muestras retiradas tenía un error menor que medio bin.
- **Relación señal-ruido.** `IpDFT`, `FFTPeak` y `WLS` no pierden nada hasta −3 dB. `RDFT` pierde antes muestras con error de hasta medio bin: como máximo el 0,4 % de las previstas a 3 dB, entre el 4 y el 5 % a 0 dB y entre el 13 y el 15 % a −3 dB.
- **A −6 dB, condición añadida después de la confirmación.** Los protocolos solo registran 10, 6, 3, 0 y −3 dB. El tono aporta el 20 % de la energía y la regla retira cerca de la mitad de las muestras o más. `IpDFT`, `FFTPeak` y `WLS` pierden entre 42 y 58 puntos. `RDFT` baja de 0,712 a 0,170, y de 0,933 a 0,275 con `nominal-cycles-v1`.
- **Componente continua.** Con un nivel igual al doble de la amplitud se pierde toda la cobertura, salvo en `RDFT` predeterminado, que baja a 0,197. `IpDFT` con `hann-v1` medía ese tono con un error máximo de 0,01 Hz. **Una entrada con nivel medio alto, como la de un convertidor unipolar sin corregir, quedaría sin salida.**
- **Quinto armónico del doble de la fundamental.** Se pierden entre 34 y 100 puntos de cobertura.
- **Componente continua decreciente de 3 veces la amplitud, 50 ms.** Se pierden entre 6 y 29 puntos en los 200 ms siguientes.
- **Caída al 1 % de la amplitud.** Se pierden hasta 13 puntos.

**En los eventos de frecuencia y de fase la regla apenas actúa.** Esperábamos que fuera el mayor coste. En escalones de +1, −5 y +10 Hz, rampas de 1 y ±10 Hz/s y saltos de fase de 10 a 180 grados, `IpDFT`, `FFTPeak` y `WLS` no pierden ninguna muestra. `RDFT` pierde como máximo 3,4 puntos. La otra cara es que los errores del transitorio siguen siendo válidos: `WLS` llega a 12,06 Hz tras un salto de 180 grados, con cobertura 1.

## Relación con #314

`measured-support-v1` sigue contando como medidas las muestras que `RDFT` retiene. Con la regla ensayada ocurre en parte. [Tabla](evidencia/energia-312-soporte314.csv).

| RDFT | Válidas, `in-band-v1` | Con soporte | Válidas, regla | Con soporte |
| --- | ---: | ---: | ---: | ---: |
| 60 Hz, ventana 64 | 0,240 | 1,000 | 0,240 | 1,000 |
| 50 Hz, ventana 128 | 0,600 | 1,000 | 0,600 | 1,000 |
| 50 Hz, ventana 256 | 0,600 | 1,000 | 0,470 | 0,870 |
| Escalón de 60 a 55 Hz, ventana 256 | 0,880 | 1,000 | 0,850 | 0,970 |

Cuando la estimación bruta sale de la banda, `RDFT` repite el último valor y #314 lo da por retenido. Cuando la energía es insuficiente, la frecuencia sigue cambiando y no hay retención. A 50 Hz con 256 muestras, el candidato quedaría por debajo del 95 % que exige #314. No hemos cambiado esa regla.

## Límites

- **`run()` devuelve solo frecuencias.** Los corredores que lo usan no reciben máscara y no ven ninguna política de validez, tampoco `in-band-v1`.
- La regla no mide exactitud. Una estimación sesgada pasa si el tono explica la ventana.
- En `RDFT` el cociente se calcula en cada muestra, con coste O(N) en lugar de O(1). No hemos medido el tiempo.
- Señales sintéticas, una frecuencia de muestreo y nominal de 60 Hz. No hay registros reales.
- **Quitar la media no resuelve el problema.** En la misma [prueba posterior](evidencia/energia-312-revision.csv), restarla recupera toda la cobertura con una continua del doble de la amplitud. A cambio, el paseo aleatorio aceptado sube del 0,4–2,7 % al 7–24 %. Una prueba aparte del revisor, sin código publicado, dio de 0–4 % a 10–26 %.
- El segundo protocolo conserva por error el nombre `explained-refill-v1` en la definición de cobertura conservada y en la nota de las tablas secundarias. Se refiere a `explained-refill-v2`. No se ha editado porque está congelado.
- Una revisión independiente reprodujo las tablas y consideró válido el resultado negativo. Pidió las aclaraciones de esta nota. Estos cambios no se han vuelto a revisar.

## Decisiones abiertas para el mantenedor

1. **¿Se acepta el resultado negativo?** El código de la política opcional está en el commit `f72e4d2`. Adoptarla con 0,2 contradiría el protocolo.
2. **¿Interesa la renovación por separado?** Cumplió C3 y no tiene umbral. Antes hay que resolver que `RDFT` no se recupere de un NaN. Necesitaría un nombre propio y su registro.
3. **¿Merece la pena otro intento?** Exige un protocolo nuevo con ruido de paso bajo en la calibración, más registros de paseo aleatorio y una decisión previa sobre restar la media. Los datos posteriores apuntan a 0,7 u 0,8 sin `RDFT`.
4. **¿Debe `run()` entregar una máscara?** Sin ella, ninguna política llega a los corredores por lotes.
5. **¿Debe `in-band-v1` u otra política ser la predeterminada?** Este estudio no lo respalda.

## Reproducción

```sh
python -m scripts.energy312 check docs/next/evidencia
python -m scripts.energy312 first CARPETA
python -m scripts.energy312 calibrate CARPETA
python -m scripts.energy312 confirm CARPETA
python -m scripts.energy312 secondary CARPETA
python -m pytest tests/test_energy312.py
```

La primera orden recalcula las once tablas con una tolerancia de 0,001. **La integración continua no la ejecuta**, porque añadía entre 5 y 7 minutos a cada cambio por una regla descartada. Hay que lanzarla a mano al modificar `scripts/energy312.py` o alguno de los cuatro métodos; `--jobs` fija el número de procesos. Las pruebas solo repiten una muestra de filas. La carpeta debe existir. `confirm` repite los registros de la confirmación y no aporta evidencia nueva. En el commit de la confirmación la regla estaba en `src`. Al pasarla a `scripts` se compararon las cuatro tablas de entonces, idénticas byte a byte.

[Primera calibración](evidencia/energia-312-calibracion-v1.csv) · [Calibración](evidencia/energia-312-calibracion.csv) · [Confirmación](evidencia/energia-312-confirmacion.csv) · [Huecos de C3](evidencia/energia-312-huecos.csv). A la primera tabla se le añadieron después las columnas `accurate_*`. Las demás no cambiaron.
