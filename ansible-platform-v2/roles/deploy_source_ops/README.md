# deploy_source_ops

Descarga y limpia solo `.deploy/` mediante sparse checkout. La referencia debe ser un SHA completo o una referencia Git `refs/tags/<tag>`; las ramas no se aceptan. El token Git debe tener permisos de solo lectura.

Destino: controlador Ansible. Nivel: rol compartido de producción. Dueño: equipo de plataforma.
Entradas y puntos de entrada: véase `meta/argument_specs.yml`. Usar mediante `include_role` con `tasks_from`.
