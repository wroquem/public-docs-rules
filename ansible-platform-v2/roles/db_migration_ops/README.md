# db_migration_ops

Requiere un adaptador ejecutable específico del motor, suministrado por el operador. Recibe por argv la herramienta (`liquibase`, `bteq` o `native`) y el nombre del historial, y por stdin JSON con `connection` y `scripts`. Para Liquibase debe ejecutar su mecanismo de historial; para BTEQ debe mantener una tabla de historial y checksum; para native debe mantener una colección de historial y checksum. El adaptador debe rechazar cambios de checksum, serializar ejecuciones concurrentes, registrar solo migraciones confirmadas y devolver error ante fallos. Esta interfaz requiere una implementación y pruebas de integración específicas del motor antes de utilizarse.

Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`. El llamador gestiona snapshots, credenciales y coordinación; los errores se propagan. No hay valores predeterminados.
