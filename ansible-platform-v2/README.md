# Golden Path v2

El catálogo contiene los 27 roles implementados: cinco estrategias, ocho adaptadores y catorce operaciones. El diseño separa la interfaz (capa 3), las estrategias y adaptadores (capa 2), y las operaciones atómicas (capa 1). La integración y los prerrequisitos de cada destino deben validarse antes de usar la plataforma.

## Estado de las decisiones tomadas

- **Firma OCI:** `artifact_ops` verifica la firma del artefacto antes de descargarlo. `tools/verify_ee_signature.py` permite verificar el digest del entorno de ejecución, pero su uso no se impone en AAP ni impide ejecutar el navegador directamente. Faltan una política obligatoria para el clúster y la validación contra el registro y la clave reales.
- **Locks:** el backend compartido `k8s_lease` coordina múltiples controladores y renueva el lease; `file_lease` queda para laboratorio y no renueva. El inventario dev usa `k8s_lease` y `rbac/lock.yml` ejemplifica los permisos mínimos; no se verificó contra un clúster real.
- **Registro:** `deploy_record_ops` anexa los eventos de inicio y fin del job de AAP a un bucket compatible con S3 sin sobrescribir ni borrar (`If-None-Match`), con llaves de una credencial de AAP propia; la retención e inmutabilidad se imponen en el bucket y la integración real está por validar.
- **Migraciones:** Flyway Community para Oracle, PostgreSQL y MongoDB y BTEQ con tabla propia de versión y checksum para Teradata, mediante el migrador de referencia `roles/db_migration_ops/files/db_migrate.py`; probado con ejecutables falsos, falta validar cada motor real.
- **Adaptadores:** solo Linux y base de datos usan `*_adapter_*`; Kubernetes y API llaman directamente a operaciones atómicas.
- **AAP y entornos de ejecución:** se usan credenciales personalizadas, un job template y un entorno de plataforma.

La v2 dispone únicamente del inventario `dev`.

Los [ejemplos de ejecución](examples/README.md) explican, para cada familia y adaptador, el comando con `ansible-navigator`, su equivalente `ansible-playbook` dentro del EE y el lanzamiento en AAP.

El navegador y el container group usan el mismo digest de ejemplo del entorno de ejecución. Sustituirlo por el digest verificado antes de usarlo; el verificador rechaza el digest de ejemplo.
