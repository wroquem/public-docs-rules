# Golden Path v2

El catálogo contiene los 27 roles implementados: cinco estrategias, ocho adaptadores y catorce operaciones. El diseño separa la interfaz (capa 3), las estrategias y adaptadores (capa 2), y las operaciones atómicas (capa 1). La integración y los prerrequisitos de cada destino deben validarse antes de usar la plataforma.

## Decisiones abiertas implementadas

- **Firma OCI:** se exige `cosign` con clave pública administrada por plataforma y referencia inmutable por digest; se recomienda mantener esta política y verificar también las imágenes de ejecución. Véase `roles/artifact_ops/README.md`. Los ejemplos usan referencias inmutables; la clave pública de confianza se configura como restricción de plataforma.
- **Locks:** el backend implementado usa leases en archivos; se recomienda un backend distribuido con adquisición atómica y renovación para múltiples controladores.
- **Registro:** el backend actual es local; se recomienda almacenamiento persistente compartido y reconciliación de ejecuciones interrumpidas.
- **Migraciones:** se delegan a un adaptador específico del motor; se recomienda probar su historial, concurrencia y recuperación antes de producción.
- **Adaptadores:** solo Linux y base de datos usan `*_adapter_*`; Kubernetes y API llaman directamente a operaciones atómicas.
- **AAP y entornos de ejecución:** se usan credenciales personalizadas, un job template y un entorno de plataforma.

La v2 dispone únicamente del inventario `dev`.

El navegador y el container group usan el mismo digest de ejemplo del entorno de ejecución. Sustituirlo por el digest verificado antes de usarlo.
