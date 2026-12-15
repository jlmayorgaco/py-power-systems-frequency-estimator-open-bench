# OpenFreqBench · ejecución por tickets

El repositorio oficial es [jlmayorgaco/py-power-systems-frequency-estimator-open-bench](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench). La raíz de trabajo contiene `pyproject.toml` y `src/openfreqbench`. Los documentos de relanzamiento están en [docs/next](docs/next/PLAN.md). Esta guía aplica a las tareas del repositorio. Si el usuario pide otro alcance, síguelo.

## Coordinación

1. Para elegir trabajo ejecuta `python scripts/next_tickets.py --ready`. Lee un solo `docs/next/tickets/NEXT-NNN.md` y las secciones del plan que indique. Los antiguos OFB-xxx tienen otra numeración.
2. Antes de editar revisa `git status --short` y `git diff -- <rutas>`. Respeta cambios locales y ficheros sin seguimiento. Mantén P03 como referencia externa de solo lectura. No mezcles instalaciones de ambos paquetes.
3. El coordinador asigna un ticket listo por agente y cambia su estado a `doing`. Paraleliza únicamente si no comparten rutas ni dependen entre sí. Usa los perfiles `luna_science`, `luna_engine`, `luna_evidence` o `luna_review` de `.codex/agents/`. Los agentes no delegan. Para ahorrar contexto pasa ID, raíz, límites y comando de prueba.
4. El agente implementa el cambio mínimo en las rutas indicadas, agrega o mantiene controles positivos y negativos y ejecuta su comando. Código, docstrings y pruebas en inglés. Reportes de trabajo en español. Si la solución exige otra decisión científica o archivos fuera del alcance, documenta el bloqueo al coordinador.
5. El coordinador comprueba el diff y las pruebas. Solo él actualiza el estado y la evidencia del ticket, regenera el índice con `python scripts/next_tickets.py --write` y ejecuta `python scripts/next_tickets.py --check`. Un fallo ajeno se reporta con prueba concreta. No marcar como cerrado un criterio pendiente.

## Reglas científicas

- Reutiliza `BaseEstimator.update/reset`, `ScenarioBase.build` y `SeedSchedule`. Ningún estimador conoce la referencia, la semilla, el evento futuro o la métrica. Evalúa con la misma realización por pareja.
- Separa ajuste, validación y prueba. No conviertas datos ausentes en aciertos. Conserva fallos y cobertura. Un cambio de referencia física exige nueva versión.
- No edites los resultados históricos. Evita pruebas de red, conjuntos externos obligatorios, dependencias GPU, commits, despliegues o publicaciones salvo petición expresa. No añadas omisiones ni cambies umbrales solo para pasar CI.

## Entorno y entrega

En PowerShell usa `.\.venv-ofb\Scripts\Activate.ps1` o llama directamente a `.\.venv-ofb\Scripts\python.exe`. Los comandos de tickets presuponen ese entorno. Para probar el ejemplo desde fuentes, `$env:PYTHONPATH = (Resolve-Path src).Path`.

Devuelve ID, archivos, resumen del cambio, comando ejecutado con recuento y riesgos pendientes. Evita volcar logs completos. Ejemplo de asignación para el coordinador, «Usa luna_science para NEXT-007. Lee el ticket y su sección de diseño. Respeta el diff local. Entrega el diagnóstico y las pruebas del ticket».
