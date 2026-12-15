---
id: NEXT-078
status: todo
priority: P1
agent: luna_review
depends_on: [NEXT-077]
---

# NEXT-078 Normalizar el estilo sin alterar notación matemática ni registros

## Objetivo

Restablecer la comprobación global de Ruff preservando la notación científica y los efectos del descubrimiento de métodos.

## Alcance

Fuentes y pruebas de las suites anteriores. Revisar importaciones antes de usar correcciones automáticas. Excluir resultados históricos.

## Trabajo

1. Separar diagnósticos de texto matemático de los cambios ejecutables. La auditoría local contó 520 hallazgos, incluidos 316 relativos a Unicode en comentarios y docstrings.
2. Verificar la necesidad de importaciones con efectos secundarios, preservar las unidades y aplicar cambios pequeños por módulo.
3. Comparar la lista de métodos y escenarios, y ejecutar las pruebas antes y después.

## Aceptación

- [ ] Ruff termina sin errores y sin desactivar familias de reglas.
- [ ] La colección de escenarios y las puntuaciones del control IBR se conservan.

## Verificación

`python -m ruff check src tests` y `python -m pytest -q tests`

## Evidencia

Pendiente. Registrar comando, resultado y limitaciones.
