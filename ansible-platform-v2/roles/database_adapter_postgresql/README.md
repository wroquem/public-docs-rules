# database_adapter_postgresql

Adaptador de Capa 2 para postgresql (relational). Recibe `gp_context`,
`database_config`, `database_target` y `gp_credentials`. Valida el motor y
delega a `db_migration_ops/migrate`. El destino aporta `command`, `history`, `endpoint` y, cuando aplica, `port` y `database`; de las credenciales solo se entrega la referencia `credential_ref` del destino. Exige `migration.scripts` versionados (Flyway Community). No hay rollback automático.
