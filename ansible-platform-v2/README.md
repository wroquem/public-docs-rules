# Golden Path v2

El catálogo contiene los 34 roles implementados: seis estrategias, doce adaptadores y dieciséis operaciones. El diseño separa la interfaz (capa 3), las estrategias y adaptadores (capa 2), y las operaciones atómicas (capa 1). La integración y los prerrequisitos de cada destino deben validarse antes de usar la plataforma.

## Decisiones abiertas implementadas

- **Firma OCI:** se exige `cosign` con clave pública administrada por plataforma y referencia inmutable por digest; se recomienda mantener esta política y verificar también las imágenes de ejecución. Véase `roles/artifact_ops/README.md`. Los ejemplos con etiquetas requieren adaptación.
- **Locks:** el backend implementado usa leases en archivos; se recomienda un backend distribuido con adquisición atómica y renovación para múltiples controladores.
- **Registro:** el backend actual es local; se recomienda almacenamiento persistente compartido y reconciliación de ejecuciones interrumpidas.
- **Migraciones:** se delegan a un adaptador específico del motor; se recomienda probar su historial, concurrencia y recuperación antes de producción.
- **Adaptadores:** se usa la convención `*_adapter_*`, comprobada por el despachador.
- **AAP y entornos de ejecución:** se contemplan credenciales personalizadas y dos entornos; se recomienda separar plataforma y Windows.
