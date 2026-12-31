# AAP como código

Un job template utiliza el entorno de ejecución de plataforma. El job template usa el inventario dev fijo; el survey solo acepta los seis campos comunes del contrato (gp_adapter es opcional y depende de la familia). Validar formato, autorización y revisión fija otra vez en el rol.

Las credenciales personalizadas reciben valores resueltos externamente, con acceso mínimo y rotación; nunca se registran sus valores. Estas definiciones son declarativas y deben adaptarse al mecanismo de provisión del controlador.

El inyector `extra_vars` entrega al job template `gp_credentials` con `git_token`, `deployment`, las referencias autorizadas por familia (`orders/k8s`, `orders/linux`, `orders/api`, `orders/database`) y las credenciales de servidores Java (`weblogic_username`, `weblogic_password`, `websphere_username`, `websphere_password`). También expone sus equivalentes `ANSIBLE_SECRET_*` como variables de entorno para herramientas externas. El tipo `Golden Path registro de eventos` inyecta `gp_record_credentials`, con permisos de escritura y lectura del prefijo del registro; solo la tarea de registro lo pasa al entorno de su cliente. El job template debe asociarlo junto al tipo de valores resueltos. Cada entorno productivo debe restringir el conjunto de campos a las referencias autorizadas para el track correspondiente.

El campo secreto de base de datos contiene un objeto JSON con las claves `username` y `password`. El adaptador pasa únicamente la credencial del destino al migrador. Los caracteres aceptados para BTEQ están descritos en el README del rol de migración; probar la inyección en el controlador antes de utilizarla.

Al actualizar una instalación existente se debe reaplicar el tipo de credencial de registro en el controlador y asociar la credencial al job template. Validar el flujo de inyección antes de habilitar despliegues.

## Capacidad y ejecución

`job-template-platform.yml` describe un único JT, con credenciales de AAP ya resueltas y survey sin variables libres. Los nombres de proyecto, inventario, credenciales y EE se vinculan al aprovisionar; las definiciones son ejemplos, no playbooks de aplicación. `container-group.yml` describe un grupo de contenedores y uno de VMs de respaldo; asignar instancias de ejecución reales al segundo. Reemplazar el digest de ejemplo por el digest firmado y usar el aprovisionamiento verificado descrito abajo; crear el namespace y la service account con permisos mínimos (el lock compartido usa `../rbac/lock.yml`) y configurar la credencial Kubernetes del container group. Los límites son ejemplos por grupo, no configuración global. Ver [concurrencia](../../docs/ansible/golden-path-v2/concurrencia.md).

El único EE incluye Ansible, las colecciones declaradas, cliente Python Kubernetes y jsonschema; copia Helm 3 para despliegue y rollback. Git y SSH deben estar disponibles en la imagen base para checkout y Linux. La API usa módulos HTTP de Ansible. La migración de bases invoca el migrador autorizado del inventario; el migrador de referencia es `roles/db_migration_ops/files/db_migrate.py`, que requiere `flyway` (Community) y `bteq` en la imagen base o en una extensión aprobada, tras revisar licencias y drivers; sin ellos database no está listo para producción. Validar también las licencias y procedencia de las imágenes base y Helm, y fijar sus digests en la construcción reproducible.

## Aprovisionamiento con firma obligatoria

Desde `ansible-platform-v2/`, sustituye en ambos archivos el digest de ejemplo por el mismo digest firmado. Configura la credencial del grupo y los permisos mínimos en el controlador. El único aprovisionamiento soportado del EE y del grupo usa una clave pública confiable, un token de alcance mínimo en `CONTROLLER_TOKEN` y el identificador numérico de la credencial del grupo:

```text
python tools/provision_ee.py --key /etc/golden-path/ee-signing.pub --controller https://controller.example.com --ee-name platform-ee --credential-id 1
```

El programa verifica la firma antes de cualquier solicitud al controlador y crea o actualiza ambos recursos con el digest comprobado. Después, asocia el EE y el grupo al job template y configura los recursos restantes. Una falla posterior puede dejar una aplicación parcial; corrige el problema y vuelve a ejecutar. La configuración del controlador debe restringir quién puede modificar estos recursos. Este repositorio no impide cambios por otras interfaces: la admisión obligatoria en el clúster y la validación con registro y clave reales quedan pendientes de infraestructura.
