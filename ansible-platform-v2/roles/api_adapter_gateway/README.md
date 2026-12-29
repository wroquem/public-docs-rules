# api_adapter_gateway

Adaptador de Capa 2 para gateway. Recibe `gp_context`,
`api_config`, `api_target` y `gp_credentials` de la estrategia de familia.
El punto de entrada `main` despliega y `rollback` restaura `__gp_snapshot`;
la estrategia de familia decide cuándo ejecutar la recuperación.
Las credenciales se entregan ya resueltas y no se registran.

# Decisión abierta: convención de nombre *_adapter_* y checker actualizado
