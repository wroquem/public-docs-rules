# linux_service_ops

Despliega y restaura servicios Linux. Destino: host administrado; nivel: rol compartido; dueño: equipo de plataforma. Invocar `deploy` o `rollback` mediante `include_role`; entradas en `meta/argument_specs.yml`.

El destino requiere `deploy_path` absoluto y permisos para archivos y systemd. Node.js admite tarball y PM2 o systemd; Python instala el wheel en un venv y usa gunicorn/systemd. El wheel debe incluir gunicorn entre sus dependencias. Las herramientas de ejecución deben estar instaladas. `env` se guarda con permisos 0600; para PM2 se pasa al proceso. `secret_refs` no se resuelve aquí: la plataforma debe inyectar los valores autorizados en `env`. El rollback restaura la copia de `artifact_ops/snapshot` y reinicia el servicio.
