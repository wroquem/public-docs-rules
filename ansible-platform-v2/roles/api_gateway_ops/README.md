# api_gateway_ops

Requiere una API de gestión compatible con PUT a `openapi`, `route` y `policy` bajo `base_url`. Los tres documentos son objetos JSON completos. Para rollback el llamador suministra los documentos anteriores; la operación no es transaccional y un fallo puede dejar una publicación parcial.

Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`. El llamador gestiona snapshots, credenciales y coordinación; los errores se propagan. No hay valores predeterminados.
