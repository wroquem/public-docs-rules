# db_migration_ops

Capa 1. Ejecuta el migrador autorizado del destino con `argv` (herramienta e historial) y un JSON por entrada estándar con `engine`, `endpoint`, `port`, `database`, `credential` y `scripts`; la credencial nunca viaja por argumentos. El migrador de referencia es `files/db_migrate.py`; el operador lo instala en la imagen y lo autoriza por ruta en el inventario (`allowed_commands`).

- **`flyway`** (Oracle, PostgreSQL y MongoDB): Flyway Community con licencia Apache 2.0. Copia los scripts versionados `V<versión>__<descripción>.<sql|js>` a un directorio temporal privado y ejecuta `flyway migrate` con `validateOnMigrate`, sin `clean` ni migraciones fuera de orden. Usuario y contraseña se pasan por variables de entorno del proceso.
- **`bteq`** (Teradata): BTEQ nativo con una tabla propia (`history`) con versión, descripción, checksum SHA-256 y fecha. Cada script pendiente se ejecuta en orden y su fila se inserta solo si terminó sin error; un checksum modificado en una versión aplicada o una versión pendiente anterior a la última aplicada rechazan la ejecución.

Liquibase 5 se rechazó porque su licencia FSL no es una licencia OSI. No hay rollback automático. La serialización entre ejecuciones la aporta el lock por clave de base de datos que toma la entrada. Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`; los errores se propagan y no hay valores predeterminados. Las pruebas usan ejecutables falsos de `flyway` y `bteq`; la integración con cada motor real debe validarse en el entorno.
