# AAP como código

Los dos job templates separan las dependencias de plataforma y Windows. La IDP selecciona un inventario autorizado por ambiente; el survey solo acepta los cinco campos del contrato. Validar formato, autorización y revisión fija otra vez en el rol.

El workflow es una entrada opcional propuesta: sus nodos requieren implementación de omisión segura para familias ajenas y pruebas de propagación del inventario y de fallos antes de usarse. Las credenciales personalizadas reciben valores resueltos externamente, con acceso mínimo y rotación; nunca se registran sus valores. Estas definiciones son declarativas y deben adaptarse al mecanismo de provisión del controlador.

El inyector `extra_vars` entrega al job template `gp_credentials` con `git_token`, `deployment`, las referencias autorizadas por familia (`orders/k8s`, `orders/linux`, `orders/windows`, `orders/api`, `orders/database`) y las credenciales de servidores Java (`weblogic_username`, `weblogic_password`, `websphere_username`, `websphere_password`). También expone sus equivalentes `ANSIBLE_SECRET_*` como variables de entorno para herramientas externas. Cada entorno productivo debe restringir el conjunto de campos a las referencias autorizadas para el track correspondiente.
