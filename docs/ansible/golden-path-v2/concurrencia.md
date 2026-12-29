# Concurrencia y capacidad

[Golden Path v2](index.md) · [Versión HTML](concurrencia.html)

## Modelo de ejecución

Un único job template usa `allow_simultaneous: true`: varios jobs pueden ejecutarse al mismo tiempo si hay capacidad. Cada job utiliza el EE de plataforma y sus credenciales AAP ya resueltas. La lista de grupos prioriza contenedores y después VMs. Cuando ningún grupo elegible tiene capacidad, el planificador mantiene los jobs pendientes hasta que haya capacidad; esto no elimina errores de configuración, permisos o ejecución. Consultar [job templates](https://docs.ansible.com/projects/ansible/13/collections/awx/awx/job_template_module.html) y [grupos y respaldo](https://docs.ansible.com/projects/awx/en/24.6.1/administration/containers_instance_groups.html).

El dispatcher adquiere el lock después de descargar y validar la configuración. Para k8s, linux y api la clave es entorno/proyecto/familia. Para database usa `database_lock_key` del destino autorizado en el inventario, que puede coordinar proyectos que comparten una base. Un lock ocupado hace fallar la adquisición: no espera en cola. Las operaciones anteriores a la adquisición pueden ejecutarse en paralelo. Los trabajos con claves distintas pueden seguir en paralelo, sujetos a capacidad y a las restricciones del destino.

## Garantías y límites actuales

El único backend implementado es `file_lease`: usa archivos en la ruta absoluta configurada y `flock` sobre un archivo guardián. La coordinación y el registro de IDs solo alcanzan procesos que comparten ese directorio y una implementación de sistema de archivos con bloqueo atómico compatible. Los sistemas de archivos aislados o efímeros de contenedores distintos no coordinan entre sí; el grupo de VMs tampoco comparte automáticamente ese estado. Por tanto esta propuesta de concurrencia no garantiza exclusión ni deduplicación entre contenedores o nodos. Antes de habilitarla para destinos compartidos se necesita un backend compartido probado con adquisición atómica, persistencia y protección frente a procesos vencidos; no existe uno implementado aquí.

La adquisición guarda `gp_request_id` en un registro persistente local, independiente de la clave, y rechaza cualquier repetición mientras sobreviva ese registro, incluso si el intento anterior falló después de adquirir el lock. No devuelve el resultado previo ni garantiza idempotencia de los efectos externos. Si el lock está ocupado, el ID aún no se registra. La retención y recuperación del registro son responsabilidad del operador.

El lease vence tras el TTL configurado (3600 segundos por defecto) y no se renueva. Otro proceso puede adquirirlo después del vencimiento aunque el primero siga ejecutándose; no hay fencing. La liberación comprueba el propietario, y el cierre intenta publicar resultado, liberar y limpiar de forma independiente. Una cancelación forzada puede impedir el cierre; el lease vencido se retira en la siguiente adquisición, no mediante un reconciliador. `deploy_record_ops` publica ID, commit y estado con `set_stats`, sin almacenamiento persistente propio.

## Dimensionamiento y observabilidad

`max_concurrent_jobs` limita jobs y `max_forks` limita forks en cada instance group, incluidos container groups; cero significa sin límite. Los valores en `aap/container-group.yml` son ejemplos. El pod de ejemplo fija CPU y memoria solicitadas y máximas, namespace, service account y contexto no root. Sustituir el digest de ejemplo, preparar permisos y capacidad del clúster y validar el pod en el controlador. Una service account sin token automático requiere que cualquier acceso Kubernetes necesario se entregue mediante credenciales explícitas. El grupo de VMs necesita nodos asignados. Ver [módulo instance_group](https://docs.ansible.com/projects/ansible/13/collections/awx/awx/instance_group_module.html) y [capacidad de AWX](https://github.com/ansible/awx/blob/devel/docs/capacity.md).

Medir duración y tasa de llegada de jobs, tiempo y profundidad de cola, ocupación de grupos y forks, CPU/memoria solicitada y utilizada, pods pendientes o terminados por memoria, fallos de adquisición de lock y duración frente al TTL. Alertar por espera sostenida, saturación, fallos de programación o autenticación, ejecución cerca del TTL y registros de solicitudes anómalos. Ajustar límites con pruebas de carga y holgura para picos y recuperación.

## Job slicing opcional

`job_slice_count: 1` deja el slicing desactivado. AWX puede dividir inventarios Linux grandes en varios jobs, pero cada slice vuelve a ejecutar el play y su dispatcher: el lock y el registro de `gp_request_id`, los `run_once`, las tareas de controlador y la coordinación entre hosts no son seguros para asumir una única ejecución global. No activar slicing en este JT sin rediseñar y probar la coordinación, el identificador por slice, el cierre y las operaciones compartidas. Usarlo solo para trabajos independientes sin orquestación entre hosts, tras esas pruebas. Ver [job slicing de AWX](https://docs.ansible.com/projects/awx/en/24.6.1/userguide/job_slices.html).
