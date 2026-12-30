# artifact_ops

Operaciones compartidas de artefactos. Destino: host administrado; nivel: rol compartido; dueño: equipo de plataforma. Usar `include_role` con `tasks_from` y las entradas de `meta/argument_specs.yml`.

`ref` debe ser `oci://registro/repositorio@sha256:<64 hex>` y coincidir con `digest`, que identifica el manifiesto OCI. `fetch` verifica la firma con `cosign verify --key` y descarga con `oras pull`, que verifica los descriptores de contenido. La plataforma debe proporcionar `artifact_ops_signing_key` como ruta absoluta a una clave pública confiable, instalar ambas herramientas y configurar el acceso de lectura al registro. El artefacto OCI debe contener exactamente un archivo. El directorio temporal privado se identifica por solicitud y `cleanup` lo elimina.

`snapshot` copia `artifact_ops_target.deploy_path` a su lado con sufijo `.gp-snapshot` y publica `__gp_snapshot`. El destino debe ser una ruta absoluta dedicada a la aplicación; requiere permisos de lectura y escritura. Una ejecución posterior reemplaza el snapshot anterior.

Decisión tomada: la firma se verifica siempre con `cosign` (Sigstore) y clave pública administrada por la plataforma, sobre la referencia inmutable por digest y antes de descargar; no se acepta una firma ausente o inválida ni una referencia por etiqueta. La imagen del entorno de ejecución se verifica con `tools/verify_ee_signature.py` (véase `tools/README.md`).
