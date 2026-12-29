# Concurrencia y capacidad

[Golden Path v2](index.md) · [Versión HTML](concurrencia.html)

## Modelo de ejecución

Un único job template usa `allow_simultaneous: true`: varios jobs pueden ejecutarse al mismo tiempo si hay capacidad. Cada job utiliza el EE de plataforma y sus credenciales AAP ya resueltas. La lista de grupos prioriza contenedores y después VMs. Cuando ningún grupo elegible tiene capacidad, el planificador mantiene los jobs pendientes hasta que haya capacidad; esto no elimina errores de configuración, permisos o ejecución. Consultar [job templates](https://docs.ansible.com/projects/ansible/13/collections/awx/awx/job_template_module.html) y [grupos y respaldo](https://docs.ansible.com/projects/awx/en/24.6.1/administration/containers_instance_groups.html).

El dispatcher adquiere el lock después de descargar y validar la configuración. Para k8s, linux y api la clave es entorno/proyecto/familia. Para database usa `database_lock_key` del destino autorizado en el inventario, que puede coordinar proyectos que comparten una base. Un lock ocupado espera hasta 300 segundos y reintenta cada 5 segundos. Las operaciones anteriores a la adquisición pueden ejecutarse en paralelo. Los trabajos con claves distintas pueden seguir en paralelo, sujetos a capacidad y a las restricciones del destino.

## Garantías y límites actuales

El backend compartido `k8s_lease` usa el cliente oficial Python de Kubernetes en el controlador para realizar lecturas y escrituras condicionadas por `resourceVersion`; los conflictos 409 de Lease se reintentan. Usa `coordination.k8s.io/v1` y el namespace configurado. El Lease se llama `gp-lock-` más los primeros 40 caracteres del SHA-256 de la clave, y `holderIdentity` es `gp_request_id`. La identidad Kubernetes necesita permisos de lectura, creación y actualización de Leases y ConfigMaps en ese namespace. Se admite kubeconfig explícito o identidad in-cluster; el namespace debe existir.

Un ConfigMap `gp-request-` más el hash del ID reserva la solicitud mediante creación atómica antes de tomar el Lease o desplegar. Un conflicto 409 consulta el registro: una solicitud exitosa devuelve `duplicate_succeeded` y omite la familia; una reserva en curso devuelve `duplicate_running`, incluso antes de crear el Lease. Cada intento tiene una identidad propia; solo su propietario puede renovar o cerrar el Lease y el registro. Una solicitud fallida se reintenta mediante una actualización condicionada por `resourceVersion`. Para recuperar un proceso muerto, una reserva en curso debe superar el TTL y no tener un Lease vigente del mismo ID; la transición también está condicionada por `resourceVersion`. Durante la espera por el Lease se actualiza la reserva. Otros errores de API detienen la ejecución. El operador debe definir la retención de ConfigMaps. La idempotencia no revierte efectos externos parciales.

El renovador separado actualiza el lease cada tercio del TTL, comprueba la identidad del padre Ansible mediante PID y hora de inicio y termina al morir el padre o perder la propiedad. El cierre en `always` detiene el renovador y libera solo el lease propio. Si el proceso muere sin cierre, el lease vence. Una pérdida de conectividad prolongada puede dejar ejecutándose trabajo después del vencimiento: no existe fencing en los destinos, por lo que se necesita supervisión y un TTL adecuado.

`file_lease` es solo para laboratorio: depende de un directorio compartido con `flock`, no renueva y rechaza cualquier ID registrado, incluso tras fallo o éxito; no ofrece la idempotencia del backend Kubernetes. Su TTL debe exceder la duración del trabajo. `deploy_record_ops` publica ID, commit y estado mediante `set_stats`, sin almacenamiento persistente propio.

## Dimensionamiento y observabilidad

`max_concurrent_jobs` limita jobs y `max_forks` limita forks en cada instance group, incluidos container groups; cero significa sin límite. Los valores en `aap/container-group.yml` son ejemplos. El pod de ejemplo fija CPU y memoria solicitadas y máximas, namespace, service account y contexto no root. Sustituir el digest de ejemplo, preparar permisos y capacidad del clúster y validar el pod en el controlador. Una service account sin token automático requiere que cualquier acceso Kubernetes necesario se entregue mediante credenciales explícitas. El grupo de VMs necesita nodos asignados. Ver [módulo instance_group](https://docs.ansible.com/projects/ansible/13/collections/awx/awx/instance_group_module.html) y [capacidad de AWX](https://github.com/ansible/awx/blob/devel/docs/capacity.md).

Medir duración y tasa de llegada de jobs, tiempo y profundidad de cola, ocupación de grupos y forks, CPU/memoria solicitada y utilizada, pods pendientes o terminados por memoria, fallos de adquisición de lock y duración frente al TTL. Alertar por espera sostenida, saturación, fallos de programación o autenticación, ejecución cerca del TTL y registros de solicitudes anómalos. Ajustar límites con pruebas de carga y holgura para picos y recuperación.

## Job slicing opcional

`job_slice_count: 1` deja el slicing desactivado. AWX puede dividir inventarios Linux grandes en varios jobs, pero cada slice vuelve a ejecutar el play y su dispatcher: el lock y el registro de `gp_request_id`, los `run_once`, las tareas de controlador y la coordinación entre hosts no son seguros para asumir una única ejecución global. No activar slicing en este JT sin rediseñar y probar la coordinación, el identificador por slice, el cierre y las operaciones compartidas. Usarlo solo para trabajos independientes sin orquestación entre hosts, tras esas pruebas. Ver [job slicing de AWX](https://docs.ansible.com/projects/awx/en/24.6.1/userguide/job_slices.html).
