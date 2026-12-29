# iis_ops

Requiere Windows, IIS y la colección `microsoft.iis`. El sitio usa el puerto HTTP indicado; el directorio de contenido debe existir en el destino. Para rollback, `path` y `port` deben apuntar a la versión anterior.

Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`. El llamador gestiona snapshots, credenciales y coordinación; los errores se propagan. No hay valores predeterminados.
