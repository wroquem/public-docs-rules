# artifact_ops

Operaciones compartidas de artefactos. Destino: host administrado; nivel: rol compartido; dueño: equipo de plataforma. Usar `include_role` con `tasks_from` y las entradas de `meta/argument_specs.yml`.

`ref` debe ser `oci://registro/repositorio@sha256:<64 hex>` y coincidir con `digest`, que identifica el manifiesto OCI. `fetch` verifica la firma con `cosign verify --key` y descarga con `oras pull`, que verifica los descriptores de contenido. La plataforma debe proporcionar `artifact_ops_signing_key` como ruta absoluta a una clave pública confiable, instalar ambas herramientas y configurar el acceso de lectura al registro. El artefacto OCI debe contener exactamente un archivo. El directorio temporal privado se identifica por solicitud y `cleanup` lo elimina.

`snapshot` copia `artifact_ops_target.deploy_path` a su lado con sufijo `.gp-snapshot` y publica `__gp_snapshot`. El destino debe ser una ruta absoluta dedicada a la aplicación; requiere permisos de lectura y escritura. Una ejecución posterior reemplaza el snapshot anterior.

Decisión abierta: política de firmas OCI. Se recomienda exigir verificación con clave pública administrada por plataforma y referencias inmutables por digest; no se acepta una firma ausente o inválida. Los ejemplos que usan etiquetas requieren actualizarse antes de ejecutar.
