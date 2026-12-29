# k8s_adapter_helm

Adaptador de Capa 2 para helm. Recibe `gp_context`,
`k8s_config`, `k8s_target` y `gp_credentials` de la estrategia de familia.
El punto de entrada `main` despliega y `rollback` restaura `__gp_snapshot`;
la estrategia de familia decide cuándo ejecutar la recuperación.
Las credenciales se entregan ya resueltas y no se registran.

# Decisión abierta: convención de nombre *_adapter_* y checker actualizado
