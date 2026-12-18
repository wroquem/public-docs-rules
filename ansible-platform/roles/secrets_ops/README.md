# secrets_ops

Lee y escribe secretos mediante adaptadores sin mostrar sus valores. El Golden Path utiliza CyberArk CCP; configure las opciones y rutas del gestor desde el entorno.

Los entry points `read` y `write`, sus argumentos y los gestores admitidos se describen en `meta/argument_specs.yml`. `read` recibe una lista de respaldos explícita y publica el fact indicado por `secrets_ops_fact` y el origen de cada secreto. `write` publica `secrets_ops_write_result` sin valores.

CyberArk CCP requiere AppID y admite mTLS. Las credenciales deben proporcionarse mediante el entorno de ejecución.
