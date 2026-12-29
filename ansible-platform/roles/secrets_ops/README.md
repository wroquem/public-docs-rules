# secrets_ops

Operaciones atómicas de lectura, escritura y rotación para el nodo de control y el contenedor del Execution Environment. Nivel: herramienta liviana. Dueño: equipo de plataforma. Versión: 1.0.0.

Los backends tienen nombre por categoría y cada uno vive en `tasks/backends/<backend>.yml`:

| Backend | Qué es | `read` | `write` | `rotate` |
| --- | --- | --- | --- | --- |
| `central_provider` | Proveedor central de credenciales | Sí | Sí | Sí |
| `kv_v2` | Gestor de secretos compatible con KV v2 | Sí | Sí | No |
| `env` | Variables de entorno | Sí | No | No |

Las rutas de `secrets_ops_map` son genéricas: `<ámbito>/<objeto>` o `<ámbito>/<entorno>/<nombre>`, en minúsculas y sin espacios ni `;`, `+`, `&` o `%`. Cada backend traduce la ruta a su sintaxis nativa por dentro y rechaza la sintaxis nativa: el filtro `secret_path_valid` valida la ruta y `central_parts` y `central_query` (en `filter_plugins/secrets_metadata.py`) la traducen para el proveedor central con la misma regla que el lookup `secret`: el penúltimo segmento es el contenedor (en mayúsculas) y el último es el objeto. Si la ruta de un secreto cambia por gestor, `backends.<backend>` la sobrescribe, también con una ruta genérica; en `env` es el nombre de la variable.

Las opciones y entradas están en `meta/argument_specs.yml`. `kv_v2` requiere `addr`, `mount`, `token_env`, `validate_certs`, `timeout` y opcionalmente `namespace`. `central_provider` requiere `url`, `app_id`, `validate_certs` y `timeout` para leer (más `client_cert` y `client_key` para mTLS y `reason` opcional) y `api_url`, `username_env`, `password_env`, `auth_type`, `concurrent_session`, `validate_certs` y `timeout` para escribir o rotar. `auth_type` es el método de inicio de sesión de la API de administración (por ejemplo `ldap` o `radius`; el filtro `central_auth_type` normaliza `ldap` a `LDAP` y `radius` a `RADIUS` sin distinguir mayúsculas, tanto al escribir como al rotar, y cualquier otro valor se usa tal cual como segmento del método). Las credenciales se entregan mediante variables de entorno protegidas. `secrets_ops_fail_on_expired` permite inspeccionar vencidos sin abortar; el fact de salida con sufijo `_expiry` contiene solo metadatos.
