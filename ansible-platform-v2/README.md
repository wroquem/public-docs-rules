# Golden Path v2

El catálogo contiene los 27 roles implementados: cinco estrategias, ocho adaptadores y catorce operaciones. El diseño separa la interfaz (capa 3), las estrategias y adaptadores (capa 2), y las operaciones atómicas (capa 1). La integración y los prerrequisitos de cada destino deben validarse antes de usar la plataforma.

## Estado de las decisiones tomadas

- **Firma OCI:** se exige `cosign` con clave pública administrada por plataforma y referencia inmutable por digest; la verificación previa de las imágenes de ejecución sigue pendiente. Véase `roles/artifact_ops/README.md`. Los ejemplos usan referencias inmutables; la clave pública de confianza se configura como restricción de plataforma.
- **Locks:** el backend compartido `k8s_lease` coordina múltiples controladores y renueva el lease; `file_lease` queda para laboratorio y no renueva.
- **Registro:** la entrega de eventos a un registro central append-only compatible con S3 está pendiente de implementación y pruebas.
- **Migraciones:** Flyway Community para Oracle, PostgreSQL y MongoDB y BTEQ con tabla propia de versión y checksum para Teradata, mediante el migrador de referencia `roles/db_migration_ops/files/db_migrate.py`; probado con ejecutables falsos, falta validar cada motor real.
- **Adaptadores:** solo Linux y base de datos usan `*_adapter_*`; Kubernetes y API llaman directamente a operaciones atómicas.
- **AAP y entornos de ejecución:** se usan credenciales personalizadas, un job template y un entorno de plataforma.

La v2 dispone únicamente del inventario `dev`.

El navegador y el container group usan el mismo digest de ejemplo del entorno de ejecución. Sustituirlo por el digest verificado antes de usarlo.
