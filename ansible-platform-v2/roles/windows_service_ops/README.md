# windows_service_ops

Requiere Windows y la colección `ansible.windows`. La ruta del ejecutable debe existir en el destino. Para rollback, `path` debe apuntar al ejecutable de la versión anterior.

Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`. El llamador gestiona snapshots, credenciales y coordinación; los errores se propagan. No hay valores predeterminados.
