# Catálogo de roles Golden Path v2

La arquitectura consta de tres capas: Capa 3 es el playbook de entrada; Capa 2 contiene estrategias y adaptadores; Capa 1 contiene operaciones reutilizables. El catálogo contiene 34 roles implementados (6 estrategias, 12 adaptadores y 16 operaciones).

## Capa 2: estrategias

- `strategy_golden_path`
- `strategy_gp_k8s`
- `strategy_gp_linux`
- `strategy_gp_windows`
- `strategy_gp_api`
- `strategy_gp_database`

## Capa 2: adaptadores

- `k8s_adapter_helm`
- `linux_adapter_nodejs`
- `linux_adapter_python`
- `linux_adapter_websphere`
- `linux_adapter_weblogic`
- `windows_adapter_iis`
- `windows_adapter_service`
- `api_adapter_gateway`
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
- `iis_ops`
- `windows_service_ops`
- `api_gateway_ops`
- `db_migration_ops`

