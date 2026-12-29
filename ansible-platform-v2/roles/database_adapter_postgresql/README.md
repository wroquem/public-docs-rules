# database_adapter_postgresql

Adaptador de Capa 2 para postgresql (relational). Recibe `gp_context`,
`database_config`, `database_target` y `gp_credentials`. Valida el motor y
delega a `db_migration_ops/migrate`. El destino aporta `command` y `history`;
la conexión combina sus datos con las credenciales. Acepta `migration.scripts`
o `migration.changelog` como script único. No hay rollback automático.

# Decisión abierta: convención de nombre *_adapter_* y checker actualizado
# Decisión abierta: herramienta de migración por motor
