# windows_adapter_service

Adaptador de Capa 2. Recibe `gp_context`, `windows_config`, `windows_target`
y `gp_credentials`. Valida el ZIP y el destino, invoca `artifact_ops/fetch`
y delega el despliegue y rollback a `windows_service_ops`. El fetch debe proporcionar
`__gp_artifact.path`; el rollback utiliza `__gp_snapshot.path`. La estrategia
decide cuándo restaurar. Las credenciales no se registran.

# Decisión abierta: convención de nombre *_adapter_* y checker actualizado
