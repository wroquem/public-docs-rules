# lock_ops

Coordina solicitudes mediante `k8s_lease` compartido o `file_lease` local de laboratorio. Destino: controlador Ansible. Nivel: rol compartido de producción. Dueño: equipo de plataforma. Versión: 1.0.0.

Usar `include_role` con `tasks_from: acquire` o `release`; consultar `meta/argument_specs.yml`. El backend Kubernetes requiere `type: k8s_lease`, `namespace` y `ttl` entero de al menos 3 segundos; `kubeconfig` es opcional, y sin él se usa identidad in-cluster. Debe existir el namespace y la identidad necesita permisos get, create y update sobre Leases y ConfigMaps. Se usa el cliente oficial Python para controlar `resourceVersion` y renovar en segundo plano. La adquisición espera 300 segundos con intervalos de 5 segundos. El cierre recibe `lock_ops_status` y detiene la renovación.

Un éxito previo devuelve `duplicate_succeeded`; un intento concurrente devuelve error `duplicate_running`. Un intento fallido puede repetirse. El registro local de `file_lease` rechaza todas las repeticiones, incluso tras fallo; no coordina pods y no renueva. Para garantías, retención y límites, consultar `docs/ansible/golden-path-v2/concurrencia.md`.
