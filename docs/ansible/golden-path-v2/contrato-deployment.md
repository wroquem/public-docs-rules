# Contrato de despliegue del proyecto

El proyecto conserva exactamente dos archivos de configuración bajo `.deploy/`: el índice fijo `.deploy/golden-path.yaml` y el archivo nativo de su familia. El job template recibe proyecto, ref, familia, adaptador cuando corresponde, entorno e ID de solicitud; las credenciales se resuelven externamente. Los valores de implementación proceden del archivo nativo y el inventario conserva el catálogo de destinos autorizados.

`apiVersion` es la única versión del contrato. Actualmente el esquema y el cargador solo aceptan `goldenpath.example.com/v2alpha1`; no hay negociación ni conversión implementadas. Como política de mantenimiento, un cambio incompatible requiere una nueva `apiVersion`. Durante la transición, el esquema y el cargador deben admitir explícitamente tanto la versión anterior como la nueva; la anterior solo se retira en un cambio incompatible posterior. Esta política describe trabajo futuro, no soporte ya implementado.

El índice debe coincidir con proyecto, familia y adaptador de la solicitud. OpenAPI, changelogs y scripts de migración son recursos referenciados, no archivos de configuración adicionales. Sus rutas permanecen dentro de `.deploy/` y se rechazan enlaces simbólicos. Los esquemas JSON son la fuente de verdad.

## Índice común: golden-path.yaml

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `apiVersion` | string | Obligatorio | Solo goldenpath.example.com/v2alpha1 | Identifica la versión del contrato |
| `kind` | string | Obligatorio | Solo GoldenPathDeployment | Identifica el tipo de documento |
| `metadata` | object | Obligatorio | Objeto con los campos indicados | Agrupa la identidad del proyecto |
| `metadata.name` | string | Obligatorio | Expresión: `^[a-z0-9][a-z0-9-]*$`; longitud máxima 100 | Identifica el proyecto y coincide con la solicitud |
| `spec` | object | Obligatorio | Objeto con los campos indicados | Selecciona la familia y su adaptador |
| `spec.family` | string | Obligatorio | Uno de: k8s, linux, api, database | Selecciona la familia solicitada |
| `spec.adapter` | string | Obligatorio para linux y database; prohibido para k8s y api | Linux: nodejs, python, websphere o weblogic; database: oracle, postgresql, teradata o mongodb | Selecciona el adaptador solicitado |

## api — api.yaml

[Plantilla api](../../../ansible-platform-v2/vars/api.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `api` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración de publicación en el gateway |
| `api.definition` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Identifica el recurso OpenAPI dentro de .deploy/ |
| `api.route` | string | Obligatorio | Expresión: `^/`; longitud máxima 512 | Indica la ruta publicada en el gateway |
| `api.policy` | string | Obligatorio | longitud mínima 1; longitud máxima 512 | Selecciona la política del gateway |
| `api.rate_limit` | integer | Obligatorio | mínimo 1 | Fija el límite de solicitudes del gateway |
| `api.authentication` | string | Obligatorio | Uno de: none, jwt, api_key | Selecciona el método de autenticación del gateway |
| `target_ref` | string | Opcional | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Selecciona un destino autorizado del inventario |
| `healthcheck` | object | Obligatorio | Objeto con los campos indicados | Configura la comprobación de salud del gateway |
| `healthcheck.url` | string | Obligatorio | Formato: uri | Indica la URL de salud del gateway |
| `healthcheck.status_codes` | array | Obligatorio | mínimo de elementos 1; elementos: mínimo 100; máximo 599 | Enumera los códigos HTTP considerados saludables |
| `healthcheck.timeout` | integer | Obligatorio | mínimo 1 | Limita en segundos la espera de salud |

## database / mongodb — database.yaml

[Plantilla database-mongodb](../../../ansible-platform-v2/vars/database-mongodb.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `database_type` | string | Obligatorio | Solo nonrelational | Clasifica el motor como relacional o no relacional |
| `engine` | string | Obligatorio | Solo mongodb | Selecciona el motor de base de datos |
| `migration` | object | Obligatorio | Objeto con los campos indicados | Agrupa los recursos y la herramienta de migración |
| `migration.tool` | string | Obligatorio | Solo native | Selecciona la herramienta de migración |
| `migration.scripts` | array | Obligatorio | mínimo de elementos 1; elementos únicos; elementos: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Enumera los scripts dentro de .deploy/ |
| `target_ref` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Selecciona un destino autorizado del inventario |
| `rollback_policy` | string | Obligatorio | Solo manual | Define la política de reversión de migraciones |
| `execution` | object | Obligatorio | Objeto con los campos indicados | Agrupa los parámetros de ejecución de migraciones |
| `execution.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de migración |
| `execution.history` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_]+$` | Identifica el historial de migraciones |

## database / oracle — database.yaml

[Plantilla database-oracle](../../../ansible-platform-v2/vars/database-oracle.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `database_type` | string | Obligatorio | Solo relational | Clasifica el motor como relacional o no relacional |
| `engine` | string | Obligatorio | Solo oracle | Selecciona el motor de base de datos |
| `migration` | object | Obligatorio | Objeto con los campos indicados | Agrupa los recursos y la herramienta de migración |
| `migration.tool` | string | Obligatorio | Solo liquibase | Selecciona la herramienta de migración |
| `migration.changelog` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Identifica el changelog dentro de .deploy/ |
| `migration.contexts` | array | Opcional | elementos únicos; elementos: longitud mínima 1; longitud máxima 512 | Selecciona los contextos del changelog |
| `target_ref` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Selecciona un destino autorizado del inventario |
| `rollback_policy` | string | Obligatorio | Solo manual | Define la política de reversión de migraciones |
| `execution` | object | Obligatorio | Objeto con los campos indicados | Agrupa los parámetros de ejecución de migraciones |
| `execution.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de migración |
| `execution.history` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_]+$` | Identifica el historial de migraciones |

## database / postgresql — database.yaml

[Plantilla database-postgresql](../../../ansible-platform-v2/vars/database-postgresql.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `database_type` | string | Obligatorio | Solo relational | Clasifica el motor como relacional o no relacional |
| `engine` | string | Obligatorio | Solo postgresql | Selecciona el motor de base de datos |
| `migration` | object | Obligatorio | Objeto con los campos indicados | Agrupa los recursos y la herramienta de migración |
| `migration.tool` | string | Obligatorio | Solo liquibase | Selecciona la herramienta de migración |
| `migration.changelog` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Identifica el changelog dentro de .deploy/ |
| `migration.contexts` | array | Opcional | elementos únicos; elementos: longitud mínima 1; longitud máxima 512 | Selecciona los contextos del changelog |
| `target_ref` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Selecciona un destino autorizado del inventario |
| `rollback_policy` | string | Obligatorio | Solo manual | Define la política de reversión de migraciones |
| `execution` | object | Obligatorio | Objeto con los campos indicados | Agrupa los parámetros de ejecución de migraciones |
| `execution.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de migración |
| `execution.history` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_]+$` | Identifica el historial de migraciones |

## database / teradata — database.yaml

[Plantilla database-teradata](../../../ansible-platform-v2/vars/database-teradata.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `database_type` | string | Obligatorio | Solo relational | Clasifica el motor como relacional o no relacional |
| `engine` | string | Obligatorio | Solo teradata | Selecciona el motor de base de datos |
| `migration` | object | Obligatorio | Objeto con los campos indicados | Agrupa los recursos y la herramienta de migración |
| `migration.tool` | string | Obligatorio | Solo bteq | Selecciona la herramienta de migración |
| `migration.scripts` | array | Obligatorio | mínimo de elementos 1; elementos únicos; elementos: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Enumera los scripts dentro de .deploy/ |
| `target_ref` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Selecciona un destino autorizado del inventario |
| `rollback_policy` | string | Obligatorio | Solo manual | Define la política de reversión de migraciones |
| `execution` | object | Obligatorio | Objeto con los campos indicados | Agrupa los parámetros de ejecución de migraciones |
| `execution.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de migración |
| `execution.history` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_]+$` | Identifica el historial de migraciones |

## k8s — values.yaml

[Plantilla k8s](../../../ansible-platform-v2/vars/k8s.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `replicaCount` | integer | Obligatorio | mínimo 1 | Fija el número de réplicas |
| `image` | object | Obligatorio | Objeto con los campos indicados | Identifica la imagen del contenedor |
| `image.repository` | string | Obligatorio | longitud mínima 1; longitud máxima 512 | Indica el repositorio de la imagen |
| `image.digest` | string | Obligatorio | Expresión: `^sha256:[a-f0-9]{64}$` | Fija el digest inmutable de la imagen |
| `service` | object | Obligatorio | Objeto con los campos indicados | Configura el servicio de Kubernetes |
| `service.port` | integer | Obligatorio | mínimo 1; máximo 65535 | Indica el puerto del servicio |
| `route` | object | Opcional | Objeto con los campos indicados; solo OpenShift; TLS siempre activo | Publica el servicio con una Route de OpenShift |
| `route.enabled` | boolean | Obligatorio | true o false | Activa la creación de la Route |
| `route.host` | string | Opcional | Expresión: `^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?)*$`; longitud mínima 1; longitud máxima 253 | Nombre de host de la Route; si falta, OpenShift asigna uno |
| `route.termination` | string | Opcional | Uno de: edge, passthrough | Modo de terminación TLS; por defecto edge |
| `secretRefs` | object | Obligatorio | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: Expresión: `^[A-Za-z0-9](?:[A-Za-z0-9_/-]|\.[A-Za-z0-9_/-])*\.?$`; longitud mínima 1; longitud máxima 512 | Asocia variables con referencias a secretos externos |

## linux / nodejs — linux.yaml

[Plantilla linux-nodejs](../../../ansible-platform-v2/vars/linux-nodejs.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `common` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración compartida de Linux |
| `common.artifact` | object | Obligatorio | Objeto con los campos indicados | Identifica el artefacto a desplegar |
| `common.artifact.type` | string | Obligatorio | Uno de: tgz | Indica el formato del artefacto |
| `common.artifact.ref` | string | Obligatorio | Expresión: `^oci://[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$`; longitud mínima 1; longitud máxima 512 | Identifica el artefacto OCI por digest |
| `common.artifact.digest` | string | Obligatorio | Expresión: `^sha256:[a-f0-9]{64}$` | Verifica el contenido del artefacto |
| `common.target_ref` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Selecciona un destino autorizado del inventario |
| `common.service` | object | Obligatorio | Objeto con los campos indicados | Agrupa la identidad de ejecución del servicio |
| `common.service.name` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el servicio que se administra |
| `common.service.user` | string | Obligatorio | Expresión: `^[a-z_][a-z0-9_-]*$` | Indica el usuario de ejecución del servicio |
| `common.ports` | object | Obligatorio | Objeto con los campos indicados | Agrupa los puertos del servicio |
| `common.ports.application` | integer | Obligatorio | mínimo 1; máximo 65535 | Indica el puerto de la aplicación |
| `common.healthcheck` | object | Obligatorio | Objeto con los campos indicados | Configura la comprobación de salud del servicio |
| `common.healthcheck.url` | string | Obligatorio | Formato: uri | Indica la URL de la comprobación de salud |
| `common.healthcheck.status_codes` | array | Obligatorio | mínimo de elementos 1; elementos: mínimo 100; máximo 599 | Enumera los códigos HTTP considerados saludables |
| `common.healthcheck.timeout` | integer | Obligatorio | mínimo 1 | Limita en segundos la espera de salud |
| `common.paths` | object | Obligatorio | Objeto con los campos indicados | Agrupa las rutas del despliegue |
| `common.paths.deploy` | string | Obligatorio | Expresión: `^/opt/[a-zA-Z0-9_/-]+$` | Indica el directorio de instalación |
| `nodejs` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración del adaptador nodejs |
| `nodejs.runtime` | object | Obligatorio | Objeto con los campos indicados | Configura el runtime del adaptador |
| `nodejs.runtime.process_manager` | string | Obligatorio | Uno de: pm2, systemd | Selecciona el gestor de procesos |
| `nodejs.runtime.entrypoint` | string | Obligatorio | Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Indica el punto de entrada de la aplicación |
| `nodejs.env` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: longitud máxima 4096 | Define variables de entorno no secretas |
| `nodejs.secret_refs` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Asocia variables con referencias a secretos externos |

## linux / python — linux.yaml

[Plantilla linux-python](../../../ansible-platform-v2/vars/linux-python.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `common` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración compartida de Linux |
| `common.artifact` | object | Obligatorio | Objeto con los campos indicados | Identifica el artefacto a desplegar |
| `common.artifact.type` | string | Obligatorio | Uno de: wheel | Indica el formato del artefacto |
| `common.artifact.ref` | string | Obligatorio | Expresión: `^oci://[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$`; longitud mínima 1; longitud máxima 512 | Identifica el artefacto OCI por digest |
| `common.artifact.digest` | string | Obligatorio | Expresión: `^sha256:[a-f0-9]{64}$` | Verifica el contenido del artefacto |
| `common.target_ref` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Selecciona un destino autorizado del inventario |
| `common.service` | object | Obligatorio | Objeto con los campos indicados | Agrupa la identidad de ejecución del servicio |
| `common.service.name` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el servicio que se administra |
| `common.service.user` | string | Obligatorio | Expresión: `^[a-z_][a-z0-9_-]*$` | Indica el usuario de ejecución del servicio |
| `common.ports` | object | Obligatorio | Objeto con los campos indicados | Agrupa los puertos del servicio |
| `common.ports.application` | integer | Obligatorio | mínimo 1; máximo 65535 | Indica el puerto de la aplicación |
| `common.healthcheck` | object | Obligatorio | Objeto con los campos indicados | Configura la comprobación de salud del servicio |
| `common.healthcheck.url` | string | Obligatorio | Formato: uri | Indica la URL de la comprobación de salud |
| `common.healthcheck.status_codes` | array | Obligatorio | mínimo de elementos 1; elementos: mínimo 100; máximo 599 | Enumera los códigos HTTP considerados saludables |
| `common.healthcheck.timeout` | integer | Obligatorio | mínimo 1 | Limita en segundos la espera de salud |
| `common.paths` | object | Obligatorio | Objeto con los campos indicados | Agrupa las rutas del despliegue |
| `common.paths.deploy` | string | Obligatorio | Expresión: `^/opt/[a-zA-Z0-9_/-]+$` | Indica el directorio de instalación |
| `python` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración del adaptador python |
| `python.runtime` | object | Obligatorio | Objeto con los campos indicados | Configura el runtime del adaptador |
| `python.runtime.server` | string | Obligatorio | longitud mínima 1; longitud máxima 512 | Selecciona el servidor de aplicaciones |
| `python.runtime.entrypoint` | string | Obligatorio | longitud mínima 1; longitud máxima 512 | Indica el punto de entrada de la aplicación |
| `python.env` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: longitud máxima 4096 | Define variables de entorno no secretas |
| `python.secret_refs` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Asocia variables con referencias a secretos externos |

## linux / weblogic — linux.yaml

[Plantilla linux-weblogic](../../../ansible-platform-v2/vars/linux-weblogic.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `common` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración compartida de Linux |
| `common.artifact` | object | Obligatorio | Objeto con los campos indicados | Identifica el artefacto a desplegar |
| `common.artifact.type` | string | Obligatorio | Uno de: ear, war | Indica el formato del artefacto |
| `common.artifact.ref` | string | Obligatorio | Expresión: `^oci://[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$`; longitud mínima 1; longitud máxima 512 | Identifica el artefacto OCI por digest |
| `common.artifact.digest` | string | Obligatorio | Expresión: `^sha256:[a-f0-9]{64}$` | Verifica el contenido del artefacto |
| `common.target_ref` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Selecciona un destino autorizado del inventario |
| `common.service` | object | Obligatorio | Objeto con los campos indicados | Agrupa la identidad de ejecución del servicio |
| `common.service.name` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el servicio que se administra |
| `common.service.user` | string | Obligatorio | Expresión: `^[a-z_][a-z0-9_-]*$` | Indica el usuario de ejecución del servicio |
| `common.ports` | object | Obligatorio | Objeto con los campos indicados | Agrupa los puertos del servicio |
| `common.ports.application` | integer | Obligatorio | mínimo 1; máximo 65535 | Indica el puerto de la aplicación |
| `common.healthcheck` | object | Obligatorio | Objeto con los campos indicados | Configura la comprobación de salud del servicio |
| `common.healthcheck.url` | string | Obligatorio | Formato: uri | Indica la URL de la comprobación de salud |
| `common.healthcheck.status_codes` | array | Obligatorio | mínimo de elementos 1; elementos: mínimo 100; máximo 599 | Enumera los códigos HTTP considerados saludables |
| `common.healthcheck.timeout` | integer | Obligatorio | mínimo 1 | Limita en segundos la espera de salud |
| `common.paths` | object | Obligatorio | Objeto con los campos indicados | Agrupa las rutas del despliegue |
| `common.paths.deploy` | string | Obligatorio | Expresión: `^/opt/[a-zA-Z0-9_/-]+$` | Indica el directorio de instalación |
| `weblogic` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración del adaptador weblogic |
| `weblogic.secret_refs` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Asocia variables con referencias a secretos externos |
| `weblogic.runtime` | object | Obligatorio | Objeto con los campos indicados | Configura el runtime del adaptador |
| `weblogic.runtime.type` | string | Obligatorio | Solo weblogic | Identifica el runtime de aplicación |
| `weblogic.runtime.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de despliegue |
| `weblogic.runtime.cluster` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el clúster de aplicación |
| `weblogic.runtime.admin_url` | string | Obligatorio | Formato: uri | Indica la URL de administración del runtime |

## linux / websphere — linux.yaml

[Plantilla linux-websphere](../../../ansible-platform-v2/vars/linux-websphere.yaml)

| Atributo | Tipo | Obligatorio / opcional | Valores permitidos o formato | Propósito |
| --- | --- | --- | --- | --- |
| `common` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración compartida de Linux |
| `common.artifact` | object | Obligatorio | Objeto con los campos indicados | Identifica el artefacto a desplegar |
| `common.artifact.type` | string | Obligatorio | Uno de: ear, war | Indica el formato del artefacto |
| `common.artifact.ref` | string | Obligatorio | Expresión: `^oci://[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$`; longitud mínima 1; longitud máxima 512 | Identifica el artefacto OCI por digest |
| `common.artifact.digest` | string | Obligatorio | Expresión: `^sha256:[a-f0-9]{64}$` | Verifica el contenido del artefacto |
| `common.target_ref` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Selecciona un destino autorizado del inventario |
| `common.service` | object | Obligatorio | Objeto con los campos indicados | Agrupa la identidad de ejecución del servicio |
| `common.service.name` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el servicio que se administra |
| `common.service.user` | string | Obligatorio | Expresión: `^[a-z_][a-z0-9_-]*$` | Indica el usuario de ejecución del servicio |
| `common.ports` | object | Obligatorio | Objeto con los campos indicados | Agrupa los puertos del servicio |
| `common.ports.application` | integer | Obligatorio | mínimo 1; máximo 65535 | Indica el puerto de la aplicación |
| `common.healthcheck` | object | Obligatorio | Objeto con los campos indicados | Configura la comprobación de salud del servicio |
| `common.healthcheck.url` | string | Obligatorio | Formato: uri | Indica la URL de la comprobación de salud |
| `common.healthcheck.status_codes` | array | Obligatorio | mínimo de elementos 1; elementos: mínimo 100; máximo 599 | Enumera los códigos HTTP considerados saludables |
| `common.healthcheck.timeout` | integer | Obligatorio | mínimo 1 | Limita en segundos la espera de salud |
| `common.paths` | object | Obligatorio | Objeto con los campos indicados | Agrupa las rutas del despliegue |
| `common.paths.deploy` | string | Obligatorio | Expresión: `^/opt/[a-zA-Z0-9_/-]+$` | Indica el directorio de instalación |
| `websphere` | object | Obligatorio | Objeto con los campos indicados | Agrupa la configuración del adaptador websphere |
| `websphere.secret_refs` | object | Opcional | claves: expresión `^[A-Z][A-Z0-9_]*$`; valores: Expresión: `^(?!/)(?!.*\.\.)(?!.*\{\{)[A-Za-z0-9][A-Za-z0-9._/-]*$`; longitud mínima 1; longitud máxima 512 | Asocia variables con referencias a secretos externos |
| `websphere.runtime` | object | Obligatorio | Objeto con los campos indicados | Configura el runtime del adaptador |
| `websphere.runtime.type` | string | Obligatorio | Solo websphere | Identifica el runtime de aplicación |
| `websphere.runtime.command` | string | Obligatorio | Expresión: `^/[^\n]+$` | Selecciona el comando autorizado de despliegue |
| `websphere.runtime.cluster` | string | Obligatorio | Expresión: `^[a-zA-Z0-9_-]+$` | Identifica el clúster de aplicación |
| `websphere.runtime.admin_url` | string | Obligatorio | Formato: uri | Indica la URL de administración del runtime |
