# Control de variables de conexión

Propósito: detectar definiciones de conexión fuera del inventario en archivos YAML de `vars/` y ejemplos, incluidos casos de render. Destino: CI y revisión local; nivel: herramienta liviana; dueño: equipo de plataforma. Versión: 1.0.0.

Desde `ansible-platform`, instala `requirements-dev.txt` y ejecuta `python tools/check_connection_vars.py`. El control analiza claves anidadas y todos los documentos YAML; falla ante errores de lectura o sintaxis. No inspecciona entradas proporcionadas al lanzar un job ni sustituye las restricciones del orquestador. Las dependencias de desarrollo permiten ejecutar `pytest tests/test_check_connection_vars.py`, `ruff check tools/check_connection_vars.py tests/test_check_connection_vars.py`, `ruff format --check tools/check_connection_vars.py tests/test_check_connection_vars.py` y `mypy tools/check_connection_vars.py`.
