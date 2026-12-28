# secrets_ops

Operaciones atómicas de lectura, escritura y rotación para el nodo de control. Nivel: herramienta liviana. Dueño: equipo de plataforma. Versión: 1.0.0.

`read` admite CyberArk CCP, OpenBao, HashiCorp Vault y variables de entorno; `write` admite los tres gestores remotos y `rotate` usa CyberArk PVWA y CPM. Las opciones y entradas están en `meta/argument_specs.yml`. KV v2 requiere `addr`, `mount`, `token_env`, `validate_certs`, `timeout` y opcionalmente `namespace`. CyberArk requiere opciones CCP para leer y opciones PVWA para escribir o rotar. Las credenciales se entregan mediante variables de entorno protegidas. `secrets_ops_fail_on_expired` permite inspeccionar vencidos sin abortar; el fact de salida con sufijo `_expiry` contiene solo metadatos.
