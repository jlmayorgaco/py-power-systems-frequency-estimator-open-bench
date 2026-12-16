---
id: NEXT-053
status: doing
priority: P1
agent: luna_science
depends_on: [NEXT-025, NEXT-052]
---

# NEXT-053 Contrastar hipótesis con el protocolo congelado

## Objetivo

Estudiar si la ventana cambia la ventaja relativa de dos estimadores sobre escalones emparejados. Distinguir la exploración P03 de la confirmación nueva.

## Alcance

Crear `docs/next/study/frequency-step.md`, `src/openfreqbench/stats/paired_contrasts.py` y `tests/unit/stats/test_paired_contrasts.py`. Leer las salidas del piloto y el módulo de bootstrap. Excluir ajustes de los métodos.

## Trabajo

1. Registrar hipótesis primaria, margen en Hz, tolerancia de cobertura, tamaño de muestra según piloto y corrección de multiplicidad antes de usar semillas reservadas.
2. Contrastar el cambio de RMSE A menos B al pasar de un ciclo a 100 ms, emparejando ambos métodos, ventanas y signos por semilla.
3. Publicar tamaños efectivos, intervalo y regla de decisión. Separar fallos y contrastes exploratorios.

## Aceptación

- [ ] Un cambio de -0,1 a +0,2 Hz da un contraste de +0,3 Hz.
- [ ] Al invertir los métodos cambia el signo, sin modificar el tamaño muestral.
- [ ] Un par incompleto cuenta como fallo y no altera artificialmente la estimación.

## Verificación

`python -m pytest -q tests/unit/stats/test_paired_contrasts.py`

## Evidencia

Pendiente. Registrar comando, resultado y limitaciones.
