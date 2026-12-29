# Catálogo de roles Golden Path v2

La arquitectura consta de tres capas: Capa 3 es el playbook de entrada; Capa 2 contiene estrategias y adaptadores; Capa 1 contiene operaciones reutilizables. El catálogo contiene 27 roles implementados (5 estrategias, 8 adaptadores y 14 operaciones).

## Capa 2: estrategias

- `strategy_gp_dispatcher`
- `strategy_gp_k8s`
- `strategy_gp_linux`
- `strategy_gp_api`
- `strategy_gp_database`

## Capa 2: adaptadores

- `linux_adapter_nodejs`
- `linux_adapter_python`
- `linux_adapter_websphere`
- `linux_adapter_weblogic`
- `database_adapter_oracle`
- `database_adapter_postgresql`
- `database_adapter_teradata`
- `database_adapter_mongodb`

## Capa 1: operaciones

- `inventory_guard_ops`
- `deploy_source_ops`
- `deploy_config_ops`
- `lock_ops`
- `deploy_record_ops`
- `artifact_ops`
- `credentials_ops`
- `healthcheck_ops`
- `k8s_ops`
- `linux_service_ops`
- `websphere_ops`
- `weblogic_ops`
- `api_gateway_ops`
- `db_migration_ops`


`vars/` solo admite tablas de despacho cerradas hacia roles existentes o constantes internas declaradas explícitamente en `ROLE_CONSTANTS` del checker. Las variables operativas, de entorno y de cliente vienen desde afuera y se declaran con `required: true` en `meta/argument_specs.yml`. Los adaptadores solo existen para Linux y base de datos; Kubernetes y API invocan roles atómicos directamente.
