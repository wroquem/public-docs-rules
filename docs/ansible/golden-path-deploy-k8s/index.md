# Golden path de despliegue con Ansible

Del rol atómico al Job Template: cómo se arman las capas, cómo viaja cada variable desde el JSON y cómo `deploy_k8s` aplica manifiestos de Kubernetes con una sola estrategia.

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · [Credenciales y secretos](../estrategia-credenciales-secretos/index.md) · Versión HTML: [index.html](index.html)

> Sustituye los nombres, URL y checksums de ejemplo por los del entorno destino. Proporciona las credenciales mediante el entorno o una credencial de AAP.

## Qué es el golden path

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.

Usa este camino repetible para desplegar manifiestos: la herramienta de release o AAP lanza el playbook, que ejecuta `deploy_k8s`. La estrategia coordina `file_ops`, `k8s_ops` y `deploy_record` para gestionar artefactos, operaciones y registro. Las credenciales se resuelven y se inyectan fuera de la estrategia.

## Arquitectura: tres planos desacoplados

```mermaid
flowchart LR
  I["Plano de Inyección: Orquestador, AAP o CI/CD"] -->|"credenciales resueltas y referencias"| D["Plano de Despliegue: deploy_k8s"]
  L["Plano de Ciclo de Vida: estrategia separada"] -->|"mantiene credenciales en la bóveda"| I
  D -->|"manifiestos por API"| K["Kubernetes"]
  R["Secretos de aplicación: OpenBao Agent / Injector / CSI"] --> K
```

1. **Plano de Despliegue:** `deploy_k8s` usa credenciales ya resueltas, con 0 % de acceso a bóvedas y 0 % de ciclo de vida de secretos. El contrato universal es `<rol>_credentials`, un mapa nombrado, y `credential_ref` para seleccionar una entrada. Falla rápido si falta la credencial, es inválida o el destino la rechaza.
2. **Plano de Inyección:** Un orquestador, AAP con credenciales externas o CI/CD resuelve e inyecta los valores. En Ansible Core puro, el archivo de variables del borde puede usar `lookup('secret', ...)` con CyberArk CCP, OpenBao o HashiCorp Vault.
3. **Plano de Ciclo de Vida de Secretos:** una estrategia separada usa `secrets_ops` para escritura, rotación y vencimientos, y `k8s_ops` con `token_check` y `token_renew` cuando corresponda. Para secretos de aplicación en runtime, usa OpenBao Agent en VMs y OpenBao Agent Injector o CSI en Kubernetes. External Secrets Operator se contempla solo para escenarios Kubernetes multi-bóveda.

El mismo contrato de mapa nombrado y referencias aplica a futuros Golden Paths, incluidos servidores tradicionales y bases de datos.

<a id="capas"></a>
## Las capas, de abajo hacia arriba

**Cadena de ejecución del golden path**

```mermaid
flowchart LR
  A["Job Template"] --> B["playbook deploy-k8s.yml"] --> C["deploy_k8s"] --> D["adaptador OpenShift"] --> E["roles atómicos"] --> F["API del clúster"]
  G["extra_vars y archivo del entorno"] -->|"variables"| C
  G -->|"variables para cada operación"| E
```

Seis capas. Los roles atómicos hacen una sola cosa; la estrategia los encadena; el playbook solo llama a la estrategia; el Execution Environment trae las herramientas (no las variables); el Job Template junta todo y recibe el JSON; la herramienta de release lo lanza por la API de AAP.

Capas: del rol atómico al Job Template

**Capas: del rol atómico al Job Template**

```mermaid
flowchart TD
  A["6. Herramienta de release / API de AAP<br/>POST …/job_templates/#lt;id#gt;/launch/<br/>JSON de extra_vars"] -->|"llama a"| B["5. Job Template en AAP<br/>Playbook, inventario, credenciales, Execution Environment<br/>Survey / extra_vars al lanzar"]
  B -->|"llama a"| C["4. Execution Environment (imagen de contenedor)<br/>ansible-core, kubernetes.core, oc / kubectl<br/>colección del gestor de secretos, librería Python kubernetes<br/>Aporta herramientas y colecciones, no variables"]
  C -->|"llama a"| D["3. Playbook deploy-k8s.yml<br/>hosts: {{ target }}<br/>roles: deploy_k8s"]
  D -->|"llama a"| E["2. deploy_k8s<br/>1. Preflight; 7. valida y clasifica por kind y namespace<br/>block / rescue / always, rollout_restart"]
  E -->|"llama a"| F["1. Roles atómicos"]
  G["Credenciales resueltas e inyectadas externamente"] --> E
  F --> H["file_ops: 4. download / download_auth según deploy_k8s_artifact_credential_ref; 15. delete"]
  F --> I["archive_ops: 5. extract"]
  F --> J["3. deploy_record.start / 15. finish: abre y cierra el registro"]
  F --> K["k8s_ops: 6. render_manifests (opc.), 7. classify, 8. connect, 9. dry-run server-side, 10. info, 11. apply,<br/>12. rollout_restart, 13. rollout_status, 14. rollback / apply<br/>Opera el clúster por API"]
```

<a id="api-vs-oc"></a>
## Aplicación por API

### Por qué el módulo por API y no oc

Dentro de Ansible, aplica con `kubernetes.core.k8s` y usa `redhat.openshift` para Route y autenticación; nunca ejecutes `oc` con `command` o `shell`.

- Obtén idempotencia: `changed` indica `true` o `false`.
- Usa check mode y diff con `--check --diff` (con el renderizado Helm activado no aplica: consulta [Limitaciones del render](#render-limitaciones)).
- Aprovecha los datos de retorno estructurados en JSON que `k8s_ops.info` y el `rescue` usan para guardar el estado y revertir.
- Espera con `wait` y `wait_condition` de forma nativa.
- Pasa las credenciales como parámetros del módulo con `no_log`, nunca en una línea de comando.
- Evita depender de que la versión del binario `oc` coincida con la del clúster.
- Cumple la regla de ansible-lint que marca `command` y `shell` cuando existe un módulo; usa la colección recomendada para AAP.

Usa `oc` para diagnóstico, `oc diff`, `oc rollout status` y scripts de CI sin Ansible. Es el mismo manifiesto; solo cambia el cliente. Consulta [Qué manifiesto aplicar](../../openshift/buenas-practicas-despliegue-oc-api/index.md#manifiestos).

### Cómo llega la ejecución a la API

La herramienta de release llama a la API de AAP y lanza el Job Template. El Job Template inicia un contenedor desde la imagen del Execution Environment, donde `ansible-playbook` corre con conexión local. `k8s_ops.apply` usa `kubernetes.core.k8s` y la librería Python `kubernetes` de la imagen para llegar con el token a la API de OpenShift por HTTPS en el puerto 6443. `oc` nunca se ejecuta en este flujo; la imagen puede traerlo solo para diagnóstico. Consulta la [cadena de ejecución del golden path](#capas).

Asegura estos requisitos:

- Red desde el nodo de ejecución de AAP hasta la API del clúster.
- Confianza en la CA del clúster.
- Token de una ServiceAccount con mínimo privilegio, solo en el namespace de destino.

## Inventario y prerrequisitos

Prepara un execution environment con Ansible, oc y las colecciones necesarias, acceso HTTPS con CA confiable y credenciales de mínimo privilegio. El inventario publicado define control-node con conexión local; el ejemplo usa localhost implícito. La API y el namespace se proporcionan en las variables, sin SSH a los nodos. Conserva solo referencias a credenciales. La [plantilla de inventario](inventario-plantilla.xlsx) incluye hojas de servidores y destinos Kubernetes; verifica el proceso de generación antes de usarla.

<a id="json"></a>
## El JSON del Job Template

La herramienta de release llama a `POST /api/controller/v2/job_templates/<id>/launch/` y envía este JSON como `extra_vars`. Son las mismas variables, con los mismos nombres, que recibe el playbook y que se le pasan a `deploy_k8s`.

### Atributos

**Atributos**

| Atributo | Obligatorio | Para qué sirve |
| --- | --- | --- |
| `target` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_app_name` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_namespace` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_environment` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_stack` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_strategy` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_artifact_url` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_artifact_sha256` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_manifest_kinds` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_render_manifests` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_restart_after_config` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_restart_targets` | No | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_work_dir` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_wait_timeout` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_cluster` | Sí | Claves: name, flavor, api_url, auth; opcional ca_path; credential_ref según auth. |
| `deploy_k8s_connectivity_timeout` | Sí | Tiempo de conectividad en segundos. |
| `deploy_k8s_credentials` | Sí | Credenciales resueltas externamente para clúster y repositorio. |
| `deploy_k8s_lock` | Sí | Claves: dir, host y stale_seconds. |
| `deploy_k8s_artifact_credential_ref` | No | Nombre de credencial basic o bearer para el repositorio. |
| `deploy_k8s_record` | Sí | Claves: facts_dir y log_dir. |
| `deploy_k8s_health` | No | Claves: url, retries y delay. |

El CI publica por separado la imagen en el registro de contenedores y el `tar.gz` de manifiestos en el repositorio de artefactos. La referencia de la imagen vive en el `deployment.yml`, con el tag que fijó el CI. Ansible nunca descarga la imagen: OpenShift la baja del registro al aplicar el Deployment.

El paquete puede contener uno o varios manifiestos, en archivos separados o en un YAML multi-documento. `k8s_ops.classify` los valida y clasifica por kind; `k8s_ops.apply` los aplica.

Los ejemplos completos con `lookup` requieren que el Execution Environment tenga configurado el plugin y acceso al proveedor. Con una credencial externa de AAP que inyecta el mapa completo, omite `deploy_k8s_credentials` de las extra_vars para no sobrescribir la inyección; conserva `credential_ref: cluster` y configura el mapa inyectado con `cluster.type: bearer` y `cluster.token`.

### Ejemplo de JSON

```json
{
  "target": "localhost",
  "deploy_k8s_app_name": "app-demo",
  "deploy_k8s_namespace": "demo",
  "deploy_k8s_environment": "dev",
  "deploy_k8s_stack": "deploy-k8s",
  "deploy_k8s_strategy": "rolling",
  "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo.tar.gz",
  "deploy_k8s_artifact_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "deploy_k8s_manifest_kinds": [
    "Deployment"
  ],
  "deploy_k8s_render_manifests": false,
  "deploy_k8s_restart_after_config": false,
  "deploy_k8s_restart_targets": [],
  "deploy_k8s_work_dir": "/tmp",
  "deploy_k8s_wait_timeout": 600,
  "deploy_k8s_cluster": {
    "name": "demo",
    "flavor": "openshift",
    "api_url": "https://api.example.com:6443",
    "auth": "token",
    "credential_ref": "cluster"
  },
  "deploy_k8s_connectivity_timeout": 30,
  "deploy_k8s_credentials": {
    "cluster": {
      "type": "bearer",
      "token": "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
    }
  },
  "deploy_k8s_lock": {
    "dir": "/tmp",
    "host": "localhost",
    "stale_seconds": 3600
  },
  "deploy_k8s_record": {
    "facts_dir": "/tmp/facts",
    "log_dir": "/tmp/records"
  }
}
```

<a id="mapeo"></a>
## Cómo viaja cada variable, capa por capa

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.


El ejemplo concreto es el despliegue de `app-demo` `1.4.2`, con `namespace: demo` y `target: localhost`. En cada capa se muestra la **clave y el valor**. La variable solo cambia de nombre al llegar al rol atómico, por ejemplo `file_ops_`, `k8s_ops_` o `deploy_record_`.

```mermaid
flowchart TD
  A["Entrada 1: vars/deploy-k8s/dev.yml o extra_vars del Job Template en AAP<br/>target y variables planas deploy_k8s_*<br/>deploy_k8s_cluster, deploy_k8s_credentials, deploy_k8s_connectivity_timeout, deploy_k8s_lock,<br/>deploy_k8s_record y deploy_k8s_health opcional"]
  B["Entrada 2: credenciales resueltas por el plano de inyección<br/>ANSIBLE_SECRET_CYBERARK_APP_ID para lookup en Ansible Core<br/>Nunca valores secretos en Git"]
  C["Entrada 3: inventario inventories/dev/hosts.yml<br/>ansible_connection: local"]
  A --> D["playbooks/deploy-k8s.yml<br/>hosts: {{ target }}"]
  B --> D
  C --> D
  D --> E["Rol deploy_k8s: traduce sus entradas"]
  E --> F["preflight → lock_ops → deploy_record"]
  F --> G["file_ops → archive_ops → k8s_ops"]
  G --> H["API del clúster: validar, aplicar y verificar rollout"]
  H --> I["Recuperación, limpieza y deploy_k8s_result"]
```


En el paso 8, `k8s_ops.connect` usa la credencial seleccionada por `deploy_k8s_cluster.credential_ref`, resuelta fuera del rol.

### Variables de entrada: dónde se llenan

En `vars/deploy-k8s/dev.yml`, pasado con `-e @vars/deploy-k8s/dev.yml`, o en AAP en las `extra_vars` del Job Template con el mismo contenido. Las excepciones de inventario y entorno se indican en la tabla.

#### Variables que tú proporcionas

| Variable | Obligatoria | Dónde se llena | Valor de ejemplo | Para qué sirve / quién la usa |
| --- | --- | --- | --- | --- |
| `target` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `localhost` | Selecciona el host del playbook. |
| `deploy_k8s_app_name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `app-demo` | Nombre de la aplicación. Lo usa deploy_record y lock_ops.acquire. |
| `deploy_k8s_namespace` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace predeterminado para manifiestos sin namespace. Lo usa k8s_ops.apply. |
| `deploy_k8s_artifact_url` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://artifacts.example.com/app-demo.tar.gz` | URL HTTP o HTTPS del paquete. Lo usa preflight.connectivity y file_ops.download. |
| `deploy_k8s_artifact_sha256` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `0000000000000000000000000000000000000000000000000000000000000000` | SHA-256 del paquete. Lo usa file_ops.download y deploy_record. |
| `deploy_k8s_manifest_kinds` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `[Deployment]` | Tipos declarados que deben estar presentes en el paquete. Lo usa k8s_ops.classify. |
| `deploy_k8s_restart_after_config` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `false` | Reinicia las cargas afectadas tras cambios exclusivos de configuración. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_environment` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `dev` | Nombre del entorno para el registro. Lo usa deploy_record. |
| `deploy_k8s_stack` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `deploy-k8s` | Nombre del stack para el registro del despliegue. Lo usa deploy_record. |
| `deploy_k8s_strategy` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `rolling` | Nombre de la estrategia para el registro. Lo usa deploy_record. |
| `deploy_k8s_render_manifests` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `false` | Renderizar el chart incluido antes de clasificar. Lo usa k8s_ops.render_manifests. |
| `deploy_k8s_restart_targets` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `[]` | Cargas adicionales a reiniciar tras cambios de configuración. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.kind` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `Deployment` | Tipo de carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `app-demo` | Nombre de la carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.namespace` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace de la carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_work_dir` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/tmp` | Directorio temporal del despliegue. Patrón: ^/. Lo usa file_ops y archive_ops. |
| `deploy_k8s_wait_timeout` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `600` | Tiempo máximo en segundos de cada rollout. Lo usa k8s_ops.rollout_status. |
| `deploy_k8s_cluster` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_cluster:<br>&nbsp;&nbsp;name: demo<br>&nbsp;&nbsp;flavor: openshift<br>&nbsp;&nbsp;api_url: https://api.example.com:6443<br>&nbsp;&nbsp;auth: token<br>&nbsp;&nbsp;credential_ref: cluster</code> | Datos de conexión y autenticación del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Identificador del clúster de destino. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.flavor` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `openshift` | Sabor del clúster para el adaptador de conexión. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.api_url` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://api.example.com:6443` | URL HTTPS del API del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.auth` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `token` | Método de autenticación del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.ca_path` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/etc/pki/ca.pem` | Ruta de la CA para verificar el API. Opcional. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.credential_ref` | Sí | Variables o extra_vars | `cluster` | Nombre de la credencial del clúster; obligatorio para token, oauth y client_cert. Los métodos exec_* están fuera del contrato. |
| `deploy_k8s_connectivity_timeout` | Sí | Variables o extra_vars | `30` | Tiempo de conectividad en segundos. |
| `deploy_k8s_credentials` | Sí | Variables o credencial AAP | Diccionario | Credenciales resueltas fuera del rol. |
| `deploy_k8s_credentials.<nombre>.type` | Sí | Lookup o credencial AAP | `bearer` | Tipo bearer, basic o mtls. El nombre cumple `^[a-z][a-z0-9_]*$`. |
| `deploy_k8s_credentials.<nombre>.token` | Según tipo | Lookup o credencial AAP | Valor secreto | Obligatorio para bearer. |
| `deploy_k8s_credentials.<nombre>.username`, `deploy_k8s_credentials.<nombre>.password` | Según tipo | Lookup o credencial AAP | Valores protegidos | Obligatorios para basic. |
| `deploy_k8s_credentials.<nombre>.client_cert`, `deploy_k8s_credentials.<nombre>.client_key` | Según tipo | Lookup o credencial AAP | Rutas | Obligatorios para mtls. |
| `deploy_k8s_artifact_credential_ref` | No | Variables o extra_vars | `repositorio` | Referencia a una credencial basic o bearer; sin referencia la descarga es anónima. |
| `deploy_k8s_lock` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_lock:<br>&nbsp;&nbsp;dir: /tmp<br>&nbsp;&nbsp;host: localhost<br>&nbsp;&nbsp;stale_seconds: 3600</code> | Ubicación y vigencia del bloqueo de despliegue. Lo usa lock_ops.acquire. |
| `deploy_k8s_lock.dir` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/tmp` | Directorio del lock. Patrón: ^/. Lo usa lock_ops.acquire. |
| `deploy_k8s_lock.host` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `localhost` | Nodo del lock. Patrón: ^[A-Za-z0-9_.-]+$. Lo usa lock_ops.acquire. |
| `deploy_k8s_lock.stale_seconds` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `3600` | Tiempo en segundos para considerar huérfano un lock. Lo usa lock_ops.acquire. |
| `deploy_k8s_record` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_record:<br>&nbsp;&nbsp;facts_dir: /tmp/facts<br>&nbsp;&nbsp;log_dir: /tmp/records</code> | Directorios del registro y del fact local. Lo usa deploy_record. |
| `deploy_k8s_record.facts_dir` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/tmp/facts` | Directorio del fact local de despliegue. Lo usa deploy_record. |
| `deploy_k8s_record.log_dir` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/tmp/records` | Directorio del log de despliegues. Lo usa deploy_record. |
| `deploy_k8s_health` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_health:<br>&nbsp;&nbsp;url: https://app.example.com/health<br>&nbsp;&nbsp;retries: 3<br>&nbsp;&nbsp;delay: 5</code> | Parámetros opcionales de comprobación de salud. Lo usa postflight.health. |
| `deploy_k8s_health.url` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://app.example.com/health` | URL opcional de salud posterior al despliegue. Opcional. Lo usa postflight.health. |
| `deploy_k8s_health.retries` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `3` | Número de reintentos de salud cuando se usa la URL. Opcional. Lo usa postflight.health. |
| `deploy_k8s_health.delay` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `5` | Segundos entre comprobaciones de salud. Opcional. Lo usa postflight.health. |
| `ansible_connection` | Sí | Inventario `inventories/dev/hosts.yml` | `local` | Ansible ejecuta la conexión local. |
| `ANSIBLE_SECRET_CYBERARK_APP_ID` | Según el lookup | Entorno o credencial AAP | `app-demo-ccp` | Identifica la aplicación en CyberArk CCP. |

Cada entrada de `deploy_k8s_credentials` es un diccionario nombrado con `type`: `bearer` requiere `token`; `basic` requiere `username` y `password`; `mtls` requiere las rutas `client_cert` y `client_key`. Los campos requeridos no pueden estar vacíos. Para el clúster, `auth: token` exige `bearer`, `auth: oauth` exige `basic` y `auth: client_cert` exige `mtls`. Esos son los métodos admitidos por este contrato; `exec_*` se rechaza hasta ampliar `deploy_k8s_cluster`. La disponibilidad concreta depende del adaptador del clúster. El usuario OAuth y el certificado del cliente vienen dentro de la credencial, no en el diccionario del clúster.

#### Variables internas (no las escribes)

Estas variables las crea la estrategia durante la ejecución; no las escribas en ningún archivo.

| Variable interna | La genera | Quién la usa |
| --- | --- | --- |
| `file_ops_checksum, file_ops_dest, file_ops_mode, file_ops_paths, file_ops_url, file_ops_url_password, file_ops_url_username` | deploy_k8s | file_ops |
| `k8s_ops_api_url, k8s_ops_api_version, k8s_ops_auth, k8s_ops_ca_path, k8s_ops_chart_ref, k8s_ops_classified, k8s_ops_client_cert, k8s_ops_client_key, k8s_ops_cluster, k8s_ops_connection, k8s_ops_definition, k8s_ops_directory, k8s_ops_flavor, k8s_ops_force_conflicts, k8s_ops_kind, k8s_ops_kinds, k8s_ops_name, k8s_ops_namespace, k8s_ops_password, k8s_ops_reject_jinja, k8s_ops_release_name, k8s_ops_release_namespace, k8s_ops_render_dir, k8s_ops_result, k8s_ops_session, k8s_ops_state, k8s_ops_token, k8s_ops_username, k8s_ops_values_files, k8s_ops_wait_timeout` | deploy_k8s | k8s_ops |
| `deploy_record_app, deploy_record_artifact_checksum, deploy_record_environment, deploy_record_facts_dir, deploy_record_log_dir, deploy_record_result, deploy_record_stack, deploy_record_strategy, deploy_record_version` | deploy_k8s | deploy_record |
| `lock_ops_acquired, lock_ops_owner, lock_ops_path, lock_ops_stale_seconds` | deploy_k8s | lock_ops |
| `archive_ops_dest, archive_ops_remote_src, archive_ops_src` | deploy_k8s | archive_ops |
| `preflight_connectivity_timeout, preflight_endpoints, preflight_required_vars` | deploy_k8s | preflight |
| `postflight_content, postflight_delay, postflight_retries, postflight_status_code, postflight_url` | deploy_k8s | postflight |
| `__deploy_k8s_access, __deploy_k8s_applied, __deploy_k8s_clean, __deploy_k8s_config_changed, __deploy_k8s_definition, __deploy_k8s_dir, __deploy_k8s_failed_message, __deploy_k8s_failed_task, __deploy_k8s_lock, __deploy_k8s_lock_first, __deploy_k8s_prepared, __deploy_k8s_restart_candidates, __deploy_k8s_restart_previous, __deploy_k8s_result, __deploy_k8s_rollback_error, __deploy_k8s_rollback_errors, __deploy_k8s_run_id, __deploy_k8s_workload_changed, __deploy_k8s_workloads` | deploy_k8s | deploy_k8s |
| `deploy_k8s_result` | deploy_k8s | Playbook y consumidor del resultado |

### El playbook que recibe esas variables

`target` selecciona localhost o un host del inventario en el playbook y el preflight lo valida en el paso 1. El resto llega al rol con los mismos nombres, directamente desde las extra_vars: el playbook mínimo no declara `vars`. Las extra_vars son globales y pisan group_vars, host_vars y los valores del rol.

### deploy-k8s.yml

```yaml
# deploy-k8s.yml
- name: Desplegar manifiestos Kubernetes
  hosts: "{{ target }}"
  gather_facts: false
  roles:
    - deploy_k8s
```

<a id="ejecutar-el-playbook"></a>
#### Ejecutar el playbook

Llena todas las variables en `vars/deploy-k8s/dev.yml` con estos valores, o pásalas desde afuera con `extra_vars` (`-e clave=valor`) con los mismos nombres.

```bash
cd ansible-platform
export ANSIBLE_SECRET_BACKEND=cyberark_ccp
export ANSIBLE_SECRET_CYBERARK_CCP_URL=https://cyberark.example.com
export ANSIBLE_SECRET_CYBERARK_APP_ID=app-demo-ccp
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```

Contenido de `vars/deploy-k8s/dev.yml`:

```yaml
---
# Playbook
target: localhost
# Despliegue
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo.tar.gz
deploy_k8s_artifact_sha256: '0000000000000000000000000000000000000000000000000000000000000000'
deploy_k8s_manifest_kinds:
  - Deployment
deploy_k8s_render_manifests: false
deploy_k8s_restart_after_config: false
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
# Clúster
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
# Credenciales resueltas fuera del rol
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
# Lock
deploy_k8s_lock:
  dir: /tmp
  host: localhost
  stale_seconds: 3600
# Registro
deploy_k8s_record:
  facts_dir: /tmp/facts
  log_dir: /tmp/records
```

En AAP, el mismo conjunto completo va en las extra_vars del Job Template; se puede lanzar con `awx job_templates launch <id> --extra_vars @vars/deploy-k8s/dev.yml`. Cambia los valores editando `dev.yml` o pasando extra_vars desde afuera (`-e clave=valor`), con los mismos nombres.

El archivo `vars/deploy-k8s/dev.yml`, pasado con `-e`, aporta los atributos del despliegue y las variables para clúster, credenciales inyectadas, lock, directorios, registro y renderizado. El inventario define `ansible_connection: local` para `control-node`; `localhost` es el host implícito de Ansible. El nodo de control ejecuta el playbook. En Ansible Core el entorno configura el lookup para resolver las credenciales en el borde.

Configura el lookup `secret` para resolver el token mediante CyberArk CCP en Ansible Core, o inyecta el mapa nombrado con una credencial externa en AAP. El ciclo de vida se gestiona mediante una estrategia separada.

Para autenticar la descarga desde repositorio de artefactos, agrega las credenciales resueltas externamente al diccionario:

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-user') }}"
    password: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-password') }}"
```

El paso 4 usa `file_ops.download_auth` cuando se define `deploy_k8s_artifact_credential_ref`; sin esa referencia usa `file_ops.download`. Configura las rutas, las URL y el SHA-256 con los datos reales del entorno.

Para renderizar con Helm, cambia en `vars/deploy-k8s/dev.yml` a `deploy_k8s_render_manifests: true` y usa un paquete como `.../1.4.2/values.tar.gz` que contenga `values-dev.yaml` en su raíz. Tras extraerlo, el código lee `extraido/values-{{ deploy_k8s_environment }}.yaml` (con el entorno `dev`, `values-dev.yaml`) y renderiza `charts/k8s-app`. `deploy_k8s_manifest_kinds` debe declarar exactamente los kinds renderizados; con el archivo publicado, `helm template` produce solo `Deployment`. El siguiente archivo publicado muestra el contenido que va dentro del paquete:

Contenido de `vars/deploy-k8s/values-dev.yaml`:

```yaml
---
replicaCount: 2
automountServiceAccountToken: false
image:
  repository: nginx
  tag: "1.0.0"
  pullPolicy: IfNotPresent
serviceAccount:
  enabled: false
config:
  enabled: false
secret:
  enabled: false
  data: {}
service:
  enabled: false
  port: 8080
route:
  enabled: false
  host: ""
autoscaling:
  enabled: false
  minReplicas: 2
  maxReplicas: 5
  targetCPUUtilizationPercentage: 80
pdb:
  enabled: false
  minAvailable: 1
networkPolicy:
  enabled: false
  ingress: []
pvc:
  enabled: false
  accessModes: [ReadWriteOnce]
  size: 1Gi
securityContext:
  runAsNonRoot: true
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: [ALL]
probes:
  liveness:
    httpGet: {path: /health, port: http}
    initialDelaySeconds: 10
  readiness:
    httpGet: {path: /ready, port: http}
    initialDelaySeconds: 5
resources:
  requests: {cpu: 100m, memory: 128Mi}
  limits: {cpu: 500m, memory: 512Mi}
```

En AAP, configura el Job Template con el playbook, inventario, credenciales y variables. El plano de inyección resuelve la autenticación y la entrega al rol; el adaptador recibe la URL y la credencial ya resuelta y devuelve una conexión para consultar, aplicar y verificar los objetos. El resultado de la estrategia se publica en `deploy_k8s_result`.

### Inventario: el alias y la conexión

El valor de `target` tiene que ser `localhost` o un host definido en el inventario. El inventario publicado define `control-node` y su conexión local; `localhost` implícito usa conexión local. Las variables de estrategia están en `vars/deploy-k8s/dev.yml`.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del golden path deploy-k8s: solo el control node, que se ejecuta a sí mismo en local.
all:
  children:
    linux:
      children:
        controllers:
          hosts:
            control-node:
```

Contenido de `inventories/dev/host_vars/control-node.yml`:

```yaml
---
# El control node se gestiona a sí mismo sin SSH.
ansible_connection: local
```

La prioridad crece desde los valores del rol, `group_vars` y `host_vars` hasta las `extra_vars`. Consulta [Variables de entrada: dónde se llenan](#mapeo) para sus orígenes y destinos.

<a id="estrategia"></a>
## La estrategia, paso a paso

El paso 6 es `k8s_ops.render_manifests` (opcional): se ejecuta solo con `deploy_k8s_render_manifests: true`; con `false`  se omite y `classify` lee `extraido/`. Con el renderizado opcional desactivado, los manifiestos descargados deben ser artefactos finales, generados antes del despliegue. Resuelve las diferencias entre entornos en CI con overlays de kustomize o `helm template` y verifica el artefacto mediante SHA-256. Ansible aplica los manifiestos finales; rechaza cualquier marcador sin resolver, como `{{ }}`, `${ }` o `<...>`, antes de consultar o aplicar objetos en el clúster.

**Secuencia de despliegue y recuperación**

```mermaid
flowchart LR
 A["Job Template"] --> B["playbook"] --> C["preflight, lock_ops y deploy_record.start"] --> D["descargar y extraer"] --> E["6. k8s_ops.render_manifests (opcional)"] --> F["clasificar y validar"] --> G["conectar y dry-run"] --> H["aplicar"] --> I["verificar rollout"] --> J["always: limpieza y deploy_record.finish"]
 D & E & F & G & H & I -->|"si falla"| K["rescue: restaurar cuando corresponda"] --> J
```

`deploy_k8s` aplica los manifiestos del paquete. Las piezas de la estrategia incluyen `k8s_ops.classify`, `k8s_ops.rollout_restart` y el propio rol de estrategia; recibe las credenciales resueltas del plano de inyección.

deploy_k8s: flujo con block, rescue y always

**deploy_k8s: flujo con block, rescue y always**

```mermaid
flowchart TD
 A["1. preflight: parámetros y conectividad"] --> B["2. lock_ops.acquire: lock de despliegue"] --> C["3. deploy_record.start"] --> D["4. file_ops.download / download_auth: descarga y SHA-256"] --> E["5. archive_ops.extract: extraido/"] --> F{"¿deploy_k8s_render_manifests?"}
 F -->|"true"| G["6. k8s_ops.render_manifests (opcional): renderizado/"] --> H["7. k8s_ops.classify: rechaza marcadores sin resolver, exige kinds exactos y clasifica antes de conectar"]
 F -->|"false: omitir"| H
 H --> I["8. k8s_ops.connect: conexión y permisos"] --> J["9. dry-run server-side"] --> K["10. k8s_ops.info: guarda estado"] --> L["11. k8s_ops.apply"] --> M{"¿ConfigMap sin workload y flag true?"}
 M -->|"Sí"| N["12. k8s_ops.rollout_restart"] --> O["13. k8s_ops.rollout_status"]
 M -->|"No, hay workload"| O
 M -->|"No hay workload ni restart"| Q["15. always: file_ops.delete y deploy_record.finish"]
 O --> Q
 D & E & G & H & I & J & K & L & N & O -->|"si falla"| P["14. rescue: rollback / apply del estado guardado"] --> Q
```

**Pasos de deploy_k8s**

| Paso | Tarea | Qué hace | Si falla |
| --- | --- | --- | --- |
| 1 | Preflight | Valida parámetros y comprueba la conectividad al repositorio y a la API del clúster con `deploy_k8s_connectivity_timeout`. Consulta [Preflight de conectividad](#preflight-conectividad). | Falla indicando el parámetro o host:puerto. |
| 2 | `lock_ops.acquire` | Adquiere el lock del despliegue. | Detiene la ejecución si no puede adquirirlo. |
| 3 | `deploy_record.start` | Abre el registro y lee la versión anterior del fact local. | Detiene la ejecución; no se aplicó nada y no hay que revertir. |
| 4 | `file_ops.download` / `file_ops.download_auth` | Usa `download_auth` si se define `deploy_k8s_artifact_credential_ref`; en otro caso usa `download`. Verifica el SHA-256. Consulta [Descarga de artefactos](#descarga-artefactos). | Pasa a rescue. |
| 5 | `archive_ops.extract` | Extrae el tar.gz en `extraido/`. | Pasa a rescue. |
| 6 | `k8s_ops.render_manifests` (opcional) | Solo con `deploy_k8s_render_manifests: true`, renderiza el Golden Chart `charts/k8s-app/` con los valores externos `values-<env>.yaml` mediante `kubernetes.core.helm_template` y escribe los YAML finales en `renderizado/`. Con `false`  se omite y classify lee `extraido/`. Consulta [Renderizado opcional con Helm](#render-helm). | Pasa a rescue. |
| 7 | `k8s_ops.classify` | Antes de conectar al clúster, valida los YAML finales de `extraido/` o `renderizado/` según el flag y, con `k8s_ops_reject_jinja: true`, lista los YAML con `file_ops.find`, rechaza marcadores Jinja (`{{`, `{%`, `{#`) y archivos que no son UTF-8 válido, exige YAML legible con metadatos válidos, exige coincidencia exacta con los kinds declarados y valida el catálogo permitido (Secret, ConfigMap, Service, Deployment, StatefulSet, Route y HorizontalPodAutoscaler), `apiVersion`, `name` y `namespace`, rechaza duplicados y placeholders sin resolver (`${...}`, `<...>`), y agrupa por namespace y kind. Consulta [Validación completa de manifiestos](#validacion-manifiestos). | Si falla cualquier comprobación, pasa a rescue antes de conectar al clúster. |
| 8 | `k8s_ops.connect` | Después de classify, valida la conexión y los permisos en el namespace con la credencial inyectada. | Pasa a rescue; no se aplicó nada. |
| 9 | dry-run server-side (`kubernetes.core.k8s` en check mode) | Después de conectar y antes de `apply`, envía cada objeto clasificado a la API. El clúster valida esquema y políticas de admisión sin modificar objetos. Consulta [Dry-run server-side](#dry-run). | Pasa a rescue antes de aplicar objetos. |
| 10 | `k8s_ops.info` | Guarda el estado actual de cada objeto para revertir. | Pasa a rescue. |
| 11 | `k8s_ops.apply` | Aplica base, config, service, workload, hpa y route en ese orden y en el namespace de destino. | Pasa a rescue. |
| 12 | `k8s_ops.rollout_restart` | Reinicia solo si hay ConfigMap sin workload y el flag está en true. | Pasa a rescue. |
| 13 | `k8s_ops.rollout_status` | Espera cada Deployment si hubo Deployment o reinicio. | Pasa a rescue. |
| 14 · rescue | `k8s_ops.rollback / k8s_ops.apply` | Revierte en orden inverso el Deployment y restaura los demás objetos con el estado del paso 10, cuando corresponda. | Registra el fallo de recuperación y continúa con always. |
| 15 · always | `file_ops.delete` y `deploy_record.finish` | Limpia temporales y cierra el registro con OK o FALLÓ; escribe el fact local y el log cuando corresponda. | Registra el fallo de cierre. |

<a id="deploy-record-archivos"></a>
### Qué escribe deploy_record

El rol deja constancia en **dos archivos**. Solo `finish` (paso 15) escribe, y solo si cambió la versión, el resultado no fue `ok` o no había registro anterior: una segunda corrida idéntica no genera cambios. `start` (paso 3) no escribe: lee el fact local para saber la versión anterior.

Estándar de Ansible

### Fact local

`/etc/ansible/facts.d/deploy_app-demo.fact`

* La carpeta `/etc/ansible/facts.d` es el directorio estándar de custom facts locales de Ansible. El formato JSON es el que Ansible acepta para esos archivos `.fact`.
* Ansible lo lee solo durante `gather_facts` y lo expone como `ansible_local.deploy_app-demo`. `start` también lo lee de forma directa, así funciona aunque el playbook tenga `gather_facts: false`.
* El contenido lo definimos nosotros: `version` (la versión activa), `estado_nodo` y `artifact_checksum`.
* `finish` lo escribe; `start` lo lee en el siguiente despliegue.
* La ruta se configura con `deploy_record_facts_dir`.

Nuestro (no es de Ansible)

### Log de despliegues

`/var/log/despliegues/app-demo.log`

* Este archivo no es de Ansible: el nombre y la ruta los definimos nosotros y se pueden cambiar (`deploy_record_log_dir`).
* Cada despliegue agrega una línea JSON con la versión intentada, el resultado (`ok`, `fallido` o `rollback`), la fecha y los datos del despliegue, sin valores secretos.
* De forma opcional envía esa misma línea a un colector (`deploy_record_ship_url`).
* Rota por tamaño: `deploy_record_log_max_bytes` y `deploy_record_log_keep`.

<a id="validacion-manifiestos"></a>
## Validación completa de manifiestos

La validación ocurre en dos momentos: una validación local de los archivos antes de conectar al clúster y un dry-run en el servidor después de conectar y antes de aplicar.

<a id="validacion-classify"></a>
### Validación local en `k8s_ops.classify`

Ejecuta `k8s_ops` con `tasks_from: classify` y `k8s_ops_reject_jinja: true` sobre la carpeta de manifiestos, después de extraer el artefacto y antes de conectar al clúster. `classify` lista todos los archivos `*.yml` y `*.yaml`, incluidos los de subdirectorios, con `file_ops.find` y los lee con `slurp`, ambos en el host donde corre la tarea (el target del play, sin delegar en localhost), y aplica estas comprobaciones:

| Comprobación | Pieza de `k8s_ops` | Qué exige | Si falla |
| --- | --- | --- | --- |
| Marcadores Jinja y codificación | `classify_jinja.yml` con el filtro `jinja_marker` de `classify_metadata.py` | Con `k8s_ops_reject_jinja: true` (lo que pasa `deploy_k8s`), ningún YAML contiene `{{`, `{%` ni `{#`; con la opción en false (valor por defecto del rol) no se revisan esas aperturas. En ambos casos todos los archivos son UTF-8 válido. El mensaje indica el archivo sin revelar su contenido. | Detiene la ejecución antes de conectar al clúster. |
| Sintaxis YAML y metadatos | `classify_file.yml` | Cada archivo es YAML legible y cada documento tiene metadatos válidos. | Detiene la ejecución antes de conectar al clúster. |
| Contenido de cada documento | `classify_document.yml` | `kind` dentro del catálogo (Secret, ConfigMap, Service, Deployment, StatefulSet, HorizontalPodAutoscaler, Route, ServiceAccount, PersistentVolumeClaim, PodDisruptionBudget y NetworkPolicy); `apiVersion` correspondiente al `kind`; `metadata.name` y `metadata.namespace` válidos; sin objetos duplicados por namespace, kind y nombre; campos con los tipos esperados. | Detiene la ejecución antes de conectar al clúster. |
| Placeholders sin resolver | `classify` | Ningún YAML contiene placeholders sin resolver con la forma `${...}` o `<...>`. | Detiene la ejecución antes de conectar al clúster. |
| Paquete y tipos declarados | `classify` | El paquete contiene manifiestos y sus kinds coinciden exactamente con los declarados en `deploy_k8s_manifest_kinds`. | Detiene la ejecución antes de conectar al clúster. |

Un manifiesto que no pasa `classify` nunca llega al clúster.

<a id="dry-run"></a>
### Dry-run server-side

Después de `k8s_ops.connect` y antes de `k8s_ops.apply`, ejecuta un dry-run en el servidor con `kubernetes.core.k8s` en check mode (`check_mode: true`) para cada objeto clasificado, en el mismo orden de aplicación. En check mode, `kubernetes.core.k8s` envía la operación a la API con `dryRun=All` cuando la librería Python `kubernetes` es 18.20.0 o superior; exige esa versión en el Execution Environment. La API del clúster valida el esquema de cada objeto y las políticas de admisión (admission webhooks, Pod Security Admission y políticas del clúster) sin crear ni modificar objetos.

```yaml
- name: K8s_ops | Validar objetos con dry-run en el servidor
  kubernetes.core.k8s:
    state: present
    src: "{{ __k8s_ops_manifest }}"
    namespace: "{{ k8s_ops_namespace }}"
  check_mode: true
  loop: "{{ __k8s_ops_apply_order }}"
  loop_control:
    loop_var: __k8s_ops_manifest
```

Si el dry-run de cualquier objeto falla, detén el despliegue antes de `apply`: no se aplicó nada y no hay objetos que revertir.

<a id="descarga-artefactos"></a>
## Descarga de artefactos: `download` y `download_auth`

Descarga el paquete desde `deploy_k8s_artifact_url` con el rol atómico `file_ops`. La entrada que se usa depende de si el repositorio de artefactos exige autenticación. El siguiente ejemplo de `download_auth` usa una credencial `basic`; el ejemplo Bearer aparece a continuación.

| Entrada de `file_ops` | Módulo | Autenticación | Integridad | Cuándo se usa |
| --- | --- | --- | --- | --- |
| `tasks_from: download` | `ansible.builtin.get_url` | Sin autenticación; URL de acceso anónimo. | `deploy_k8s_artifact_sha256` obligatorio. | Repositorios que permiten lectura anónima. |
| `tasks_from: download_auth` | `ansible.builtin.get_url` | Autenticación HTTP básica o cabecera Bearer, con credencial resuelta externamente. | `deploy_k8s_artifact_sha256` obligatorio. | Repositorios que exigen autenticación. |

```yaml
- name: Deploy_k8s | Descargar artefacto autenticado
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download_auth
  vars:
    file_ops_url: "{{ deploy_k8s_artifact_url }}"
    file_ops_checksum: "{{ deploy_k8s_artifact_sha256 }}"
    file_ops_dest: "{{ __deploy_k8s_dir }}/paquete.tar.gz"
    file_ops_url_username: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].username }}"
    file_ops_url_password: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].password }}"
  no_log: true
```

En `download_auth`, las credenciales llegan de la entrada nombrada por `deploy_k8s_artifact_credential_ref`. Para `basic` se usan `username` y `password`; para `bearer` se envía la cabecera HTTP `Authorization: Bearer <token>`. La cabecera de autorización no se reenvía en redirecciones. Protege las tareas que leen valores con `no_log: true`. Si el SHA-256 no coincide, el job falla sin extraer el paquete.

Para una credencial de tipo `bearer`, la llamada equivalente es:

```yaml
- name: Descargar artefacto con Bearer
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download_auth
    apply:
      no_log: true
  vars:
    file_ops_url: "{{ deploy_k8s_artifact_url }}"
    file_ops_checksum: "{{ deploy_k8s_artifact_sha256 }}"
    file_ops_dest: "{{ __deploy_k8s_dir }}/paquete.tar.gz"
    file_ops_url_token: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].token }}"
  no_log: true
```

Sin `deploy_k8s_artifact_credential_ref`, el rol usa `file_ops.download`; con una referencia válida usa `file_ops.download_auth`. Un rechazo 401 o 403 produce `ERR_AUTH_REJECTED` tras un único intento; repetir la misma credencial no corrige el rechazo.

<a id="conectividad"></a>
## Conectividad desde el Execution Environment

El playbook corre con conexión local dentro del contenedor del Execution Environment, ya sea en un nodo de ejecución de AAP o en un pod de un container group. Todo el tráfico saliente sale desde ese contenedor: la resolución externa de credenciales y la descarga hacia el repositorio de artefactos por HTTPS, y las operaciones hacia la API del clúster por el puerto configurado.

<a id="preflight-conectividad"></a>
### Preflight de conectividad

Ejecuta el preflight como paso 1 de `deploy_k8s`. Valida los parámetros y comprueba el repositorio y la API del clúster con `deploy_k8s_connectivity_timeout`. Si falta un parámetro o un destino no responde, identifica el parámetro o `host:puerto`.

```yaml
- name: Deploy_k8s | Comprobar conectividad
  ansible.builtin.include_role:
    name: preflight
    tasks_from: connectivity
  vars:
    preflight_required_vars: [target, deploy_k8s_app_name, deploy_k8s_namespace, deploy_k8s_artifact_url, deploy_k8s_artifact_sha256, deploy_k8s_manifest_kinds]
    preflight_connectivity_timeout: "{{ deploy_k8s_connectivity_timeout }}"
    preflight_endpoints:
      - host: "{{ deploy_k8s_artifact_url | urlsplit('hostname') }}"
        port: "{{ deploy_k8s_artifact_url | urlsplit('port') or (443 if deploy_k8s_artifact_url | urlsplit('scheme') == 'https' else 80) }}"
        label: repositorio
      - host: "{{ deploy_k8s_cluster.api_url | urlsplit('hostname') }}"
        port: "{{ deploy_k8s_cluster.api_url | urlsplit('port') or 443 }}"
        label: clúster
```

<a id="checklist-conectividad"></a>
### Checklist de conectividad para redes segmentadas

Completa este checklist antes de desplegar en redes segmentadas. Ejecuta cada prueba desde un contenedor con la imagen del Execution Environment, en el mismo nodo de ejecución o container group que usa el Job Template.

| Prerrequisito | Prueba | Sí / No | Si falla, solicita |
| --- | --- | --- | --- |
| La bóveda CyberArk resuelve y acepta conexiones desde el Execution Environment en `host:443`. | `getent hosts <host_boveda>` y `curl -sv --connect-timeout 5 https://<host_boveda>:443/` | ☐ Sí ☐ No | Al equipo de redes, DNS y CyberArk, resolución y acceso al host de la bóveda. |
| El DNS resuelve el host del repositorio de artefactos (repositorio de artefactos) y el host de la API del clúster. | `getent hosts <host_repositorio>` y `getent hosts <host_api>` | ☐ Sí ☐ No | Al equipo de redes o DNS, la resolución de ambos hosts desde la red de los nodos de ejecución. |
| El firewall, la NetworkPolicy de salida y el proxy corporativo permiten tráfico al puerto 443 del repositorio y al puerto 6443 de la API. Revisa `https_proxy` y `no_proxy` en el Job Template y en el Execution Environment. | `curl -sv --connect-timeout 5 https://<host_repositorio>:443/` y `curl -sv --connect-timeout 5 https://<host_api>:6443/version` | ☐ Sí ☐ No | Al equipo de redes, la apertura de salida hacia `<host_repositorio>:443` y `<host_api>:6443`, y la inclusión de ambos hosts en `no_proxy` si el proxy no debe interceptarlos. |
| La CA del repositorio de artefactos y la CA de la API del clúster están instaladas en la imagen del Execution Environment. Nunca desactives `validate_certs`. | `curl -sS -o /dev/null -w '%{http_code}\n' https://<host_repositorio>:443/` y `openssl s_client -connect <host_api>:6443 -verify_hostname <host_api> </dev/null \| grep 'Verify return code'` | ☐ Sí ☐ No | Al equipo de plataforma, la instalación de ambas CA en la imagen del Execution Environment. |
| La credencial de solo lectura del repositorio de artefactos está configurada en AAP, cuando se usa `download_auth`. | `curl -sS -o /dev/null -w '%{http_code}\n' -u <usuario>:<password> <deploy_k8s_artifact_url>` debe responder `200`. | ☐ Sí ☐ No | Al equipo de AAP, una credencial de solo lectura del repositorio asociada al Job Template. |
| El token de la ServiceAccount con permisos mínimos está configurado en AAP. | `curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer <token>" https://<host_api>:6443/apis` debe responder `200`. | ☐ Sí ☐ No | Al administrador del clúster, una ServiceAccount con permisos mínimos en el namespace de destino, y al equipo de AAP, su token como credencial del Job Template. |

<a id="manifiesto-renderizado"></a>
## Por qué el manifiesto llega renderizado

Con `deploy_k8s_render_manifests: false`, recibe manifiestos ya renderizados, generados en CI antes del despliegue. Ansible los valida y los aplica tal como llegan.

| Principio | Qué garantiza | Referencia |
| --- | --- | --- |
| Build once, deploy many | El mismo artefacto se promueve entre ambientes sin reconstruirse ni modificarse. | [The Twelve-Factor App: Build, release, run](https://12factor.net/build-release-run) |
| Inmutabilidad y auditabilidad | Lo revisado y aprobado es exactamente lo que se aplica. Los principios OpenGitOps exigen un estado declarativo, versionado e inmutable. | [Patrón de manifiestos renderizados](https://akuity.io/blog/the-rendered-manifests-pattern), [OpenGitOps](https://opengitops.dev/), [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Trazabilidad por SHA-256 | `deploy_k8s_artifact_sha256` identifica exactamente el paquete aplicado y permite verificar la integridad y la procedencia del artefacto. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Reproducibilidad y rollback | Un rollback vuelve a un artefacto anterior exacto, identificado por su SHA-256. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Idempotencia | Sin lógica de plantillas en el despliegue, aplicar el mismo paquete dos veces produce el mismo resultado, y los diffs y el dry-run comparan manifiestos finales. | [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Separación de responsabilidades | CI renderiza con overlays de kustomize o con `helm template` y publica el paquete; el despliegue solo lo valida y lo aplica. | [Kustomize](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/), [helm template](https://helm.sh/docs/helm/helm_template/) |

<a id="render-helm"></a>
## Renderizado opcional con Helm (k8s_ops.render_manifests)

El renderizado con Helm es un paso opcional integrado en el flujo de tareas del golden path de `deploy_k8s`, controlado por `deploy_k8s_render_manifests` (booleano obligatorio en las variables del entorno). Con `true`, la estrategia ejecuta la tarea atómica `k8s_ops.render_manifests` después de `archive_ops.extract` y entrega `renderizado/` a `k8s_ops.classify`. Con `false`, omite el paso y `classify` lee los manifiestos ya renderizados de `extraido/`.

<a id="render-transporte"></a>
### Transporte y contenido del paquete

Usa el mismo transporte: `deploy_k8s_artifact_url` y `deploy_k8s_artifact_sha256` de un `.tar.gz`, descargado con `file_ops` (`download` o `download_auth`) y extraído con `archive_ops` (`extract`).

| `deploy_k8s_render_manifests` | Contenido del `.tar.gz` | Entrada de `classify` |
| --- | --- | --- |
| `false` (manifiestos ya renderizados) | Manifiestos YAML finales. | Carpeta extraída. |
| `true` (renderizado con Helm) | Un único archivo de ambiente `values-<env>.yaml`. | Carpeta `renderizado/`. |

Con el switch activo, el paquete contiene solo archivos de valores; nunca valores mezclados con plantillas de manifiestos.

<a id="render-chart"></a>
### Golden Chart en `ansible-platform/`

El Golden Chart corporativo vive versionado dentro del mismo repositorio `ansible-platform/`, en `charts/k8s-app/`. Así el chart llega con la sincronización del proyecto en AAP, sin saltos de red adicionales en redes segmentadas, y cada versión de `ansible-platform/` fija la versión exacta del chart junto con los roles.

```text
ansible-platform/
├── charts/
│   └── k8s-app/
│       ├── Chart.yaml
│       ├── values.yaml
│       ├── values.schema.json
│       └── templates/
│           ├── _helpers.tpl
│           ├── serviceaccount.yaml
│           ├── configmap.yaml
│           ├── secret.yaml
│           ├── deployment.yaml
│           ├── service.yaml
│           ├── route.yaml
│           ├── hpa.yaml
│           ├── pdb.yaml
│           ├── networkpolicy.yaml
│           └── pvc.yaml
├── roles/
│   ├── k8s_ops/
│   │   └── tasks/
│   │       └── render_manifests.yml
│   └── deploy_k8s/
├── inventories/
├── playbooks/
└── vars/
```

| Archivo | Función |
| --- | --- |
| `Chart.yaml` | Nombre y versión semántica del chart. |
| `values.yaml` | Archivo vacío (`{}`). Todos los valores, incluidos imagen, réplicas, seguridad, probes, recursos y habilitadores, provienen de `values-<env>.yaml`. |
| `values.schema.json` | Contrato estricto que valida los valores combinados antes de renderizar. |
| `templates/_helpers.tpl` | Nombres, labels y reglas comunes. |

| Objeto en `templates/` | Disponibilidad |
| --- | --- |
| `ServiceAccount` | Base v1 |
| `ConfigMap` | Base v1 |
| `Secret` | Base v1 |
| `Deployment` | Base v1 |
| `Service` | Base v1 |
| `Route` | Base v1 |
| `HorizontalPodAutoscaler` | Base v1 |
| `PodDisruptionBudget` | `enabled` obligatorio en `values-<env>.yaml` |
| `NetworkPolicy` | `enabled` obligatorio en `values-<env>.yaml` |
| `PersistentVolumeClaim` | `enabled` obligatorio en `values-<env>.yaml` |

Los archivos de valores de la aplicación no se guardan en `charts/`; llegan dentro del paquete de cada despliegue.

<a id="render-clasificacion"></a>
### Tipos renderizados y su clasificación

El chart puede generar diez tipos de recurso. `k8s_ops.classify` los admite todos, más StatefulSet, que el chart no genera. Ingress no lo genera el chart ni lo admite `classify`. Cada tipo cae en un grupo; los grupos se aplican en este orden: `base`, `config`, `service`, `workload`, `hpa` y `route`.

| Tipo | Se activa con | Grupo | Rollout esperado |
| --- | --- | --- | --- |
| `ServiceAccount` | `serviceAccount.enabled` | `base` | No |
| `PersistentVolumeClaim` | `pvc.enabled` | `base` | No |
| `PodDisruptionBudget` | `pdb.enabled` | `base` | No |
| `NetworkPolicy` | `networkPolicy.enabled` | `base` | No |
| `ConfigMap` | `config.enabled` | `config` | No |
| `Secret` | `secret.enabled` | `config` | No |
| `Service` | `service.enabled` | `service` | No |
| `Deployment` | siempre | `workload` | Sí |
| `HorizontalPodAutoscaler` | `autoscaling.enabled` | `hpa` | No |
| `Route` | `route.enabled` (exige `Service`) | `route` | No |

El grupo `base` se aplica antes que la carga, para que la identidad y el almacenamiento existan cuando el Deployment los necesite. Pasa por la revisión de permisos (`serviceaccounts`, `persistentvolumeclaims`, `poddisruptionbudgets` y `networkpolicies`) y por el dry-run, pero no es una carga: solo el grupo `workload` entra en `rollout_status` y en los reinicios por cambio de configuración.

<a id="render-ejemplos"></a>
### Ejemplos completos con el render activado

El directorio `ansible-platform/examples/deploy-k8s-render/` contiene once casos con `deploy_k8s_render_manifests: true` y datos simulados: `01-deployment`, `02-deployment-service`, `03-service-route`, `04-configmap`, `05-secret`, `06-hpa`, `07-pdb`, `08-serviceaccount`, `09-networkpolicy`, `10-pvc` y `11-completo` (los diez tipos, en prod, con cuatro réplicas). Cada caso aporta tres piezas:

| Pieza | Ruta | Contenido |
| --- | --- | --- |
| Variables del playbook | `vars/<caso>.yml` | Todas las variables obligatorias, `deploy_k8s_manifest_kinds` con exactamente los tipos renderizados, credenciales con `lookup('secret', ...)` y el SHA-256 real del paquete. |
| Valores de render | `package/<caso>/values-<env>.yaml` | Valores completos del chart; van en la raíz del paquete. |
| Paquete | `artefactos/<caso>.tar.gz` | Paquete construido con `construir_paquetes.py`, que también escribe el SHA-256 en `vars/`. |

El chart no se duplica: el rol renderiza `playbook_dir/../charts/k8s-app`, es decir, `ansible-platform/charts/k8s-app`. Invocación de un caso, desde `ansible-platform`:

```sh
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/11-completo.yml
```

El Secret de los casos `05-secret` y `11-completo` se genera desde `secret.data`, que viaja dentro del paquete. El archivo versionado solo lleva referencias `secretref://...`; `construir_paquetes.py --resolver <valores.json> --salida <directorio>` las sustituye por el valor resuelto en una copia temporal, construye el paquete definitivo en `--salida` y muestra su SHA-256. `valores.json` es un objeto JSON `{"secretref://...": "valor"}` que vive fuera del repositorio (también se acepta por `DEPLOY_K8S_RESOLVER` y `DEPLOY_K8S_SALIDA`); la herramienta falla si alguna referencia queda sin resolver o si las rutas caen dentro del repositorio, y no modifica `artefactos/` ni `vars/`. Nunca guardes el valor real en el repositorio.

<a id="render-limitaciones"></a>
### Limitaciones del render

- **No es verificable con `--check`.** Con `deploy_k8s_render_manifests: true`, `helm_template` y la extracción del paquete no producen salida en check mode. Verifica con `--syntax-check`, `helm lint`, `helm template` y `kubeconform`, y con el dry-run server-side del rol.
- **El chart y `helm` deben existir en el host donde corre el render**, que es el host `target` del playbook, no necesariamente el nodo de control: `charts/k8s-app` (`playbook_dir/../charts/k8s-app`) y el binario `helm` en el PATH. La descarga, la extracción, el render y `k8s_ops.classify` (búsqueda y lectura de los manifiestos) corren en ese mismo host, así que un target remoto funciona igual que `localhost`.
- **El PVC se crea, pero el chart no lo monta en el Deployment.** Los casos `10-pvc` y `11-completo` demuestran el render y la aplicación del PVC, no el consumo del volumen.
- **Recalcula el SHA-256 tras sustituir las referencias `secretref://`.** Al sustituirlas y volver a empaquetar cambia el `.tar.gz`: usa en `deploy_k8s_artifact_sha256` el SHA-256 del artefacto definitivo, el que cargas y que `construir_paquetes.py --resolver` muestra.

<a id="render-capas"></a>
### Capas de valores

`helm template` combina las capas en este orden; cada capa pisa los valores de la anterior:

1. `charts/k8s-app/values.yaml`: archivo vacío (`{}`).
2. `values-<env>.yaml`: valores del ambiente (`dev`, `qa`, `prod`) aportados por el paquete, incluidos `image.repository` e `image.tag`, con los que el chart compone la imagen del Deployment.

El resultado combinado se valida contra `values.schema.json` antes de generar los manifiestos.

<a id="render-implementacion"></a>
### Implementación en los roles atómicos

Implementa el renderizado en `roles/k8s_ops/tasks/render_manifests.yml` con el módulo nativo `kubernetes.core.helm_template`, sin scripts propios ni tareas `command` o `shell`, y declara sus parámetros en `meta/argument_specs.yml` de `k8s_ops`.

`deploy_k8s` crea el directorio `renderizado/` (modo `0700`) y ejecuta la tarea `Deploy_k8s | Renderizar manifiestos` después de extraer el artefacto y antes de `classify`, ambos solo cuando `deploy_k8s_render_manifests` es `true`:

```yaml
- name: Deploy_k8s | Renderizar manifiestos
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: render_manifests
  vars:
    k8s_ops_chart_ref: "{{ playbook_dir }}/../charts/k8s-app"
    k8s_ops_values_files: ["{{ __deploy_k8s_dir }}/extraido/values-{{ deploy_k8s_environment }}.yaml"]
    k8s_ops_release_name: "{{ deploy_k8s_app_name }}"
    k8s_ops_release_namespace: "{{ deploy_k8s_namespace }}"
    k8s_ops_render_dir: "{{ __deploy_k8s_dir }}/renderizado"
  when: deploy_k8s_render_manifests | bool
```

```yaml
# roles/k8s_ops/tasks/render_manifests.yml
- name: K8s_ops | Verificar chart y archivos de valores
  ansible.builtin.stat:
    path: "{{ item }}"
  loop: "{{ [k8s_ops_chart_ref] + k8s_ops_values_files }}"
  register: __k8s_ops_render_inputs

- name: K8s_ops | Exigir entradas existentes
  ansible.builtin.assert:
    that: item.stat.exists
    fail_msg: "No existe: {{ item.item }}"
    quiet: true
  loop: "{{ __k8s_ops_render_inputs.results }}"

- name: K8s_ops | Renderizar chart
  kubernetes.core.helm_template:
    chart_ref: "{{ k8s_ops_chart_ref }}"
    values_files: "{{ k8s_ops_values_files }}"
    release_name: "{{ k8s_ops_release_name }}"
    release_namespace: "{{ k8s_ops_release_namespace }}"
    output_dir: "{{ k8s_ops_render_dir }}"
  no_log: true

- name: K8s_ops | Buscar manifiestos renderizados
  ansible.builtin.find:
    paths: "{{ k8s_ops_render_dir }}"
    patterns: ['*.yaml', '*.yml']
    recurse: true
  register: __k8s_ops_rendered

- name: K8s_ops | Calcular checksums de manifiestos
  ansible.builtin.stat:
    path: "{{ item }}"
    checksum_algorithm: sha256
  loop: "{{ __k8s_ops_rendered.files | map(attribute='path') | sort }}"
  register: k8s_ops_render_checksums
  no_log: true
```

El rol comprueba que existan el chart y el archivo de valores, renderiza con `helm_template` (con `no_log`), escribe los YAML finales en `renderizado/`, los busca, registra en `k8s_ops_render_checksums` el SHA-256 de cada manifiesto renderizado y entrega `renderizado/` a `classify`. Desde ahí el flujo es el mismo: `classify` → `connect` → dry-run → `apply` → `rollback`.

<a id="helm-ee"></a>
### Binario Helm v3 en el Execution Environment

El binario Helm v3 solo es obligatorio cuando `deploy_k8s_render_manifests: true`. Instálalo al construir la imagen del Execution Environment, con versión fija y verificación de checksum SHA-256; nunca lo descargues durante la ejecución del job.

```yaml
# execution-environment.yml
version: 3
images:
  base_image:
    name: quay.io/ansible/ansible-builder-rhel8:latest
dependencies:
  galaxy:
    collections:
      - kubernetes.core
  python:
    - kubernetes
additional_build_steps:
  append_final:
    - RUN set -eux; curl -fsSL -o /tmp/helm.tar.gz https://get.helm.sh/helm-v3.22.2-linux-amd64.tar.gz; echo "ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd  /tmp/helm.tar.gz" | sha256sum -c -; tar -xzf /tmp/helm.tar.gz -C /tmp; install -m 0755 /tmp/linux-amd64/helm /usr/local/bin/helm; rm -rf /tmp/helm.tar.gz /tmp/linux-amd64; helm version --short
```

Usa el checksum publicado por Helm para la versión y la arquitectura elegidas. Verifica la imagen construida:

```bash
podman run --rm <imagen_ee> helm version --short
podman run --rm <imagen_ee> ansible-doc kubernetes.core.helm_template
```

`helm version --short` debe mostrar la versión v3 fijada, y `ansible-doc` debe mostrar la documentación del módulo `kubernetes.core.helm_template`.

## Credenciales inyectadas

* El invocador resuelve la credencial externamente mediante el lookup o la credencial AAP y la inyecta en el mapa nombrado.
* `deploy_k8s` valida la referencia, el tipo y los campos requeridos antes de conectar. Si falta o es inválida, falla rápido; si el destino la rechaza, falla el despliegue.
* La rotación, la comprobación de vencimiento y la escritura corresponden al plano de ciclo de vida separado.

## Recuperación ante fallos

1. Guarda la tarea y el mensaje del fallo.
2. Revierte los objetos aplicados **en orden inverso** (`revert_guarded.yml` → `revert.yml`): si el objeto existía previamente, reaplica su estado previo limpio; si era nuevo, lo borra. Se usa `k8s_ops/apply` con `k8s_ops_force_conflicts: true`.
3. Resultado: `rollback` si se restauró todo; `rollback_fallido` si algún objeto no se pudo restaurar. Si no se había aplicado nada, queda `fallido`.
4. Termina con `fail` indicando tarea, mensaje y resultado. Si falló **antes** de conectar (por ejemplo, al validar o al clasificar) no hay objetos que revertir.

## Cierre de la ejecución

1. Publica `deploy_k8s_result`.
2. Borra el directorio temporal (`file_ops/delete`). Si la limpieza falla solo avisa.
3. Cierra el registro (`deploy_record/finish`) y suelta el lock (`lock_ops/release`). Si el cierre falla, igual suelta el lock y falla.

## Gestión de secretos con CyberArk


<a id="lectura-varias-credenciales"></a>
### Resolución de varias credenciales

Declara en `deploy_k8s_credentials` las credenciales necesarias para el clúster y el repositorio. Resuelve cada valor con `lookup('secret', ...)` en Ansible Core o mediante un External Credential Plugin en AAP. Protege su salida con `no_log: true`.

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-user') }}"
    password: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-password') }}"
```

`file_ops.download_auth` consume las credenciales del repositorio y `k8s_ops.connect` consume la credencial del clúster.

<a id="validacion-credenciales"></a>
### Validación de credenciales y diagnóstico

El rol valida el nombre, tipo, compatibilidad y campos requeridos de las credenciales usadas antes de conectar. El proveedor externo informa los fallos de resolución; una estrategia separada gestiona los vencimientos con `secrets_ops` cuando corresponda.

| Situación | Acción |
| --- | --- |
| Credencial requerida ausente | Revisa el lookup o la inyección de AAP y el método de autenticación. |
| Credencial rechazada | Verifica permisos y rotación en el proveedor externo. |
| Token próximo a vencer | Gestiona la renovación y escritura en PVWA mediante una estrategia separada. |

### CCP y PVWA / CPM: responsabilidades distintas

**CyberArk CCP** (Central Credential Provider) es de solo lectura en el borde: `plugins/lookup/secret.py` con `backend: cyberark_ccp` o `secrets_ops` con `tasks_from: read` consulta `GET /AIMWebService/api/Accounts` con `AppID`, `Query` y `Reason` opcional. Cuando se configura mTLS utiliza `client_cert` y `client_key`.

**CyberArk PVWA / CPM** pertenece únicamente al plano separado de ciclo de vida. La API REST de bóveda realiza `Logon`, busca exactamente una cuenta, ejecuta la operación y realiza `Logoff` en `always`. Para rotación gestionada por CPM, `secrets_ops` con `tasks_from: rotate` invoca `POST /PasswordVault/API/Accounts/{id}/Change`, con `ChangeEntireGroup` opcional. Para actualizar una credencial renovada externamente, `secrets_ops` con `tasks_from: write` invoca `POST /PasswordVault/API/Accounts/{id}/Password/Update`.

### 1 Idea en una frase

Resuelve las credenciales mediante el lookup o AAP. Una estrategia de ciclo de vida separada puede escribir un token renovado en su cuenta de origen mediante PVWA.

**Lectura (CCP)**

* Usa el lookup `secret` en Ansible Core o el External Credential Plugin en AAP.
* Autenticación de la aplicación: **AppID**, más las restricciones que configure CyberArk (máquinas, usuario del SO y, recomendado, **certificado de cliente / mTLS**).
* Consulta exacta: `Safe=…;Folder=…;Object=…`. El valor del secreto es el `Content` de la cuenta.

**Escritura del token (PVWA)**

1. Iniciar sesión con la API REST (`auth_type` = `cyberark`, `ldap` o `radius`).
2. Buscar la cuenta con `ansible.builtin.uri` (exige **exactamente una** coincidencia).
3. Actualizar la contraseña de la cuenta con la API REST.
4. **Cerrar sesión siempre** (logoff en `always`).
5. **Nunca crea cuentas:** si la cuenta no existe, falla.

Se usa **una cuenta de CyberArk por cada clave**: una cuenta guarda un solo secreto. Así, escribir una clave nunca toca a sus vecinas.

### 2 Opciones del backend (`secrets_ops_backend_options.cyberark`)

**Tabla: Opciones del backend ( secrets_ops_backend_options.cyberark )**

| Opción | Para | ¿Obligatoria? | Qué es | Regla |
| --- | --- | --- | --- | --- |
| `validate_certs` | Escritura | Sí | Verificar el certificado TLS | Booleano obligatorio. |
| `timeout` | Escritura | Sí | Tiempo de espera en segundos | Entero de 1 a 300. |
| `pvwa_url` | Escritura | Sí | URL de PVWA | Usa HTTPS. |
| `username_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae el usuario de PVWA | Patrón `^[A-Z_][A-Z0-9_]*$`. Es el nombre de la variable, no el usuario. |
| `password_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae la contraseña de PVWA | Igual. La contraseña llega por el entorno, nunca en el YAML. |
| `auth_type` | Escritura | Sí | Método de login en PVWA | `cyberark`, `ldap` o `radius`. |
| `concurrent_session` | Escritura | Sí | Permite sesión concurrente | Booleano explícito. |

* `write` exige `pvwa_url`, `username_env`, `password_env`, `auth_type`, `concurrent_session`, `validate_certs` y `timeout`.
* Ninguna opción lleva valores secretos. La CA corporativa se instala en el almacén de confianza del control node o se usa `SSL_CERT_FILE` del entorno (los módulos no tienen `ca_path`).
* Si PVWA no responde, la escritura falla.

### 3 Formato del mapa: `Safe=...;Folder=...;Object=...`

Cada entrada de `secrets_map` tiene `path` y, si hace falta, `backends.cyberark`. Usa la consulta CCP `Safe=...;Folder=...;Object=...`; `Folder` es opcional; CyberArk usa `Root` cuando se omite. Safe, Folder y Object deben ser valores no vacíos, sin espacios ni `;`, `+`, `&` o `%`.

```text
Safe=OCP-DEV;Object=sa-deploy-app-demo
Safe=ARTIFACTS;Folder=Root;Object=repo-ro-app-demo
```

### 4 Qué pasa con los errores (resumen del diseño)

**Tabla: Qué pasa con los errores (resumen del diseño)**

| Situación | Lectura (CCP) | Escritura (PVWA) |
| --- | --- | --- |
| Encontrado (200 con `Content`) | Se resuelve | Se actualiza |
| No existe (404) | Falla con `ERR_SECRET_MISSING` | Falla: la cuenta no existe o falta *List Accounts*. No se crea. |
| Caído (sin conexión, timeout, 5xx) | Falla | Falla |
| Credencial, AppID, certificado o permiso inválido (400, 401, 403) | Falla en el acto | Falla |


### 5 Variables de entorno que se necesitan

**Tabla: Variables de entorno que se necesitan**

| Variable de entorno | Contenido | Cuándo |
| --- | --- | --- |
| Configuración CCP y, si aplica, certificado de cliente | La lectura por CCP usa AppID y puede usar mTLS, sin usuario ni contraseña PVWA. | Lectura |
| La que nombre `username_env`, p. ej. `CYBERARK_PVWA_USERNAME` | Usuario de PVWA (valor ficticio: `usuario-ficticio`) | Escritura del token |
| La que nombre `password_env`, p. ej. `CYBERARK_PVWA_AUTH` | Contraseña de PVWA (valor ficticio: `<PASSWORD>`) | Escritura del token |

Llegan como **variables de entorno** inyectadas por la credencial del Job Template; nunca en el YAML ni en el JSON.

### 6 Checklist: qué pedirle al equipo de CyberArk

* ☐ URL del **CCP** y URL de **PVWA** (HTTPS), y la **CA corporativa** para instalarla en el control node o EE.
* ☐ **AppID** creado y autorizado en el Safe, con el permiso *Retrieve*; restricciones por máquina, usuario del SO y certificado de cliente.
* ☐ **Certificado de cliente** (y su clave) para mTLS, si se usa.
* ☐ **Safe** y **nombres de los objetos** (uno por clave: token, CA…).
* ☐ Solicita para el usuario PVWA de la estrategia separada permiso de actualización exclusivamente sobre la cuenta del token.
* ☐ Configura la rotación mediante CPM o un Job Template separado de mantenimiento de credenciales.
* ☐ Red: el control node o EE debe alcanzar el CCP y PVWA por HTTPS.

### 7 Rotación de credenciales

Una estrategia separada puede renovar el token próximo a vencer y actualizar su cuenta de origen por PVWA. Configura la rotación en CyberArk CPM o en un Job Template separado.

PVWA recorta espacios al inicio y al final del valor al actualizarlo, por lo que el adaptador rechaza valores con esos espacios. Todo lo que toca valores o credenciales lleva `no_log: true`.

### Plano de ciclo de vida de secretos (`strategy_secrets_lifecycle`)

El playbook delgado `playbooks/secrets-lifecycle.yml` ejecuta el rol estratégico `roles/strategy_secrets_lifecycle`: preflight, procesamiento en `block`, manejo de errores en `rescue` y limpieza y publicación del informe en `always`. El archivo `vars/secrets-lifecycle/example-multivault.yml` muestra la configuración de varias bóvedas y secretos.

* `mode: audit` audita N secretos de N bóvedas (`cyberark`, `openbao`, `hashicorp_vault`, `env`) sin mutar secretos. Genera `strategy_secrets_lifecycle_report` con estado por secreto `valid`, `expiring`, `expired` o `expiry_unknown` y `days_remaining`, sin valores secretos. Puede fallar al finalizar si hay vencidos y `strategy_secrets_lifecycle_fail_on_expired` está activado.
* `mode: rotate` procesa los secretos próximos a vencer o vencidos, o aquellos con `force_rotate: true`, siempre que su estrategia no sea `none`. `rotation_strategy: vault_managed` solicita a CyberArk PVWA / CPM la operación `Change`; `rotation_strategy: renew_and_write` toma la credencial renovada externamente de la variable indicada por `renew_env` y la escribe en OpenBao, HashiCorp Vault o CyberArk PVWA mediante `Password/Update`.

<a id="adaptador-secretos"></a>
## Adaptador de secretos (lookup plugin secret)

El lookup resuelve cada credencial cuando Ansible evalúa la variable que la necesita, sin acoplar `deploy_k8s` a una bóveda. Frente a un rol previo que carga todos los secretos al inicio y los guarda con `set_fact`, el lookup evalúa cada credencial de forma diferida (just-in-time), solo cuando la tarea que la usa la necesita, registra el valor para enmascararlo en la salida y no obliga a encadenar roles ni a pasar credenciales entre ellos. Permite evaluación diferida y registra cada valor para enmascararlo cuando `register_secret` está disponible. No elimina la necesidad de `no_log`: con ansible-core anterior a 2.19 el plugin continúa sin registrar el valor, por lo que las tareas que lo manipulan deben proteger su salida.

La lectura es responsabilidad del lookup en Ansible Core o de un External Credential Plugin en AAP. Una estrategia separada usa `secrets_ops` para escritura por PVWA, rotación y comprobación de vencimiento con `secrets_ops_warn_before_days`; el lookup no escribe ni valida vencimientos.

### Archivos y flujo

```text
ansible-platform/
├── ansible.cfg
├── plugins/lookup/secret.py
├── plugins/lookup/README.md
├── vars/deploy-k8s/dev.yml
└── roles/deploy_k8s/
    ├── meta/argument_specs.yml
    └── tasks/
```

Desde `ansible-platform`, Ansible encuentra el adaptador por esta configuración existente:

```ini
[defaults]
lookup_plugins = ./plugins/lookup
```

`LookupModule.run` selecciona `backend=` o `ANSIBLE_SECRET_BACKEND` y despacha mediante el registro `ADAPTERS`. `register_adapter(name, handler)` registra los cuatro adaptadores incluidos: `cyberark_ccp`, `openbao`, `hashicorp_vault` y `env`. Cada handler resuelve el valor; el lookup lo registra si `register_secret` está disponible y devuelve la lista. El siguiente fragmento reproduce el código; la implementación completa está en `plugins/lookup/secret.py`:

```python
register_adapter("cyberark_ccp", cyberark_ccp)
register_adapter("openbao", openbao)
register_adapter("hashicorp_vault", hashicorp_vault)
register_adapter("env", env)


class LookupModule(LookupBase):
    """Resolve each term using the chosen backend."""

    def run(self, terms: list[str], variables: Any = None, **kwargs: Any) -> list[str]:
        if hasattr(self, "_load_name"):
            self.set_options(var_options=variables, direct=kwargs)
        backend = option(kwargs, "backend", "ANSIBLE_SECRET_BACKEND")
        if backend not in ADAPTERS:
            raise AnsibleLookupError("Backend ausente o no soportado")
        values = []
        for term in terms:
            if not isinstance(term, str) or not term:
                raise AnsibleLookupError("La ruta del secreto debe ser texto no vacío")
            value = ADAPTERS[backend](term, kwargs)
            if register_secret is not None:
                register_secret(value)
            values.append(value)
        return values
```

Los argumentos explícitos prevalecen sobre las variables de entorno. Las variables `ANSIBLE_SECRET_*` seleccionan y configuran la bóveda; los secretos solicitados viajan desde ella por HTTPS, con mTLS cuando se configura, a la memoria del proceso. Los tokens `OPENBAO_TOKEN` y `VAULT_TOKEN` son credenciales de acceso a la bóveda y deben protegerse.

| Parámetro | Variable de entorno | Uso |
| --- | --- | --- |
| `backend` | `ANSIBLE_SECRET_BACKEND` | `cyberark_ccp`, `openbao`, `hashicorp_vault` o `env`. |
| `field` | `ANSIBLE_SECRET_FIELD` | Campo de la respuesta; CCP usa `Content` por defecto. KV usa la única clave o `value`; si hay varias sin `value`, exige `field`. |
| `ccp_url`, `app_id` | `ANSIBLE_SECRET_CYBERARK_CCP_URL`, `ANSIBLE_SECRET_CYBERARK_APP_ID` | URL y AppID de CCP. |
| `client_cert`, `client_key` | `ANSIBLE_SECRET_CYBERARK_CLIENT_CERT`, `ANSIBLE_SECRET_CYBERARK_CLIENT_KEY` | Rutas del certificado y clave para mTLS. |
| `ca_cert`, `verify_ssl`, `timeout` | `ANSIBLE_SECRET_CYBERARK_CA_CERT`, `ANSIBLE_SECRET_CYBERARK_VERIFY_SSL`, `ANSIBLE_SECRET_CYBERARK_TIMEOUT` | CA, verificación TLS y espera CCP. |
| `addr`, `token`, `namespace` | `OPENBAO_ADDR`, `OPENBAO_TOKEN`, `OPENBAO_NAMESPACE` o `VAULT_ADDR`, `VAULT_TOKEN`, `VAULT_NAMESPACE` | Conexión y autenticación KV; OpenBao admite las variables `VAULT_*` como respaldo. |
| `mount`, `ca_cert`, `verify_ssl`, `timeout` | `ANSIBLE_SECRET_KV_MOUNT`, `ANSIBLE_SECRET_KV_CA_CERT`, `ANSIBLE_SECRET_KV_VERIFY_SSL`, `ANSIBLE_SECRET_KV_TIMEOUT` | Mount KV v2 (por defecto `secret`), CA, verificación TLS y espera. |

La verificación TLS está activa por defecto y el timeout predeterminado es 30 segundos. La consulta CCP es `Safe=...;Object=...`; en KV la ruta es relativa al mount.

### Varias bóvedas y nuevos adaptadores

Para conectar CCP hoy, configura `ANSIBLE_SECRET_BACKEND=cyberark_ccp`, `ANSIBLE_SECRET_CYBERARK_CCP_URL` y `ANSIBLE_SECRET_CYBERARK_APP_ID`; añade `ANSIBLE_SECRET_CYBERARK_REASON` si corresponde y las rutas `ANSIBLE_SECRET_CYBERARK_CLIENT_CERT` y `ANSIBLE_SECRET_CYBERARK_CLIENT_KEY` cuando se use mTLS. `vars/deploy-k8s/example-cyberark-ccp.yml` contiene un ejemplo completo.

`vars/deploy-k8s/example-multivault.yml` combina en una sola ejecución el clúster desde `cyberark_ccp` (backend predeterminado) y las credenciales de artefactos desde `openbao` o `hashicorp_vault`, seleccionados por lookup con `backend=`. Así no hay que modificar `deploy_k8s`.

Para añadir mañana una bóveda como AWS Secrets Manager, Azure Key Vault o Infisical:

1. Implementa en `plugins/lookup/secret.py` un handler que reciba la ruta y las opciones, valide sus entradas y resuelva el valor.
2. Regístralo con `register_adapter(name, handler)` y documenta y prueba sus opciones y errores.
3. Si necesita ciclo de vida, añade las tareas del backend en `roles/secrets_ops/tasks/backends/<backend>.yml` y su contrato en `roles/secrets_ops/meta/argument_specs.yml`, con las pruebas correspondientes. Conserva las interfaces de `secrets_ops`: no es necesario tocar `deploy_k8s` ni `strategy_secrets_lifecycle`.

### Ansible Core con CyberArk CCP

En el control node, desde `ansible-platform`, configura el entorno y sustituye los ejemplos por los valores autorizados:

```bash
export ANSIBLE_SECRET_BACKEND=cyberark_ccp
export ANSIBLE_SECRET_CYBERARK_CCP_URL=https://ccp.example.com
export ANSIBLE_SECRET_CYBERARK_APP_ID=app-demo-ccp
# Si CCP exige mTLS:
export ANSIBLE_SECRET_CYBERARK_CLIENT_CERT=/run/secrets/ccp.crt
export ANSIBLE_SECRET_CYBERARK_CLIENT_KEY=/run/secrets/ccp.key
```

En `vars/deploy-k8s/dev.yml`, conserva las demás entradas y usa:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
```

```bash
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```

### Ansible Core con OpenBao o HashiCorp Vault

Configura uno de estos entornos; entrega el token por un mecanismo protegido, sin incluirlo en Git ni en la línea de comandos:

```bash
export ANSIBLE_SECRET_BACKEND=openbao
export OPENBAO_ADDR=https://openbao.example.com
# OPENBAO_TOKEN debe estar ya inyectado de forma segura.
export OPENBAO_NAMESPACE=equipo
export ANSIBLE_SECRET_KV_MOUNT=secret
```

Para Vault, usa `ANSIBLE_SECRET_BACKEND=hashicorp_vault`, `VAULT_ADDR`, `VAULT_TOKEN` y, opcionalmente, `VAULT_NAMESPACE`. Omite el namespace cuando no corresponda. En el archivo de variables:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'apps/demo/deploy', field='token') }}"
```

```bash
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```

### AAP con credencial externa

En AAP configura una credencial de tipo **CyberArk Central Credential Provider Lookup** y un campo de entrada de una credencial del Job Template vinculado a ella. Configura la plantilla para inyectar el mapa `deploy_k8s_credentials` con `cluster.type: bearer` y el token resuelto en `cluster.token`; la integración debe configurarla el administrador. Un survey puede recoger datos no sensibles como aplicación y namespace; no debe solicitar el token en texto. Las demás extra vars mantienen el contrato habitual, por ejemplo:

```yaml
target: localhost
deploy_k8s_namespace: demo
deploy_k8s_connectivity_timeout: 30
# La credencial configurada inyecta deploy_k8s_credentials.cluster.token.
```

El rol recibe `deploy_k8s_credentials.cluster.token` igual que en CLI y no necesita cambios. Evita definir en el Job Template una segunda entrada que sobrescriba el diccionario inyectado; verifica la precedencia y la plantilla de inyección en tu instalación de AAP.

## Ejemplo de ejecución del playbook deploy-k8s

Consulta [Ejecutar el playbook](#ejecutar-el-playbook) para la llamada y el archivo completo.

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm. Organiza los archivos así. El playbook publicado recibe las variables de un solo archivo del entorno mediante extra_vars, sin definirlas dentro del playbook.

```text
inventories/dev/hosts.yml
inventories/dev/host_vars/control-node.yml
vars/deploy-k8s/dev.yml
playbooks/deploy-k8s.yml
```

El valor de `target` tiene que ser `localhost` o un host definido en el inventario. El inventario publicado define `control-node` y su conexión local; `localhost` implícito usa conexión local. Las variables de estrategia están en `vars/deploy-k8s/dev.yml`.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del golden path deploy-k8s: solo el control node, que se ejecuta a sí mismo en local.
all:
  children:
    linux:
      children:
        controllers:
          hosts:
            control-node:
```

Contenido de `inventories/dev/host_vars/control-node.yml`:

```yaml
---
# El control node se gestiona a sí mismo sin SSH.
ansible_connection: local
```

El Execution Environment: para resolver mediante el lookup en Ansible Core, el entorno inyecta `ANSIBLE_SECRET_CYBERARK_APP_ID` y, si CCP exige mTLS, el certificado y la clave en `/run/secrets/client.crt` y `/run/secrets/client.key`. Monta la CA corporativa y configura `SSL_CERT_FILE`, `https_proxy` y `no_proxy` según la red. La escritura por PVWA requiere credenciales adicionales solo en la estrategia separada de ciclo de vida. Para navigator local, configura los valores del entorno y los montajes antes de ejecutar, por ejemplo:

```yaml
# ansible-navigator.yml
ansible-navigator:
  execution-environment:
    environment-variables:
      pass: [ANSIBLE_SECRET_CYBERARK_APP_ID, ANSIBLE_SECRET_BACKEND, ANSIBLE_SECRET_CYBERARK_CCP_URL, SSL_CERT_FILE, https_proxy, no_proxy]
    volume-mounts:
      - src: <ruta-local-certificado-inyectado>
        dest: /run/secrets/client.crt
        options: ro
      - src: <ruta-local-clave-inyectada>
        dest: /run/secrets/client.key
        options: ro
      - src: <ruta-local-ca-corporativa>
        dest: /etc/pki/ca-trust/corporate-ca.pem
        options: ro
```

Configura `SSL_CERT_FILE=/etc/pki/ca-trust/corporate-ca.pem` y proporciona los demás valores mediante el entorno o la credencial de AAP, sin valores reales en archivos versionados. La ejecución con `ansible-playbook` requiere el mismo entorno, dependencias y montajes que el EE. En AAP, selecciona este inventario, proyecto y EE en el Job Template.

### Caso 1: con renderizado (Helm)

El paquete de repositorio de artefactos contiene un único archivo de ambiente `values-dev.yaml`. El archivo activa `deploy_k8s_render_manifests: true`; en el paso 6, `k8s_ops.render_manifests` ejecuta `helm template` con `charts/k8s-app` y genera el YAML multi-documento que valida el paso 7. Declara exactamente los kinds renderizados: un kind extra o faltante detiene la ejecución antes de conectar. Sustituye el checksum de ejemplo de cada caso por el SHA-256 real del paquete.

#### 1A. Solo Deployment

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: false
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: false
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: false
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: false
  host: ''
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: false
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
```

Ejecuta una de estas llamadas:

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
deploy_k8s_lock:
  dir: /tmp
  host: localhost
  stale_seconds: 3600
deploy_k8s_record:
  facts_dir: /tmp/facts
  log_dir: /tmp/records
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "target": "localhost",
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "Deployment"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "dir": "/tmp",
      "host": "localhost",
      "stale_seconds": 3600
    },
    "deploy_k8s_record": {
      "facts_dir": "/tmp/facts",
      "log_dir": "/tmp/records"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


#### 1B. ConfigMap + Deployment + Route

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Route
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: true
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: false
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: true
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: true
  host: app-demo.apps.example.com
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: false
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
data:
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
---
# Source: k8s-app/templates/route.yaml
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  host: "app-demo.apps.example.com"
  to:
    kind: Service
    name: app-demo
  port:
    targetPort: 8080
```

Ejecuta una de estas llamadas:

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Route
deploy_k8s_restart_after_config: true
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
deploy_k8s_lock:
  dir: /tmp
  host: localhost
  stale_seconds: 3600
deploy_k8s_record:
  facts_dir: /tmp/facts
  log_dir: /tmp/records
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "target": "localhost",
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Route"
    ],
    "deploy_k8s_restart_after_config": true,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "dir": "/tmp",
      "host": "localhost",
      "stale_seconds": 3600
    },
    "deploy_k8s_record": {
      "facts_dir": "/tmp/facts",
      "log_dir": "/tmp/records"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


#### 1C. Completo

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Service
- Route
- HorizontalPodAutoscaler
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: false
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: true
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: true
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: true
  host: app-demo.apps.example.com
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: true
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
data:
---
# Source: k8s-app/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  selector:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
  ports:
    - port: 8080
      targetPort: 8080
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
---
# Source: k8s-app/templates/hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: app-demo
  minReplicas: 2
  maxReplicas: 5
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 80
---
# Source: k8s-app/templates/route.yaml
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  host: "app-demo.apps.example.com"
  to:
    kind: Service
    name: app-demo
  port:
    targetPort: 8080
```

Ejecuta una de estas llamadas:

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Service
- Route
- HorizontalPodAutoscaler
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
deploy_k8s_lock:
  dir: /tmp
  host: localhost
  stale_seconds: 3600
deploy_k8s_record:
  facts_dir: /tmp/facts
  log_dir: /tmp/records
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "target": "localhost",
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Service",
      "Route",
      "HorizontalPodAutoscaler"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "dir": "/tmp",
      "host": "localhost",
      "stale_seconds": 3600
    },
    "deploy_k8s_record": {
      "facts_dir": "/tmp/facts",
      "log_dir": "/tmp/records"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


Salida esperada resumida:

```text
1 preflight: parámetros y conectividad válidos
2 lock_ops.acquire: lock adquirido
3 deploy_record.start: registro abierto
4 file_ops.download: paquete descargado y checksum válido
5 archive_ops.extract: paquete extraído
6 k8s_ops.render_manifests: cinco kinds renderizados
7 k8s_ops.classify: cinco kinds declarados validados
8 k8s_ops.connect: conexión y permisos válidos
9 dry-run server-side: validado
10 k8s_ops.info: estado anterior guardado
11 k8s_ops.apply: objetos aplicados
12 k8s_ops.rollout_restart: omitido; hay workload
13 k8s_ops.rollout_status: Deployment disponible
14 rescue: omitido
15 always: temporales eliminados y registro cerrado; ok
```

### Caso 2: sin renderizado (descarga, validación y aplicación directa)

El paquete de repositorio de artefactos contiene manifiestos YAML ya renderizados. Con `deploy_k8s_render_manifests: false`, el paso 6 se omite y el paso 7 lee `extraido/`, rechaza marcadores sin resolver y exige coincidencia exacta entre los kinds presentes y `deploy_k8s_manifest_kinds` antes de conectar. En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_render_manifests: false
deploy_k8s_restart_after_config: false
```

Sustituye el checksum de ejemplo por el SHA-256 real del paquete. Ejecuta una de estas llamadas:

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
deploy_k8s_lock:
  dir: /tmp
  host: localhost
  stale_seconds: 3600
deploy_k8s_record:
  facts_dir: /tmp/facts
  log_dir: /tmp/records
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: false
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "target": "localhost",
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "Deployment"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "dir": "/tmp",
      "host": "localhost",
      "stale_seconds": 3600
    },
    "deploy_k8s_record": {
      "facts_dir": "/tmp/facts",
      "log_dir": "/tmp/records"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": false,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


Si el repositorio de artefactos exige autenticación, define `deploy_k8s_artifact_credential_ref` y añade al mapa una credencial `basic` o `bearer` mediante el lookup o la credencial de AAP. El paso 4 usa `file_ops.download_auth` con la entrada seleccionada.

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-user') }}"
    password: "{{ lookup('secret', 'Safe=ARTIFACTS;Object=repo-password') }}"
```

Salida esperada resumida:

```text
1 preflight: parámetros y conectividad válidos
2 lock_ops.acquire: lock adquirido
3 deploy_record.start: registro abierto
4 file_ops.download: paquete descargado y checksum válido
5 archive_ops.extract: paquete extraído
6 k8s_ops.render_manifests: omitido
7 k8s_ops.classify: Deployment declarado validado
8 k8s_ops.connect: conexión y permisos válidos
9 dry-run server-side: validado
10 k8s_ops.info: estado anterior guardado
11 k8s_ops.apply: objetos aplicados
12 k8s_ops.rollout_restart: omitido; hay workload
13 k8s_ops.rollout_status: Deployment disponible
14 rescue: omitido
15 always: temporales eliminados y registro cerrado; ok
```

| Código | Resultado |
| --- | --- |
| Credencial ausente | Revisa el proveedor externo y el método de autenticación. |
| Credencial vencida | Gestiona su rotación en el proveedor externo. |
| Token próximo a vencer | Configura la renovación y la escritura en PVWA en una estrategia separada. |
| `ERR_AUTH_REJECTED` | El repositorio rechaza la credencial en el único intento de descarga autenticada. |

El preflight informa el parámetro obligatorio o el host y puerto que fallaron. Ante un fallo posterior al inicio, `rescue` revierte cuando corresponde y `always` limpia y cierra el registro con `failed`.

Documentación pública de diseño. Todos los nombres, URL y valores son de ejemplo. Sin secretos.
