# AAP como código

Un job template utiliza el entorno de ejecución de plataforma. La IDP selecciona un inventario autorizado por ambiente; el survey solo acepta los seis campos comunes del contrato (gp_adapter es opcional y depende de la familia). Validar formato, autorización y revisión fija otra vez en el rol.

Las credenciales personalizadas reciben valores resueltos externamente, con acceso mínimo y rotación; nunca se registran sus valores. Estas definiciones son declarativas y deben adaptarse al mecanismo de provisión del controlador.

El inyector `extra_vars` entrega al job template `gp_credentials` con `git_token`, `deployment`, las referencias autorizadas por familia (`orders/k8s`, `orders/linux`, `orders/api`, `orders/database`) y las credenciales de servidores Java (`weblogic_username`, `weblogic_password`, `websphere_username`, `websphere_password`). También expone sus equivalentes `ANSIBLE_SECRET_*` como variables de entorno para herramientas externas. Cada entorno productivo debe restringir el conjunto de campos a las referencias autorizadas para el track correspondiente.

## Capacidad y ejecución

`job-template-platform.yml` describe un único JT, con credenciales de AAP ya resueltas y survey sin variables libres. Los nombres de proyecto, inventario, credenciales y EE se vinculan al aprovisionar; las definiciones son ejemplos, no playbooks de aplicación. `container-group.yml` describe un grupo de contenedores y uno de VMs de respaldo; asignar instancias de ejecución reales al segundo. Reemplazar el digest de ejemplo antes de aplicar, crear el namespace y la service account con permisos mínimos y configurar la credencial Kubernetes del container group. Los límites son ejemplos por grupo, no configuración global. Ver [concurrencia](../../docs/ansible/golden-path-v2/concurrencia.md).

El único EE incluye Ansible, las colecciones declaradas, cliente Python Kubernetes y jsonschema; copia Helm 3 para despliegue y rollback. Git y SSH deben estar disponibles en la imagen base para checkout y Linux. La API usa módulos HTTP de Ansible. La migración de bases invoca un ejecutable adaptador externo suministrado por el operador: no se incluyen clientes, drivers ni herramientas de migración propietarios. Seleccionar, instalar y probar los necesarios para cada motor en la imagen base o una extensión aprobada, tras revisar licencias; sin ellos database no está listo para producción. Validar también las licencias y procedencia de las imágenes base y Helm, y fijar sus digests en la construcción reproducible.
