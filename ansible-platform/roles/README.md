# Roles

Los playbooks llaman a un único rol estratégico. `strategy_deploy_k8s` coordina el despliegue y `strategy_secrets_lifecycle` coordina el ciclo de vida de secretos. Ambos dependen de `inventory_guard_ops`, que valida el inventario antes de resolver credenciales. Los roles atómicos conservan sus capacidades independientes.
