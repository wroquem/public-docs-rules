# Golden path de despliegue con Ansible

Del rol atómico al Job Template: cómo se arman las capas, cómo viaja cada variable desde el JSON y cómo `strategy_deploy_k8s` aplica manifiestos de Kubernetes con una sola estrategia.

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

> Sustituye los nombres, URL y checksums de ejemplo por los del entorno destino. Proporciona las credenciales mediante el entorno o una credencial de AAP.

## Qué es el golden path

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.

Usa este camino repetible para desplegar manifiestos: la herramienta de release o AAP lanza el playbook, que ejecuta `strategy_deploy_k8s`. La estrategia coordina el adaptador OpenShift de `k8s_ops` para conectar con la API, clasificar y aplicar objetos, verificar el rollout y recuperar ante fallos. También encadena `secrets_ops`, `file_ops`, `k8s_ops` y `deploy_record` para gestionar secretos, artefactos, operaciones y registro.

<a id="capas"></a>
## Las capas, de abajo hacia arriba

**Cadena de ejecución del golden path**

```mermaid
flowchart LR
  A["Job Template"] --> B["playbook deploy-k8s.yml"] --> C["strategy_deploy_k8s"] --> D["adaptador OpenShift"] --> E["roles atómicos"] --> F["API del clúster"]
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
  C -->|"llama a"| D["3. Playbook deploy-k8s.yml<br/>hosts: localhost<br/>roles: strategy_deploy_k8s"]
  D -->|"llama a"| E["2. strategy_deploy_k8s<br/>1. Preflight; 7. valida y clasifica por kind y namespace<br/>block / rescue / always, rollout_restart"]
  E -->|"llama a"| F["1. Roles atómicos"]
  F --> G["2. secrets_ops.read: resuelve credenciales por nombre<br/>Adaptador gestor de secretos"]
  F --> H["file_ops: 4. download / download_auth según jfrog_repo; 15. delete"]
  F --> I["archive_ops: 5. extract"]
  F --> J["3. deploy_record.start / 15. finish: abre y cierra el registro"]
  F --> K["k8s_ops: 6. render_manifests (opc.), 7. classify, 8. connect, 9. dry-run server-side, 10. info, 11. apply,<br/>12. rollout_restart, 13. rollout_status, 14. rollback / apply<br/>Opera el clúster por API"]
```

<a id="api-vs-oc"></a>
## Aplicación por API

### Por qué el módulo por API y no oc

Dentro de Ansible, aplica con `kubernetes.core.k8s` y usa `redhat.openshift` para Route y autenticación; nunca ejecutes `oc` con `command` o `shell`.

- Obtén idempotencia: `changed` indica `true` o `false`.
- Usa check mode y diff con `--check --diff`.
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

La herramienta de release llama a `POST /api/controller/v2/job_templates/<id>/launch/` y envía este JSON como `extra_vars`. Son las mismas variables, con los mismos nombres, que recibe el playbook y que se le pasan a `strategy_deploy_k8s`.

### Atributos

**Atributos**

| Atributo | Obligatorio | Para qué sirve |
| --- | --- | --- |
| `target` | Sí | localhost en el ejemplo; el playbook lo usa en `hosts:` para elegir el host de ejecución. |
| `app_name` | Sí | Nombre de la aplicación. Lo usa el registro del despliegue y, si hace falta, para identificar el Deployment a reiniciar. |
| `namespace` | Sí | Namespace objetivo recibido desde `extra_vars`. Si un YAML declara `metadata.namespace`, prevalece. |
| `artifact_url` | Sí | URL del `tar.gz` de manifiestos en un repositorio de artefactos. |
| `artifact_sha256` | Sí | Checksum SHA-256 del paquete. `file_ops.download` lo exige; si no coincide, el job falla antes de tocar el clúster. |
| `k8s_manifest_kinds` | Sí | Los kinds presentes deben coincidir exactamente con k8s_manifest_kinds y pertenecer al catálogo. Un kind extra o faltante detiene la ejecución antes de conectar al clúster. |
| `k8s_restart_after_config` | Sí | Booleano obligatorio desde variables externas. Reinicia los destinos indicados solo si el paquete contiene ConfigMap sin workload y el valor es `true`. |

El CI publica por separado la imagen en el registro de contenedores y el `tar.gz` de manifiestos en el repositorio de artefactos. La referencia de la imagen vive en el `deployment.yml`, con el tag que fijó el CI. Ansible nunca descarga la imagen: OpenShift la baja del registro al aplicar el Deployment.

El paquete puede contener uno o varios manifiestos, en archivos separados o en un YAML multi-documento. `k8s_ops.classify` los valida y clasifica por kind; `k8s_ops.apply` los aplica.

### Ejemplo de JSON

```json
{
  "target": "localhost",
  "app_name": "app-demo",
  "namespace": "demo",
  "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": ["Deployment"],
  "k8s_restart_after_config": false
}
```

<a id="mapeo"></a>
## Cómo viaja cada variable, capa por capa

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.

El ejemplo concreto es el despliegue de `app-demo` `1.4.2`, con `namespace: demo` y `target: localhost`. En cada capa se muestra la **clave y el valor**. La variable solo cambia de nombre al llegar al rol atómico (el prefijo `file_ops_`, `k8s_ops_`, `deploy_record_` o `secrets_ops_`).

```mermaid
flowchart TD
  N0["<b>Fuente A — JSON del Job Template (extra_vars)</b><br/><b>Atributos del despliegue enviados por release</b><br/><b>Obligatorias</b><br/><code>target: &quot;localhost&quot;</code><br/><code>app_name: &quot;app-demo&quot;</code><br/><code>namespace: &quot;demo&quot;</code><br/><code>artifact_url: &quot;https://.../manifests.tar.gz&quot;</code><br/><code>artifact_sha256: &quot;e5f6...cdef&quot;</code><br/><code>k8s_manifest_kinds:</code><br/><code>&nbsp;&nbsp;- &quot;ConfigMap&quot;</code><br/><code>&nbsp;&nbsp;- &quot;Deployment&quot;</code><br/><b>Obligatorias desde variables externas</b><br/><code>strategy_deploy_k8s_render_manifests: false</code><br/><code>k8s_restart_after_config: false</code>"]
  N1["<b>Fuente B — Variables del entorno</b><br/><b>Se pasa con -e</b><br/><b>localhost implícito</b><br/><code>ansible_connection: local</code><br/><b>vars/deploy-k8s/dev.yml</b><br/><code>strategy_deploy_k8s_cluster: &quot;demo&quot;</code><br/><code>strategy_deploy_k8s_api_url: &quot;https://api.example.com:6443&quot;</code><br/><code>strategy_deploy_k8s_environment: &quot;dev&quot;</code><br/><code>strategy_deploy_k8s_secrets:</code><br/><code>&nbsp;&nbsp;- ocp_token</code><br/><b>Agrega jfrog_repo solo si el repositorio exige autenticación</b><br/><code>&nbsp;&nbsp;- jfrog_repo (opc.)</code><br/><code>strategy_deploy_k8s_secrets_map:</code><br/><code>&nbsp;&nbsp;ocp_token.path: &quot;Safe=OCP-DEV;Object=sa-deploy-app-demo&quot;</code><br/><code>&nbsp;&nbsp;jfrog_repo.path: &quot;Safe=ARTIFACTS;Object=jfrog-ro-app-demo&quot; (opc.)</code><br/><code>strategy_deploy_k8s_secrets_backend_options:</code><br/><code>&nbsp;&nbsp;cyberark.ccp_url: &quot;https://cyberark.example.com&quot;</code><br/><b>vars/deploy-k8s/dev.yml</b><br/><code>strategy_deploy_k8s_flavor: &quot;openshift&quot;</code><br/><code>strategy_deploy_k8s_auth: &quot;token&quot;</code><br/><code>strategy_deploy_k8s_ca_path: opcional, no definido en dev.yml</code><br/><code>cyberark.validate_certs: true</code>"]
  N2["<b>Fuente C — Credenciales AAP y Execution Environment</b><br/><b>Montadas en el contenedor; nunca en Git ni en el JSON</b><br/><b>CYBERARK_APP_ID (credencial AAP)</b><br/><b>Certificado y clave de cliente mTLS CyberArk si el CCP los exige</b><br/><b>CA corporativa (imagen del EE)</b><br/><code>SSL_CERT_FILE: &quot;/etc/pki/ca-trust/corporate-ca.pem&quot;</code><br/><b>Proxy, si se utiliza</b><br/><code>https_proxy: &quot;http://proxy.example.com:8080&quot;</code><br/><code>no_proxy: &quot;localhost&quot;</code><br/><b>Helm v3 (imagen del EE, para renderizar)</b>"]
  N3["<b>playbooks/deploy-k8s.yml</b><br/><code>playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml -e @deploy-vars.json</code><br/><b>Sin vars: locales; elige el host con target y pasa todo a la estrategia.</b><br/><code>hosts: &quot;{{ target }}&quot;</code>"]
  N4["<b>strategy_deploy_k8s — variables externas ensambladas</b><br/><b>Variables del Job Template y archivo del entorno</b><br/><code>strategy_deploy_k8s_secrets_backend: &quot;cyberark&quot;</code><br/><code>secrets_ops_backend: &quot;cyberark&quot;</code><br/><code>secrets_ops_names: [ocp_token]</code><br/><code>secrets_ops_map: &quot;strategy_deploy_k8s_secrets_map&quot;</code><br/><code>secrets_ops_backend_options: &quot;strategy_deploy_k8s_secrets_backend_options&quot;</code><br/><code>secrets_ops_fact: &quot;deploy_secrets&quot;</code><br/><code>secrets_ops_warn_before_days: 7</code><br/><code>file_ops_url: &quot;https://.../manifests.tar.gz&quot;</code><br/><code>file_ops_checksum: &quot;e5f6...cdef&quot;</code><br/><code>file_ops_dest: &quot;/tmp/strategy-deploy-k8s/app-demo/manifests.tar.gz&quot;</code><br/><code>file_ops_paths: &quot;extraido/&quot;</code><br/><code>file_ops_patterns: &quot;*.yaml&quot;</code><br/><code>k8s_ops_src: &quot;extraido/&quot;</code><br/><code>k8s_ops_reject_jinja: true</code><br/><code>k8s_ops_wait_timeout: 600</code><br/><code>deploy_record_strategy: &quot;rolling&quot;</code><br/><code>deploy_record_stack: &quot;deploy-k8s&quot;</code><br/><code>deploy_record_facts_dir: &quot;/tmp/facts&quot;</code><br/><code>deploy_record_log_dir: &quot;/tmp/records&quot;</code>"]
  N5["<b>1. Preflight (tarea de la estrategia)</b><br/><b>Entradas</b><br/><code>target: &quot;localhost&quot;</code><br/><code>app_name: &quot;app-demo&quot;</code><br/><code>namespace: &quot;demo&quot;</code><br/><code>artifact_url: &quot;https://.../manifests.tar.gz&quot;</code><br/><code>artifact_sha256: &quot;e5f6...cdef&quot;</code><br/><code>k8s_manifest_kinds:</code><br/><code>&nbsp;&nbsp;- &quot;ConfigMap&quot;</code><br/><code>&nbsp;&nbsp;- &quot;Deployment&quot;</code><br/><code>strategy_deploy_k8s_api_url: &quot;https://api.example.com:6443&quot;</code><br/><code>secrets_ops_backend_options.cyberark.ccp_url: &quot;https://cyberark.example.com:443&quot;</code><br/><b>Salida</b><br/><b>Continúa o falla indicando el parámetro o host:puerto.</b>"]
  N6["<b>2. secrets_ops.read</b><br/><b>Entradas</b><br/><code>secrets_ops_backend: &quot;cyberark&quot;</code><br/><code>secrets_ops_names: &quot;strategy_deploy_k8s_secrets&quot;</code><br/><code>secrets_ops_map: &quot;strategy_deploy_k8s_secrets_map&quot;</code><br/><code>secrets_ops_backend_options: &quot;strategy_deploy_k8s_secrets_backend_options&quot;</code><br/><code>secrets_ops_fact: &quot;deploy_secrets&quot;</code><br/><code>secrets_ops_warn_before_days: 7</code><br/><b>Opciones CyberArk</b><br/><code>secrets_ops_backend_options.cyberark.ccp_url: &quot;https://cyberark.example.com&quot;</code><br/><code>secrets_ops_backend_options.cyberark.app_id: &quot;CYBERARK_APP_ID&quot;</code><br/><code>secrets_ops_backend_options.cyberark.validate_certs: true</code><br/><code>secrets_ops_backend_options.cyberark.timeout: 30</code><br/><code>secrets_ops_backend_options.cyberark.client_cert: &quot;/run/secrets/client.crt&quot; (opc.)</code><br/><code>secrets_ops_backend_options.cyberark.client_key: &quot;/run/secrets/client.key&quot; (opc.)</code><br/><code>secrets_ops_backend_options.cyberark.reason: &quot;despliegue&quot; (opc.)</code><br/><b>Salida</b><br/><code>deploy_secrets.ocp_token: &quot;&lt;token&gt;&quot;</code><br/><b>Opcional si el repositorio exige autenticación</b><br/><code>deploy_secrets.jfrog_repo.username: &quot;&lt;usuario&gt;&quot;</code><br/><code>deploy_secrets.jfrog_repo.access_token: &quot;&lt;token de acceso&gt;&quot;</code><br/><b>ERR_SECRET_MISSING</b><br/><b>ERR_SECRET_EXPIRED</b><br/><b>WARN_SECRET_EXPIRING</b><br/><b>expiry_unknown</b>"]
  N7["<b>3 y 15. deploy_record.start / finish</b><br/><b>Entradas</b><br/><code>deploy_record_app: &quot;app-demo&quot;</code><br/><code>deploy_record_version: &quot;1.4.2&quot;</code><br/><code>deploy_record_artifact_checksum: &quot;e5f6...cdef&quot;</code><br/><code>deploy_record_environment: &quot;dev&quot;</code><br/><code>deploy_record_strategy: &quot;rolling&quot;</code><br/><code>deploy_record_stack: &quot;deploy-k8s&quot;</code><br/><code>deploy_record_facts_dir: &quot;/tmp/facts&quot;</code><br/><code>deploy_record_log_dir: &quot;/tmp/records&quot;</code><br/><code>deploy_record_ship_url: &quot;https://logs.example.com&quot; (opc.)</code><br/><code>deploy_record_log_max_bytes: 10485760</code><br/><code>deploy_record_log_keep: 5</code><br/><code>deploy_record_result: &quot;ok&quot;</code><br/><b>Salida</b><br/><b>Registro de inicio y resultado; incluye el aviso de vencimiento.</b>"]
  N8["<b>4. file_ops.download / file_ops.download_auth según jfrog_repo / 5. archive_ops.extract / 15. file_ops.delete</b><br/><b>Entradas</b><br/><code>file_ops_url: &quot;https://.../manifests.tar.gz&quot;</code><br/><code>file_ops_checksum: &quot;e5f6...cdef&quot;</code><br/><code>file_ops_dest: &quot;/tmp/strategy-deploy-k8s/app-demo/manifests.tar.gz&quot;</code><br/><b>download_auth (opc.): credenciales desde deploy_secrets.jfrog_repo</b><br/><code>file_ops_url_username: &quot;deploy_secrets.jfrog_repo.username&quot; (opc.)</code><br/><code>file_ops_url_password: &quot;deploy_secrets.jfrog_repo.access_token&quot; (opc.)</code><br/><b>Salida</b><br/><b>extraido/ (paso 5); limpieza en el paso 15.</b>"]
  N9["<b>6. k8s_ops.render_manifests (opc.)</b><br/><b>Entradas</b><br/><code>strategy_deploy_k8s_render_manifests: false</code><br/><code>k8s_ops_chart_ref: &quot;charts/k8s-app/&quot;</code><br/><code>k8s_ops_values_files:</code><br/><code>&nbsp;&nbsp;- &quot;values-dev.yaml&quot;</code><br/><code>k8s_ops_release_values: {}</code><br/><code>k8s_ops_release_name: &quot;app-demo&quot;</code><br/><code>k8s_ops_release_namespace: &quot;demo&quot;</code><br/><code>k8s_ops_render_dir: &quot;renderizado/&quot;</code><br/><b>Salida</b><br/><code>k8s_ops_render_checksums: &quot;checksums de renderizado/&quot;</code>"]
  N10["<b>7. k8s_ops.classify / file_ops.find</b><br/><b>Entradas</b><br/><code>k8s_ops_src: &quot;extraido/&quot;</code><br/><code>k8s_ops_kinds:</code><br/><code>&nbsp;&nbsp;- &quot;ConfigMap&quot;</code><br/><code>&nbsp;&nbsp;- &quot;Deployment&quot;</code><br/><code>k8s_ops_namespace: &quot;demo&quot;</code><br/><code>k8s_ops_reject_jinja: true</code><br/><code>file_ops_paths: &quot;extraido/&quot;</code><br/><code>file_ops_patterns: &quot;*.yaml&quot;</code><br/><b>Salida</b><br/><code>k8s_ops_classified: &quot;manifiestos clasificados&quot;</code>"]
  N11["<b>8. k8s_ops.connect</b><br/><b>Entradas</b><br/><code>k8s_ops_cluster: &quot;demo&quot;</code><br/><code>k8s_ops_api_url: &quot;https://api.example.com:6443&quot;</code><br/><code>k8s_ops_flavor: &quot;openshift&quot;</code><br/><code>k8s_ops_auth: &quot;token&quot;</code><br/><code>k8s_ops_token: &quot;deploy_secrets.ocp_token&quot;</code><br/><code>validate_certs: true</code><br/><b>Salida</b><br/><code>k8s_ops_connection: &quot;conexión al clúster&quot;</code>"]
  N12["<b>9. dry-run / 10. info / 11. apply / 12. rollout_restart / 13. rollout_status / 14. rollback</b><br/><b>Entradas</b><br/><code>k8s_ops_connection: &quot;conexión al clúster&quot;</code><br/><code>k8s_ops_classified: &quot;manifiestos clasificados&quot;</code><br/><code>k8s_ops_namespace: &quot;demo&quot;</code><br/><code>k8s_ops_src: &quot;extraido/&quot;</code><br/><code>k8s_ops_state: &quot;present&quot;</code><br/><code>k8s_ops_wait_timeout: 600</code><br/><code>k8s_ops_kind: &quot;Deployment&quot;</code><br/><code>k8s_ops_name: &quot;app-demo&quot;</code><br/><code>k8s_ops_save_as: &quot;k8s_app_anterior&quot;</code><br/><code>k8s_ops_definition: &quot;manifiesto&quot;</code><br/><code>k8s_restart_after_config: false</code><br/><code>k8s_ops_container: &quot;app-demo&quot;</code><br/><code>k8s_ops_previous_image: &quot;imagen anterior&quot;</code><br/><code>k8s_ops_force_conflicts: true</code><br/><b>Salida</b><br/><code>k8s_app_anterior: &quot;estado anterior&quot;</code><br/><code>strategy_deploy_k8s_result: &quot;ok&quot;</code>"]
  N0 --> N3
  N1 --> N3
  N2 --> N3
  N3 --> N4
  N4 --> N5
  N5 --> N6
  N6 --> N7
  N7 --> N8
  N8 --> N9
  N9 --> N10
  N10 --> N11
  N11 --> N12
```

En el paso 8, `k8s_ops.connect` usa el token que `secrets_ops.read` dejó en `deploy_secrets` en el paso 2.

### Mapa de variables por capa

Los nombres atómicos salen de `argument_specs.yml` del laboratorio v2.13.0. Son nombres propuestos los de `k8s_ops.classify`, `k8s_ops.rollout_restart`, el adaptador de gestor de secretos en `secrets_ops.read` y el propio `strategy_deploy_k8s`. Una raya (—) significa que la variable no viaja por esa capa. El token nunca va en el JSON.

**Mapa de variables por capa**

| Variable | 1. JSON del Job Template | 2. AAP extra_vars | 3. Execution Environment | 4. Playbook deploy-k8s.yml | 5. strategy_deploy_k8s | 6. Rol atómico · paso |
| --- | --- | --- | --- | --- | --- | --- |
| Variables del JSON del Job Template | | | | | | |
| `target` JSON (obligatorio) | `target: localhost` | `target: localhost` | `extra_vars.json target: localhost` | `hosts: "{{ target }}" → localhost implícito` | `El preflight valida target en el paso 1; hosts selecciona el inventario.` | `No aplica a un atómico. Resuelve el inventario.` |
| `app_name` JSON (obligatorio) | `app_name: app-demo` | `app_name: app-demo` | `extra_vars.json app_name: app-demo` | `Sin vars: en el playbook. El rol lee app_name por su nombre.` | `app_name: app-demo` | `deploy_record.start / .finish deploy_record_app: app-demo pasos 3 y 15` |
| `namespace` JSON (obligatorio) | `namespace: demo` | `namespace: demo` | `extra_vars.json namespace: demo` | `Sin vars: en el playbook. El rol lee namespace por su nombre.` | `namespace: demo desde extra_vars; prevalece metadata.namespace del YAML, si viene.` | `k8s_ops.classify / info / apply / rollout_* / rollback k8s_ops_namespace: demo pasos 7, 10, 11, 12, 13 y 14` |
| `artifact_url` JSON (obligatorio) | `artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz` | `artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz` | `extra_vars.json artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz` | `Sin vars: en el playbook. El rol lee artifact_url por su nombre.` | `artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz` | `file_ops.download file_ops_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz paso 4` |
| `artifact_sha256` JSON (obligatorio) | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `extra_vars.json artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `Sin vars: en el playbook. El rol lee artifact_sha256 por su nombre.` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `file_ops.download file_ops_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890 paso 4 También: deploy_record_artifact_checksum pasos 3 y 15` |
| `k8s_manifest_kinds` JSON (obligatorio) | `k8s_manifest_kinds: ["Deployment"] Obligatorio en el JSON.` | `extra_vars del Job Template. Obligatorio en el JSON.` | `extra_vars.json: ["Deployment"]` | `Sin vars: en el playbook. El rol lee k8s_manifest_kinds por su nombre.` | `k8s_manifest_kinds: ["Deployment"]` | `k8s_ops.classify k8s_ops_kinds: ["Deployment"] (declaración: el paquete debe traer esos tipos) paso 7` |
| `k8s_restart_after_config` JSON (obligatorio) | `k8s_restart_after_config: false` | `Valor explícito false` | `extra_vars.json declara false.` | `Sin vars: en el playbook. El rol lee k8s_restart_after_config por su nombre.` | `k8s_restart_after_config: false. Se evalúa con ConfigMap sin workload.` | `La estrategia lo evalúa en el paso 12. Si fuera true con ConfigMap sin workload: k8s_ops.rollout_restart` |
| Variables del entorno (no van en el JSON) | | | | | | |
| `ansible_connection` Inventario | `—` | `—` | `localhost implícito ansible_connection: local` | `El playbook corre en localhost con conexión local (API del clúster, no SSH).` | `La estrategia no la pisa.` | `No es variable de un atómico. AAP/Ansible la usa al conectar.` |
| `strategy_deploy_k8s_cluster` Variables del entorno | `—` | `—` | `vars/deploy-k8s/dev.yml strategy_deploy_k8s_cluster: demo` | `Disponible desde vars/deploy-k8s/dev.yml.` | `cluster: demo` | `k8s_ops.connect k8s_ops_cluster: demo paso 8` |
| `strategy_deploy_k8s_api_url` Variables del entorno | `—` | `—` | `vars/deploy-k8s/dev.yml strategy_deploy_k8s_api_url: https://api.example.com:6443` | `Disponible desde vars/deploy-k8s/dev.yml.` | `strategy_deploy_k8s_api_url: https://api.example.com:6443` | `k8s_ops.connect k8s_ops_api_url: https://api.example.com:6443 paso 8` |
| `strategy_deploy_k8s_secrets` Variables del entorno | `—` | `—` | `vars/deploy-k8s/dev.yml strategy_deploy_k8s_secrets: [ocp_token] (o [ocp_token, jfrog_repo] con autenticación)` | `El playbook recibe los nombres, sin valores secretos.` | `strategy_deploy_k8s_secrets: [ocp_token]` | `secrets_ops.read recibe secrets_ops_names en el paso 2 y resuelve ocp_token y, si se declara, jfrog_repo.` |
| `strategy_deploy_k8s_ca_path` Opcional | `—` | `—` | `Opcional; no está definida en vars/deploy-k8s/dev.yml.` | `Disponible al rol si se proporciona.` | `CA opcional para la conexión.` | `k8s_ops.connect recibe la CA si se proporciona.` |
| Credenciales (nunca van en el JSON ni en el repositorio) | | | | | | |
| `strategy_deploy_k8s_secrets_backend` Estrategia / gestor de secretos | `—` | `—` | `AAP monta la credencial en el EE (archivo o variable de entorno). No va en extra_vars.json.` | `El playbook no declara el secreto. La estrategia llama a secrets_ops.read.` | `strategy_deploy_k8s_secrets_backend: cyberark` | `secrets_ops.read strategy_deploy_k8s_secrets_backend: cyberark paso 2` |
| `strategy_deploy_k8s_secrets` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_names: [ocp_token]` | `secrets_ops.read secrets_ops_names: [ocp_token] paso 2` |
| `strategy_deploy_k8s_secrets_map` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_map: ocp_token: {path: Safe=OCP-DEV;Object=sa-deploy-app-demo} (jfrog_repo opcional)` | `secrets_ops.read Mismo mapa, paso 2. Los valores nunca se imprimen.` |
| `secrets_ops_fact` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_fact: deploy_secrets` | `secrets_ops.read secrets_ops_fact: deploy_secrets Salida: deploy_secrets.ocp_token y deploy_secrets.jfrog_repo, paso 2` |
| `strategy_deploy_k8s_secrets_backend_options` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_backend_options: cyberark: ccp_url: https://cyberark.example.com validate_certs: true` | `secrets_ops.read Mismas opciones, paso 2. El token del gestor no va aquí.` |
| `ocp_token / k8s_ops_token` Credencial AAP / gestor de secretos | `—` | `—` | `CyberArk devuelve el token a secrets_ops.read; AAP inyecta la autenticación de CyberArk.` | `El playbook no la declara.` | `k8s_ops_token: {{ deploy_secrets.ocp_token }} (secreto)` | `k8s_ops.connect k8s_ops_auth: token k8s_ops_token: (secreto) paso 8` |
| Variables que arma la estrategia (prefijos atómicos) | | | | | | |
| `file_ops_dest` La elige la estrategia | `—` | `—` | `—` | `—` | `file_ops_dest: /tmp/strategy-deploy-k8s/app-demo/manifests.tar.gz` | `file_ops.download file_ops_dest: /tmp/strategy-deploy-k8s/app-demo/manifests.tar.gz paso 4; archive_ops.extract extrae en extraido/ paso 5` |
| `file_ops_paths / file_ops_patterns` classify usa file_ops.find | `—` | `—` | `—` | `—` | `file_ops_paths: [/tmp/strategy-deploy-k8s/app-demo] file_ops_patterns: [*.yml, *.yaml]` | `file_ops.find (lo llama classify) file_ops_paths: [/tmp/strategy-deploy-k8s/app-demo] file_ops_patterns: [*.yml, *.yaml] paso 7` |
| `k8s_ops_src` Lo arma la estrategia | `—` | `—` | `—` | `—` | `k8s_ops_src: /tmp/strategy-deploy-k8s/app-demo` | `k8s_ops.classify k8s_ops_src: /tmp/strategy-deploy-k8s/app-demo paso 7 Después, apply puede usar k8s_ops_src o k8s_ops_definition con cada manifiesto, paso 11.` |
| `k8s_ops_classified` Salida de classify | `—` | `—` | `—` | `—` | `Lo deja classify; la estrategia lo lee para apply, info y rollout.` | `k8s_ops.classify k8s_ops_classified: demo: config: [] service: [] workload: [deployment.yml] route: [] paso 7 (salida)` |
| `k8s_ops_flavor / k8s_ops_auth` Variables del entorno | `—` | `—` | `—` | `—` | `k8s_ops_flavor: openshift k8s_ops_auth: token` | `k8s_ops.connect k8s_ops_flavor: openshift k8s_ops_auth: token paso 8` |
| `k8s_ops_connection` Salida de k8s_ops.connect | `—` | `—` | `—` | `—` | `Lo deja connect; se reusa en info, apply, rollout y rollback.` | `k8s_ops.connect (salida) k8s_ops_connection: (dict de sesión) Entrada de info, apply, rollout_restart, rollout_status y rollback pasos 8, 10, 11, 12, 13 y 14` |
| `k8s_ops_kind / k8s_ops_name / k8s_ops_save_as` Sale de k8s_ops_classified | `—` | `—` | `—` | `—` | `k8s_ops_kind: Deployment k8s_ops_name: app-demo k8s_ops_save_as: k8s_app_anterior` | `k8s_ops.info k8s_ops_kind: Deployment k8s_ops_name: app-demo k8s_ops_namespace: demo k8s_ops_save_as: k8s_app_anterior paso 10` |
| `k8s_ops_definition / k8s_ops_state` Sale de los manifiestos | `—` | `—` | `—` | `—` | `k8s_ops_src o k8s_ops_definition: /tmp/strategy-deploy-k8s/app-demo/deployment.yml k8s_ops_state: present` | `k8s_ops.apply k8s_ops_src: /tmp/strategy-deploy-k8s/app-demo/deployment.yml k8s_ops_namespace: demo k8s_ops_state: present k8s_ops_connection: (sesión) paso 11` |
| `k8s_ops_wait_timeout` Variables del entorno | `—` | `—` | `—` | `—` | `k8s_ops_wait_timeout: 600` | `k8s_ops.rollout_status k8s_ops_name: app-demo k8s_ops_namespace: demo k8s_ops_wait_timeout: 600 paso 13` |
| `k8s_ops.rollout_restart (vars)` Lo arma la estrategia | `—` | `—` | `—` | `—` | `En este ejemplo no se llama. Solo si hay ConfigMap sin workload y el flag es true.` | `k8s_ops.rollout_restart k8s_ops_name: app-demo k8s_ops_namespace: demo k8s_ops_connection: (sesión) paso 12 (omitido aquí)` |
| `k8s_ops_container / k8s_ops_previous_image` Salida de k8s_ops.info | `—` | `—` | `—` | `—` | `Las lee del fact k8s_app_anterior si el job entra en Rescue.` | `k8s_ops.rollback k8s_ops_name: app-demo k8s_ops_namespace: demo k8s_ops_container: app-demo k8s_ops_previous_image: (imagen anterior, la dejó info) paso 14 (solo si falla)` |
| Registro del despliegue (deploy_record) | | | | | | |
| `deploy_record_app` Desde app_name | `app_name: app-demo` | `app_name: app-demo` | `extra_vars.json app_name: app-demo` | `Sin vars: en el playbook. El rol lee app_name por su nombre.` | `app_name: app-demo → deploy_record_app: app-demo` | `deploy_record.start / .finish deploy_record_app: app-demo pasos 3 y 15` |
| `deploy_record_version` Versión del paquete (URL) | `No es un campo del JSON. Se deduce de la versión del paquete (1.4.2 en artifact_url).` | `—` | `—` | `El playbook no la declara.` | `deploy_record_version: 1.4.2` | `deploy_record.start / .finish deploy_record_version: 1.4.2 pasos 3 y 15` |
| `deploy_record_artifact_checksum` Desde artifact_sha256 | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `extra_vars.json artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `Sin vars: en el playbook. El rol lee artifact_sha256 por su nombre.` | `deploy_record_artifact_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `deploy_record.start / .finish deploy_record_artifact_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890 pasos 3 y 15` |
| `deploy_record_strategy / stack / environment` Variables del entorno | `—` | `—` | `vars/deploy-k8s/dev.yml: strategy_deploy_k8s_strategy / stack / environment` | `extra_vars` | `deploy_record_strategy: rolling deploy_record_stack: deploy-k8s deploy_record_environment: dev` | `deploy_record.start / .finish deploy_record_strategy: rolling deploy_record_stack: deploy-k8s deploy_record_environment: dev pasos 3 y 15` |
| `deploy_record_facts_dir / log_dir` Variables del entorno | `—` | `—` | `—` | `—` | `deploy_record_facts_dir: /tmp/facts deploy_record_log_dir: /tmp/records` | `deploy_record.start / .finish deploy_record_facts_dir: /tmp/facts deploy_record_log_dir: /tmp/records pasos 3 y 15` |
| `deploy_record_result` Lo define el block / rescue | `—` | `—` | `—` | `—` | `ok si el block terminó bien; failed si entró al rescue.` | `deploy_record.finish deploy_record_result: ok (o failed) paso 15` |
| `strategy_deploy_k8s_render_manifests` | Booleano obligatorio en variables del entorno | vars/deploy-k8s/<env>.yml | Disponible en EE | Pasa a estrategia | Evalúa el flag | Paso 6: true ejecuta k8s_ops.render_manifests; false lo omite |
| `strategy_deploy_k8s_cluster` | — | — | vars/deploy-k8s/dev.yml: demo | extra_vars | Identificador del clúster | Paso 8: k8s_ops.connect → k8s_ops_cluster |
| `strategy_deploy_k8s_environment` | — | — | vars/deploy-k8s/dev.yml: dev | extra_vars | Selecciona values-dev.yaml y deploy_record_environment | Pasos 6 y 3/15: render_manifests y deploy_record |
| `strategy_deploy_k8s_flavor / strategy_deploy_k8s_auth` | — | — | vars/deploy-k8s/dev.yml: openshift / token | extra_vars | Pasa los valores | Paso 8: k8s_ops_flavor / k8s_ops_auth |
| `AppID / certificado y clave de cliente` | — | Credencial AAP | AAP inyecta AppID y, si aplica, certificado y clave de cliente sin valores en el JSON | Disponibles en el EE | Autenticación ante CyberArk | Paso 2: entrada de secrets_ops.read |
| `secrets_ops_warn_before_days` | — | — | Variables del entorno | Disponible al rol | strategy_deploy_k8s_secrets_warn_before_days: 7 | Paso 2: umbral de WARN_SECRET_EXPIRING; aviso a deploy_record paso 3 |
| `deploy_secrets.jfrog_repo.username / deploy_secrets.jfrog_repo.access_token` | — | — | CyberArk resuelve en memoria | La estrategia recibe el fact | Salida de secrets_ops.read paso 2 | Paso 4: file_ops.download_auth → file_ops_url_username / file_ops_url_password |
| `ERR_SECRET_MISSING / ERR_SECRET_EXPIRED / WARN_SECRET_EXPIRING / expiry_unknown` | — | — | Diagnóstico sin valores secretos | — | Salida de secrets_ops.read paso 2 | Errores detienen; expiry_unknown indica vencimiento desconocido; WARN_SECRET_EXPIRING se registra en deploy_record paso 3 |
| `Preflight: target / app_name / namespace / artifact_url / artifact_sha256 / k8s_manifest_kinds` | Obligatorios | extra_vars | JSON disponible | target selecciona hosts | Paso 1 valida los seis | Salida: continúa o falla indicando el parámetro |
| `secrets_ops_backend_options.cyberark.ccp_url / artifact_url / strategy_deploy_k8s_api_url` | artifact_url | extra_vars | Opciones de CyberArk y archivo del entorno | Disponibles a estrategia | Paso 1 comprueba bóveda y repositorio :443 y API :6443, o puerto explícito | Salida: continúa o falla indicando host:puerto |
| `secrets_ops_backend_options.cyberark: app_id / validate_certs / timeout / client_cert / client_key / reason` | — | Credencial AAP | AppID y certificado/clave si aplica; opciones del backend | Disponibles a estrategia | Opciones de lectura CyberArk; certificado y reason opcionales | Paso 2: secrets_ops.read |
| `https_proxy / no_proxy / SSL_CERT_FILE` | — | Configuración EE | Entorno y CA corporativa | Disponibles al proceso | Conectividad y confianza TLS | Pasos 1, 2, 4 y 8 según corresponda |
| `k8s_ops_chart_ref / k8s_ops_values_files / k8s_ops_release_values` | — | — | Helm v3 en EE | — | Chart charts/k8s-app/; values-<env>.yaml y release_values explícitos | Paso 6: k8s_ops.render_manifests |
| `k8s_ops_release_name / k8s_ops_release_namespace / k8s_ops_render_dir / k8s_ops_render_checksums` | app_name / namespace | extra_vars | Disponibles al rol | Pasa a estrategia | Nombre desde app_name; namespace desde namespace; salida renderizado/ | Paso 6: render_manifests; checksums de salida; paso 7 classify |
| `k8s_ops_reject_jinja` | — | — | — | — | true | Paso 7: k8s_ops.classify rechaza marcadores |
| `k8s_app_anterior` | — | — | — | — | Salida de k8s_ops.info paso 10 | Paso 14: rollback → k8s_ops_container / k8s_ops_previous_image |
| `k8s_ops_force_conflicts` | — | — | — | — | true al revertir | Paso 14: k8s_ops.apply para reversión |
| `deploy_record_ship_url / deploy_record_log_max_bytes / deploy_record_log_keep` | — | — | Configuración de estrategia | Disponible al rol | Envío opcional y rotación por tamaño | Paso 15: deploy_record.finish |
| `strategy_deploy_k8s_result` | — | — | — | Salida publicada | Resultado de la estrategia | Paso 15: salida de la estrategia |

Las rutas `deploy_record_facts_dir` y `deploy_record_log_dir` se detallan en [Qué escribe deploy_record](#deploy-record-archivos): en dev.yml son /tmp/facts y /tmp/records; la sección muestra otras rutas como ejemplo.

### El playbook que recibe esas variables

`target` selecciona localhost o un host del inventario en el playbook y el preflight lo valida en el paso 1. El resto llega al rol con los mismos nombres, directamente desde las extra_vars: el playbook mínimo no declara `vars`. Las extra_vars son globales y pisan group_vars, host_vars y los valores del rol.

### deploy-k8s.yml

```yaml
# deploy-k8s.yml
- name: Desplegar manifiestos Kubernetes
  hosts: "{{ target }}"
  gather_facts: false
  roles:
    - strategy_deploy_k8s
```

### Cómo llegan las variables

```yaml
# El playbook no define vars ni vars_files.
# En AAP, combina el archivo del entorno con los atributos del despliegue
# en extra_vars; los atributos del despliegue prevalecen.
# Las extra_vars pisan a group_vars, host_vars y a los valores del rol.
# Con gathering = explicit en ansible.cfg no hace falta gather_facts.
```

Ejemplo completo desde el directorio de trabajo `ansible-platform/`:

```text
ansible-platform/
├── ansible.cfg
├── playbooks/deploy-k8s.yml
├── inventories/dev/hosts.yml
├── inventories/dev/host_vars/control-node.yml
├── vars/deploy-k8s/dev.yml
├── vars/deploy-k8s/values-dev.yaml
├── roles/
└── charts/k8s-app/
```

Contenido de `playbooks/deploy-k8s.yml`:

```yaml
---
- name: Desplegar manifiestos Kubernetes
  hosts: "{{ target }}"
  gather_facts: false
  roles:
    - strategy_deploy_k8s
```

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del golden path deploy-k8s: solo el control node, que se ejecuta a sí mismo en local.
# Extracto de inventories/dev/hosts.yml de ansible-platform; los nodos gestionados no participan.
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

Contenido de `vars/deploy-k8s/dev.yml`:

```yaml
---
target: localhost
app_name: app-demo
namespace: demo  # noqa: var-naming[no-reserved] -- contrato del Job Template
artifact_url: https://artifacts.example.com/app-demo.tar.gz
k8s_manifest_kinds: [Deployment]
artifact_sha256: '0000000000000000000000000000000000000000000000000000000000000000'
strategy_deploy_k8s_cluster: demo
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_api_url: https://api.example.com:6443
strategy_deploy_k8s_auth: token
strategy_deploy_k8s_work_dir: /tmp
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets_fallback: []
strategy_deploy_k8s_secrets_backend_options:
  cyberark:
    pvwa_url: https://pvwa.example.com
    username_env: CYBERARK_PVWA_USERNAME
    password_env: CYBERARK_PVWA_AUTH
    auth_type: cyberark
    concurrent_session: false
    ccp_url: https://cyberark.example.com
    app_id: "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}"
    validate_certs: true
    timeout: 30
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: "Safe=OCP-DEV;Object=sa-deploy-app-demo"
strategy_deploy_k8s_secrets: [ocp_token]
strategy_deploy_k8s_render_manifests: false
strategy_deploy_k8s_lock_dir: /tmp
strategy_deploy_k8s_lock_host: localhost
strategy_deploy_k8s_lock_stale_seconds: 3600
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_stack: deploy-k8s
strategy_deploy_k8s_strategy: rolling
strategy_deploy_k8s_facts_dir: /tmp/facts
strategy_deploy_k8s_record_dir: /tmp/records
strategy_deploy_k8s_wait_timeout: 600
strategy_deploy_k8s_restart_targets: []
strategy_deploy_k8s_token_check: true
strategy_deploy_k8s_token_min_days: 15
strategy_deploy_k8s_token_duration: 2592000
strategy_deploy_k8s_token_serviceaccount:
  namespace: demo
  name: despliegue

k8s_restart_after_config: false
strategy_deploy_k8s_secrets_warn_before_days: 7
```

El archivo `vars/deploy-k8s/dev.yml`, pasado con `-e`, aporta los siete atributos del despliegue (`target`, `app_name`, `namespace`, `artifact_url`, `artifact_sha256`, `k8s_manifest_kinds` y `k8s_restart_after_config`) y las variables de estrategia para clúster, CyberArk, lock, directorios, registro, token y renderizado. El inventario define `ansible_connection: local` para `control-node`; `localhost` es el host implícito de Ansible, que también usa conexión local y no carga ese archivo de host. El nodo de control local ejecuta el playbook. El EE recibe `CYBERARK_APP_ID`, `CYBERARK_PVWA_USERNAME` y `CYBERARK_PVWA_AUTH` mediante el entorno o la credencial de AAP.

La configuración usa CyberArk CCP con backend `cyberark`, lista de respaldo vacía y las opciones `ccp_url`, `app_id` desde el entorno, `validate_certs` y `timeout`. La lista solicita `ocp_token` y el mapa indica su ruta Safe/Object. Si el CCP exige mTLS, añade `client_cert` y `client_key` juntos; son opcionales y el archivo publicado no los incluye. Los valores secretos no se escriben en archivos: `secrets_ops.read` los obtiene de CyberArk CCP durante la ejecución con el AppID y la ruta Safe/Object. La lectura se realiza por CCP y, al renovar el token próximo a vencer, la escritura se realiza por PVWA en la misma cuenta de origen.

Para descargar con autenticación desde JFrog Artifactory, sustituye la lista y el mapa en `vars/deploy-k8s/dev.yml` por:

```yaml
strategy_deploy_k8s_secrets: [ocp_token, jfrog_repo]
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: "Safe=OCP-DEV;Object=sa-deploy-app-demo"
  jfrog_repo:
    path: "Safe=ARTIFACTS;Object=jfrog-ro-app-demo"
    fields: [username, access_token]
```

El usuario y `access_token` no se escriben en archivos: CyberArk los devuelve. Con `jfrog_repo` presente el paso 4 usa `file_ops.download_auth`; sin él usa `file_ops.download`.

Reemplaza por datos reales `ccp_url`, `strategy_deploy_k8s_api_url`, `artifact_url`, `artifact_sha256` (SHA-256 real del paquete), las rutas Safe/Object y `CYBERARK_APP_ID`. Desde `ansible-platform/`, exporta un AppID autorizado en CCP y ejecuta:

```bash
export CYBERARK_APP_ID=app-demo-ccp
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```

Para renderizar con Helm, cambia en `vars/deploy-k8s/dev.yml` a `strategy_deploy_k8s_render_manifests: true` y usa un paquete como `.../1.4.2/values.tar.gz` que contenga `values-dev.yaml` en su raíz. Tras extraerlo, el código lee `extraido/values-{{ strategy_deploy_k8s_environment }}.yaml` (con el entorno `dev`, `values-dev.yaml`) y renderiza `charts/k8s-app`. `k8s_manifest_kinds` debe declarar exactamente los kinds renderizados; con el archivo publicado, `helm template` produce solo `Deployment`. El siguiente archivo publicado muestra el contenido que va dentro del paquete:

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

En AAP, configura el Job Template con el playbook, inventario, credenciales y variables. El adaptador recibe la URL HTTPS desde las variables del entorno y la autenticación desde el gestor de secretos; devuelve una conexión usada para consultar, aplicar y verificar los objetos. El resultado de la estrategia se publica en `strategy_deploy_k8s_result`.

### Inventario: el alias y la conexión

El valor de `target` tiene que ser `localhost` o un host definido en el inventario. El inventario publicado define `control-node` y su conexión local; `localhost` implícito usa conexión local. Las variables de estrategia están en `vars/deploy-k8s/dev.yml`.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del golden path deploy-k8s: solo el control node, que se ejecuta a sí mismo en local.
# Extracto de inventories/dev/hosts.yml de ansible-platform; los nodos gestionados no participan.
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

La prioridad crece desde los valores del rol, `group_vars` y `host_vars` hasta las `extra_vars`. Consulta el [mapa de variables por capa](#mapeo) para sus orígenes y destinos.

<a id="estrategia"></a>
## La estrategia, paso a paso

El paso 6 es `k8s_ops.render_manifests` (opcional): se ejecuta solo con `strategy_deploy_k8s_render_manifests: true`; con `false`  se omite y `classify` lee `extraido/`. Con el renderizado opcional desactivado, los manifiestos descargados deben ser artefactos finales, generados antes del despliegue. Resuelve las diferencias entre entornos en CI con overlays de kustomize o `helm template` y verifica el artefacto mediante SHA-256. Ansible aplica los manifiestos finales; rechaza cualquier marcador sin resolver, como `{{ }}`, `${ }` o `<...>`, antes de consultar o aplicar objetos en el clúster.

**Secuencia de despliegue y recuperación**

```mermaid
flowchart LR
 A["Job Template"] --> B["playbook"] --> C["preflight, secrets y deploy_record.start"] --> D["descargar y extraer"] --> E["6. k8s_ops.render_manifests (opcional)"] --> F["clasificar y validar"] --> G["conectar y dry-run"] --> H["aplicar"] --> I["verificar rollout"] --> J["always: limpieza y deploy_record.finish"]
 D & E & F & G & H & I -->|"si falla"| K["rescue: restaurar cuando corresponda"] --> J
```

`strategy_deploy_k8s` aplica los manifiestos del paquete. Las piezas de la estrategia son `secrets_ops.read` (adaptador de gestor de secretos), `k8s_ops.classify`, `k8s_ops.rollout_restart` y el propio rol de estrategia.

strategy_deploy_k8s: flujo con block, rescue y always

**strategy_deploy_k8s: flujo con block, rescue y always**

```mermaid
flowchart TD
 A["1. preflight: parámetros y conectividad"] --> B["2. secrets_ops.read: credenciales y validación"] --> C["3. deploy_record.start"] --> D["4. file_ops.download / download_auth: descarga y SHA-256"] --> E["5. archive_ops.extract: extraido/"] --> F{"¿strategy_deploy_k8s_render_manifests?"}
 F -->|"true"| G["6. k8s_ops.render_manifests (opcional): renderizado/"] --> H["7. k8s_ops.classify: rechaza marcadores sin resolver, exige kinds exactos y clasifica antes de conectar"]
 F -->|"false: omitir"| H
 H --> I["8. k8s_ops.connect: token, conexión y permisos"] --> J["9. dry-run server-side"] --> K["10. k8s_ops.info: guarda estado"] --> L["11. k8s_ops.apply"] --> M{"¿ConfigMap sin workload y flag true?"}
 M -->|"Sí"| N["12. k8s_ops.rollout_restart"] --> O["13. k8s_ops.rollout_status"]
 M -->|"No, hay workload"| O
 M -->|"No hay workload ni restart"| Q["15. always: file_ops.delete y deploy_record.finish"]
 O --> Q
 D & E & G & H & I & J & K & L & N & O -->|"si falla"| P["14. rescue: rollback / apply del estado guardado"] --> Q
```

**Pasos de strategy_deploy_k8s**

| Paso | Tarea | Qué hace | Si falla |
| --- | --- | --- | --- |
| 1 | Preflight | Valida los parámetros obligatorios del JSON y comprueba con timeouts cortos la conectividad desde el Execution Environment a la bóveda y al repositorio (host:443) y a la API (host:6443). Consulta [Preflight de conectividad](#preflight-conectividad). | Falla rápido indicando el parámetro o host:puerto, sin tocar la bóveda ni cargar credenciales. |
| 2 | `secrets_ops.read` | Lee en bloque todas las credenciales declaradas y valida faltantes y vencimiento. | Falla rápido antes de descargar o tocar el destino. |
| 3 | `deploy_record.start` | Abre el registro y lee la versión anterior del fact local. | Detiene la ejecución; no se aplicó nada y no hay que revertir. |
| 4 | `file_ops.download` / `file_ops.download_auth` | Sin jfrog_repo, descarga sin credenciales con `file_ops.download`, usando solo `artifact_url` y `artifact_sha256`. Si el repositorio exige autenticación, usa `file_ops.download_auth` con `deploy_secrets.jfrog_repo`. Consulta [Descarga de artefactos](#descarga-artefactos). | Pasa a rescue. |
| 5 | `archive_ops.extract` | Extrae el tar.gz en `extraido/`. | Pasa a rescue. |
| 6 | `k8s_ops.render_manifests` (opcional) | Solo con `strategy_deploy_k8s_render_manifests: true`, renderiza el Golden Chart `charts/k8s-app/` con los valores externos `values-<env>.yaml` mediante `kubernetes.core.helm_template` y escribe los YAML finales en `renderizado/`. Con `false`  se omite y classify lee `extraido/`. Consulta [Renderizado opcional con Helm](#render-helm). | Pasa a rescue. |
| 7 | `k8s_ops.classify` | Antes de conectar al clúster, valida los YAML finales de `extraido/` o `renderizado/` según el flag y, con `k8s_ops_reject_jinja: true`, lista los YAML con `file_ops.find`, rechaza marcadores Jinja (`{{`, `{%`, `{#`) y archivos que no son UTF-8 válido, exige YAML legible con metadatos válidos, exige coincidencia exacta con los kinds declarados y valida el catálogo permitido (Secret, ConfigMap, Service, Deployment, StatefulSet, Route y HorizontalPodAutoscaler), `apiVersion`, `name` y `namespace`, rechaza duplicados y placeholders sin resolver (`${...}`, `<...>`), y agrupa por namespace y kind. Consulta [Validación completa de manifiestos](#validacion-manifiestos). | Si falla cualquier comprobación, pasa a rescue antes de conectar al clúster. |
| 8 | `k8s_ops.connect` | Después de classify, comprueba el token y valida la conexión y los permisos en el namespace. | Pasa a rescue; no se aplicó nada. |
| 9 | dry-run server-side (`kubernetes.core.k8s` en check mode) | Después de conectar y antes de `apply`, envía cada objeto clasificado a la API. El clúster valida esquema y políticas de admisión sin modificar objetos. Consulta [Dry-run server-side](#dry-run). | Pasa a rescue antes de aplicar objetos. |
| 10 | `k8s_ops.info` | Guarda el estado actual de cada objeto para revertir. | Pasa a rescue. |
| 11 | `k8s_ops.apply` | Aplica config, service, workload y route en ese orden y en el namespace de destino. | Pasa a rescue. |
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
* Cada despliegue agrega una línea JSON con la versión intentada, el resultado (`ok`, `fallido` o `rollback`), la fecha y los orígenes de los secretos (nunca los valores).
* De forma opcional envía esa misma línea a un colector (`deploy_record_ship_url`).
* Rota por tamaño: `deploy_record_log_max_bytes` y `deploy_record_log_keep`.

<a id="validacion-manifiestos"></a>
## Validación completa de manifiestos

La validación ocurre en dos momentos: una validación local de los archivos antes de conectar al clúster y un dry-run en el servidor después de conectar y antes de aplicar.

<a id="validacion-classify"></a>
### Validación local en `k8s_ops.classify`

Ejecuta `k8s_ops` con `tasks_from: classify` y `k8s_ops_reject_jinja: true` sobre la carpeta de manifiestos, después de extraer el artefacto y antes de conectar al clúster. `classify` lista todos los archivos `*.yml` y `*.yaml`, incluidos los de subdirectorios, con `file_ops.find` y aplica estas comprobaciones:

| Comprobación | Pieza de `k8s_ops` | Qué exige | Si falla |
| --- | --- | --- | --- |
| Marcadores Jinja y codificación | `classify_jinja.yml` con el filtro `jinja_marker` de `classify_metadata.py` | Ningún YAML contiene `{{`, `{%` ni `{#`, y todos los archivos son UTF-8 válido. El mensaje indica el archivo sin revelar su contenido. | Detiene la ejecución antes de conectar al clúster. |
| Sintaxis YAML y metadatos | `classify_file.yml` | Cada archivo es YAML legible y cada documento tiene metadatos válidos. | Detiene la ejecución antes de conectar al clúster. |
| Contenido de cada documento | `classify_document.yml` | `kind` permitido; `apiVersion` correspondiente al `kind`; `metadata.name` y `metadata.namespace` válidos; sin objetos duplicados por namespace, kind y nombre; campos con los tipos esperados. | Detiene la ejecución antes de conectar al clúster. |
| Placeholders sin resolver | `classify` | Ningún YAML contiene placeholders sin resolver con la forma `${...}` o `<...>`. | Detiene la ejecución antes de conectar al clúster. |
| Paquete y tipos declarados | `classify` | El paquete contiene manifiestos y sus kinds coinciden exactamente con los declarados en `k8s_manifest_kinds`. | Detiene la ejecución antes de conectar al clúster. |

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

Descarga el paquete desde `artifact_url` con el rol atómico `file_ops`. La entrada que se usa depende de si el repositorio de artefactos exige autenticación.

| Entrada de `file_ops` | Módulo | Autenticación | Integridad | Cuándo se usa |
| --- | --- | --- | --- | --- |
| `tasks_from: download` | `ansible.builtin.get_url` | Sin autenticación; URL de acceso anónimo. | `artifact_sha256` obligatorio. | Repositorios que permiten lectura anónima. |
| `tasks_from: download_auth` | `ansible.builtin.get_url` | Credencial obligatoria: usuario y token de acceso desde CyberArk. | `artifact_sha256` obligatorio. | Repositorios que exigen autenticación. |

```yaml
- name: Strategy_deploy_k8s | Descargar artefacto autenticado
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download_auth
  vars:
    file_ops_url: "{{ artifact_url }}"
    file_ops_checksum: "sha256:{{ artifact_sha256 }}"
    file_ops_dest: "{{ __strategy_deploy_k8s_dir }}/paquete.tar.gz"
    file_ops_url_username: "{{ deploy_secrets.jfrog_repo.username }}"
    file_ops_url_password: "{{ deploy_secrets.jfrog_repo.access_token }}"
  no_log: true
```

En `download_auth`, la credencial llega desde `deploy_secrets.jfrog_repo`; nunca va en el JSON ni en el repositorio. Toda tarea que recibe la credencial lleva `no_log: true`. Si el SHA-256 no coincide, el job falla antes de extraer el paquete.

Sin `jfrog_repo` en `strategy_deploy_k8s_secrets`, usa `file_ops.download` sin credenciales, con `artifact_url` y `artifact_sha256`. Si JFrog Artifactory exige autenticación, agrega `jfrog_repo` a `strategy_deploy_k8s_secrets` y `strategy_deploy_k8s_secrets_map`; `secrets_ops.read` resuelve esa credencial junto con `ocp_token` en el paso 2 y el paso 4 usa `file_ops.download_auth`.

<a id="conectividad"></a>
## Conectividad desde el Execution Environment

El playbook corre con conexión local dentro del contenedor del Execution Environment, ya sea en un nodo de ejecución de AAP o en un pod de un container group. Todo el tráfico saliente sale desde ese contenedor: la lectura hacia la bóveda CyberArk y la descarga hacia el repositorio de artefactos por el puerto 443 y las operaciones hacia la API del clúster por el puerto 6443.

<a id="preflight-conectividad"></a>
### Preflight de conectividad

Ejecuta el preflight como paso 1 de `strategy_deploy_k8s`, antes de tocar la bóveda o cargar credenciales en memoria. Valida los parámetros obligatorios del JSON y comprueba con timeout corto la bóveda CyberArk y el repositorio (`host:443`) y la API del clúster (`host:6443`). Si falta un parámetro o un destino no responde, falla rápido e identifica el parámetro o `host:puerto`.

```yaml
- name: Validar cada parámetro obligatorio del JSON
  ansible.builtin.assert:
    that:
      - item in vars and vars[item] is not none
      - vars[item] | string | length > 0
    fail_msg: "Falta el parámetro obligatorio: {{ item }}"
  loop: [target, app_name, namespace, artifact_url, artifact_sha256, k8s_manifest_kinds]

- name: Comprobar conectividad desde el Execution Environment
  ansible.builtin.wait_for:
    host: "{{ item.host }}"
    port: "{{ item.port }}"
    timeout: 5
    state: started
  register: __strategy_deploy_k8s_preflight
  failed_when: false
  loop:
    - {host: "{{ secrets_ops_backend_options.cyberark.ccp_url | urlsplit('hostname') }}", port: "{{ secrets_ops_backend_options.cyberark.ccp_url | urlsplit('port') }}"}
    - {host: "{{ artifact_url | urlsplit('hostname') }}", port: "{{ artifact_url | urlsplit('port') }}"}
    - {host: "{{ strategy_deploy_k8s_api_url | urlsplit('hostname') }}", port: "{{ strategy_deploy_k8s_api_url | urlsplit('port') }}"}
  loop_control:
    label: "{{ item.host }}:{{ item.port }}"

- name: Strategy_deploy_k8s | Fallar si un destino no responde
  ansible.builtin.assert:
    that:
      - item.msg is not defined
    fail_msg: "Sin conectividad: {{ item.item.host }}:{{ item.item.port }}"
  loop: "{{ __strategy_deploy_k8s_preflight.results }}"
  loop_control:
    label: "{{ item.item.host }}:{{ item.item.port }}"
```

<a id="checklist-conectividad"></a>
### Checklist de conectividad para redes segmentadas

Completa este checklist antes de desplegar en redes segmentadas. Ejecuta cada prueba desde un contenedor con la imagen del Execution Environment, en el mismo nodo de ejecución o container group que usa el Job Template.

| Prerrequisito | Prueba | Sí / No | Si falla, solicita |
| --- | --- | --- | --- |
| La bóveda CyberArk resuelve y acepta conexiones desde el Execution Environment en `host:443`. | `getent hosts <host_boveda>` y `curl -sv --connect-timeout 5 https://<host_boveda>:443/` | ☐ Sí ☐ No | Al equipo de redes, DNS y CyberArk, resolución y acceso al host de la bóveda. |
| El DNS resuelve el host del repositorio de artefactos (JFrog Artifactory) y el host de la API del clúster. | `getent hosts <host_repositorio>` y `getent hosts <host_api>` | ☐ Sí ☐ No | Al equipo de redes o DNS, la resolución de ambos hosts desde la red de los nodos de ejecución. |
| El firewall, la NetworkPolicy de salida y el proxy corporativo permiten tráfico al puerto 443 del repositorio y al puerto 6443 de la API. Revisa `https_proxy` y `no_proxy` en el Job Template y en el Execution Environment. | `curl -sv --connect-timeout 5 https://<host_repositorio>:443/` y `curl -sv --connect-timeout 5 https://<host_api>:6443/version` | ☐ Sí ☐ No | Al equipo de redes, la apertura de salida hacia `<host_repositorio>:443` y `<host_api>:6443`, y la inclusión de ambos hosts en `no_proxy` si el proxy no debe interceptarlos. |
| La CA del repositorio de artefactos y la CA de la API del clúster están instaladas en la imagen del Execution Environment. Nunca desactives `validate_certs`. | `curl -sS -o /dev/null -w '%{http_code}\n' https://<host_repositorio>:443/` y `openssl s_client -connect <host_api>:6443 -verify_hostname <host_api> </dev/null \| grep 'Verify return code'` | ☐ Sí ☐ No | Al equipo de plataforma, la instalación de ambas CA en la imagen del Execution Environment. |
| La credencial de solo lectura del repositorio de artefactos está configurada en AAP, cuando se usa `download_auth`. | `curl -sS -o /dev/null -w '%{http_code}\n' -u <usuario>:<password> <artifact_url>` debe responder `200`. | ☐ Sí ☐ No | Al equipo de AAP, una credencial de solo lectura del repositorio asociada al Job Template. |
| El token de la ServiceAccount con permisos mínimos está configurado en AAP. | `curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer <token>" https://<host_api>:6443/apis` debe responder `200`. | ☐ Sí ☐ No | Al administrador del clúster, una ServiceAccount con permisos mínimos en el namespace de destino, y al equipo de AAP, su token como credencial del Job Template. |

<a id="manifiesto-renderizado"></a>
## Por qué el manifiesto llega renderizado

Con `strategy_deploy_k8s_render_manifests: false`, recibe manifiestos ya renderizados, generados en CI antes del despliegue. Ansible los valida y los aplica tal como llegan.

| Principio | Qué garantiza | Referencia |
| --- | --- | --- |
| Build once, deploy many | El mismo artefacto se promueve entre ambientes sin reconstruirse ni modificarse. | [The Twelve-Factor App: Build, release, run](https://12factor.net/build-release-run) |
| Inmutabilidad y auditabilidad | Lo revisado y aprobado es exactamente lo que se aplica. Los principios OpenGitOps exigen un estado declarativo, versionado e inmutable. | [Patrón de manifiestos renderizados](https://akuity.io/blog/the-rendered-manifests-pattern), [OpenGitOps](https://opengitops.dev/), [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Trazabilidad por SHA-256 | `artifact_sha256` identifica exactamente el paquete aplicado y permite verificar la integridad y la procedencia del artefacto. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Reproducibilidad y rollback | Un rollback vuelve a un artefacto anterior exacto, identificado por su SHA-256. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Idempotencia | Sin lógica de plantillas en el despliegue, aplicar el mismo paquete dos veces produce el mismo resultado, y los diffs y el dry-run comparan manifiestos finales. | [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Separación de responsabilidades | CI renderiza con overlays de kustomize o con `helm template` y publica el paquete; el despliegue solo lo valida y lo aplica. | [Kustomize](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/), [helm template](https://helm.sh/docs/helm/helm_template/) |

<a id="render-helm"></a>
## Renderizado opcional con Helm (k8s_ops.render_manifests)

El renderizado con Helm es un paso opcional integrado en el flujo de tareas del golden path de `strategy_deploy_k8s`, controlado por `strategy_deploy_k8s_render_manifests` (booleano obligatorio en las variables del entorno). Con `true`, la estrategia ejecuta la tarea atómica `k8s_ops.render_manifests` después de `archive_ops.extract` y entrega `renderizado/` a `k8s_ops.classify`. Con `false`, omite el paso y `classify` lee los manifiestos ya renderizados de `extraido/`.

<a id="render-transporte"></a>
### Transporte y contenido del paquete

Usa el mismo transporte: `artifact_url` y `artifact_sha256` de un `.tar.gz`, descargado con `file_ops` (`download` o `download_auth`) y extraído con `archive_ops` (`extract`).

| `strategy_deploy_k8s_render_manifests` | Contenido del `.tar.gz` | Entrada de `classify` |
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
│   └── strategy_deploy_k8s/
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

<a id="render-capas"></a>
### Capas de valores

`helm template` combina las capas en este orden; cada capa pisa los valores de la anterior:

1. `charts/k8s-app/values.yaml`: archivo vacío (`{}`).
2. `values-<env>.yaml`: valores del ambiente (`dev`, `qa`, `prod`) aportados por el paquete.
3. Tag o digest inmutable de la imagen del release, inyectado en el despliegue.

El resultado combinado se valida contra `values.schema.json` antes de generar los manifiestos.

<a id="render-implementacion"></a>
### Implementación en los roles atómicos

Implementa el renderizado en `roles/k8s_ops/tasks/render_manifests.yml` con el módulo nativo `kubernetes.core.helm_template`, sin scripts propios ni tareas `command` o `shell`, y declara sus parámetros en `meta/argument_specs.yml` de `k8s_ops`.

`strategy_deploy_k8s` ejecuta la tarea `Strategy_deploy_k8s | Renderizar manifiestos` después de extraer el artefacto y antes de `classify`, solo cuando `strategy_deploy_k8s_render_manifests` es `true`:

```yaml
- name: Strategy_deploy_k8s | Renderizar manifiestos
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: render_manifests
  vars:
    k8s_ops_chart_ref: "{{ playbook_dir }}/../charts/k8s-app"
    k8s_ops_values_files:
      - "{{ __strategy_deploy_k8s_dir }}/extraido/values-{{ strategy_deploy_k8s_environment }}.yaml"
    k8s_ops_release_name: "{{ app_name }}"
    k8s_ops_release_namespace: "{{ namespace }}"
    k8s_ops_render_dir: "{{ __strategy_deploy_k8s_dir }}/renderizado"
  when: strategy_deploy_k8s_render_manifests | bool
```

```yaml
# roles/k8s_ops/tasks/render_manifests.yml
- name: K8s_ops | Renderizar el Golden Chart con los valores del paquete
  kubernetes.core.helm_template:
    chart_ref: "{{ k8s_ops_chart_ref }}"
    values_files: "{{ k8s_ops_values_files }}"
    release_values: "{{ k8s_ops_release_values }}"
    release_name: "{{ k8s_ops_release_name }}"
    release_namespace: "{{ k8s_ops_release_namespace }}"
    output_dir: "{{ k8s_ops_render_dir }}"

- name: K8s_ops | Obtener el checksum de cada manifiesto renderizado
  ansible.builtin.stat:
    path: "{{ __k8s_ops_rendered_file }}"
    checksum_algorithm: sha256
  loop: "{{ __k8s_ops_rendered_files }}"
  loop_control:
    loop_var: __k8s_ops_rendered_file
  register: k8s_ops_render_checksums
```

La tarea escribe los YAML finales en `renderizado/`, registra el checksum del paquete de valores y de los manifiestos generados, y entrega `renderizado/` a `classify`. Desde ahí el flujo es el mismo: `classify` → `connect` → dry-run → `apply` → `rollback`.

<a id="helm-ee"></a>
### Binario Helm v3 en el Execution Environment

El binario Helm v3 solo es obligatorio cuando `strategy_deploy_k8s_render_manifests: true`. Instálalo al construir la imagen del Execution Environment, con versión fija y verificación de checksum SHA-256; nunca lo descargues durante la ejecución del job.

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

## Comprobación del token

* `secrets_ops.read` obtiene el token fresco en cada corrida, sin caché. `strategy_deploy_k8s` solo escribe en el gestor cuando renueva un token próximo a vencer: guarda el token nuevo en su cuenta de origen por PVWA.
* Si `k8s_ops.connect` recibe 401 o 403, realiza una única lectura fresca y reintenta la conexión. Si el destino sigue rechazando, falla con `ERR_AUTH_REJECTED` e identifica la clave lógica para verificar su rotación en la bóveda.
* Delega la rotación al gestor de secretos (CyberArk CPM o tokens efímeros) o a un Job Template separado de mantenimiento de credenciales.

## Recuperación ante fallos

1. Guarda la tarea y el mensaje del fallo.
2. Revierte los objetos aplicados **en orden inverso** (`revert_guarded.yml` → `revert.yml`): si el objeto existía antes, reaplica su estado previo limpio; si era nuevo, lo borra. Se usa `k8s_ops/apply` con `k8s_ops_force_conflicts: true`.
3. Resultado: `rollback` si se restauró todo; `rollback_fallido` si algún objeto no se pudo restaurar. Si no se había aplicado nada, queda `fallido`.
4. Termina con `fail` indicando tarea, mensaje y resultado. Si falló **antes** de conectar (por ejemplo, al validar o al clasificar) no hay objetos que revertir.

## Cierre de la ejecución

1. Publica `strategy_deploy_k8s_result`.
2. Borra el directorio temporal (`file_ops/delete`). Si la limpieza falla solo avisa.
3. Cierra el registro (`deploy_record/finish`) y suelta el lock (`lock_ops/release`). Si el cierre falla, igual suelta el lock y falla.

## Gestión de secretos con CyberArk


<a id="lectura-varias-credenciales"></a>
### Lectura de varias credenciales en una sola llamada

Agrega `jfrog_repo` solo cuando el repositorio exige autenticación; declara explícitamente `[ocp_token]` o `[ocp_token, jfrog_repo]` en las variables del entorno.

Cuando una estrategia de K8s, servidores, bases de datos o APIs requiere credenciales en más de un paso, declara todas en `strategy_deploy_k8s_secrets` y su mapa `strategy_deploy_k8s_secrets_map`. Resuélvelas en una única llamada a `secrets_ops.read` en el paso 2, con `no_log: true`, que deja un único fact en memoria `deploy_secrets`. Cada paso posterior consume solo su clave; no vuelve a llamar a la bóveda, salvo el reintento único de lectura fresca ante rechazo de autenticación. Si una credencial falta, carece de permiso o venció, el job falla en el paso 2 antes de descargar o tocar el destino.

El adaptador hace batch en una sola llamada HTTP si el backend lo soporta, por ejemplo CyberArk Conjur; con CyberArk CCP resuelve cada objeto en un bucle encapsulado en la misma tarea `secrets_ops.read`. Nunca dupliques tareas en la estrategia.

```yaml
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets: [ocp_token, jfrog_repo]
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: "Safe=OCP-DEV;Object=sa-deploy-app-demo"
  jfrog_repo:
    path: "Safe=ARTIFACTS;Object=jfrog-ro-app-demo"
    fields: [username, access_token]
```

En el paso 4, `file_ops.download_auth` consume `deploy_secrets.jfrog_repo.username` y `deploy_secrets.jfrog_repo.access_token`; en el paso 8, `k8s_ops.connect` consume `deploy_secrets.ocp_token`. El patrón escala a N secretos, por ejemplo credenciales de varias bases de datos, APIs o SSH en otras estrategias.

<a id="validacion-credenciales"></a>
### Validación fail-fast de credenciales y códigos de diagnóstico

Inmediatamente después de la lectura en el paso 2, inspecciona los secretos localmente en memoria sin registrar sus valores. Para el vencimiento toma la primera fuente disponible: claim `exp` de un JWT; `notAfter` de un certificado X.509; o atributo `expires_at` expuesto por el gestor. Un secreto opaco sin fecha, como usuario y contraseña o una API key sin `expires_at`, tiene estado `expiry_unknown`. Ante 401 o 403 de `file_ops.download_auth` o `k8s_ops.connect`, efectúa una única lectura fresca y reintenta una vez; si el destino sigue rechazando, informa `ERR_AUTH_REJECTED` con la clave lógica para verificar su rotación en la bóveda.

| Código | Cuándo | Paso | Acción | Mensaje de ejemplo (sin valores secretos) |
| --- | --- | --- | --- | --- |
| `ERR_SECRET_MISSING` | Falta, está vacío o no hay permiso en la bóveda. | 2 | Aborta con clave lógica y path. | `ERR_SECRET_MISSING: ocp_token, Safe=OCP-DEV;Object=sa-deploy-app-demo` |
| `ERR_SECRET_EXPIRED` | Vencimiento menor o igual a ahora. | 2 | Aborta con clave y fecha; solicita rotación en la bóveda, distinguiendo el fallo de credencial del artefacto o playbook. | `ERR_SECRET_EXPIRED: ocp_token venció 2026-01-01T00:00:00Z; requiere rotación en la bóveda` |
| `WARN_SECRET_EXPIRING` | Vence dentro de `secrets_ops_warn_before_days` (umbral definido en `strategy_deploy_k8s_secrets_warn_before_days`, por ejemplo 7 días). | 2 | Emite warning y conserva el aviso para registrarlo en `deploy_record` al abrirlo en el paso 3; no bloquea. | `WARN_SECRET_EXPIRING: ocp_token vence 2026-01-08T00:00:00Z` |
| `ERR_AUTH_REJECTED` | El destino responde 401 o 403 después de una lectura fresca y un reintento. | 4 u 8 | Aborta e identifica la clave rechazada para verificar su rotación. | `ERR_AUTH_REJECTED: jfrog_repo rechazado por el repositorio` |

### 1 Idea en una frase

El golden path lee por CCP y, al renovar un token próximo a vencer, lo escribe en su cuenta de origen por la API REST de PVWA.

**Lectura (CCP)**

* Módulo oficial `cyberark.pas.cyberark_credential` (colección `cyberark.pas` 1.0.40, versión fijada).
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
| `ccp_url` | Lectura | Sí (lectura) | URL del CCP | Empieza con `https://` (solo se admite `http://127.0.0.1` para pruebas). |
| `app_id` | Lectura | Sí (lectura) | AppID autorizado en el Safe (no es secreto) | Patrón `^[A-Za-z0-9_.-]+$`. |
| `validate_certs` | Lectura y escritura | Sí (ambas) | Verificar el certificado TLS | Booleano obligatorio, sin valores implícitos. |
| `timeout` | Lectura y escritura | Sí (ambas) | Tiempo de espera en segundos | Entero de 1 a 300. En lectura se usa como `connection_timeout` del CCP. |
| `client_cert` | Lectura | No | Ruta del certificado de cliente para mTLS (archivo) | Va junto con `client_key`; ruta absoluta. Si se declara y falta el archivo, la lectura falla. |
| `client_key` | Lectura | No | Ruta de la clave del certificado de cliente | Igual que `client_cert`. |
| `reason` | Lectura | No | Texto de motivo que se envía al CCP | Texto libre sin `;`. |
| `pvwa_url` | Escritura | Sí (escritura) | URL de PVWA | Igual que `ccp_url` en cuanto a HTTPS. |
| `username_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae el usuario de PVWA | Patrón `^[A-Z_][A-Z0-9_]*$`. Es el nombre de la variable, no el usuario. |
| `password_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae la contraseña de PVWA | Igual. La contraseña llega por el entorno, nunca en el YAML. |
| `auth_type` | Escritura | Sí | Método de login en PVWA | `cyberark`, `ldap` o `radius`. |
| `concurrent_session` | Escritura | Sí | Permite sesión concurrente | Booleano explícito. |

* `read` exige `ccp_url`, `app_id`, `validate_certs` y `timeout`. `write` exige `pvwa_url`, `username_env`, `password_env`, `auth_type`, `concurrent_session`, `validate_certs` y `timeout`.
* Ninguna opción lleva valores secretos. La CA corporativa se instala en el almacén de confianza del control node o se usa `SSL_CERT_FILE` del entorno (los módulos no tienen `ca_path`).
* No hay reintentos dentro del adaptador. Si CyberArk no responde, la lectura falla.

### 3 Formato del mapa: `Safe=...;Folder=...;Object=...`

Cada entrada de `secrets_map` tiene `path` y, si hace falta, `backends.cyberark`. Usa la consulta CCP `Safe=...;Folder=...;Object=...`; `Folder` es opcional; CyberArk usa `Root` cuando se omite. Safe, Folder y Object deben ser valores no vacíos, sin espacios ni `;`, `+`, `&` o `%`.

```text
Safe=OCP-DEV;Object=sa-deploy-app-demo
Safe=ARTIFACTS;Folder=Root;Object=jfrog-ro-app-demo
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
| (ninguna para leer) | La lectura por CCP se autentica con AppID y certificado de cliente, sin usuario ni clave. | Lectura |
| La que nombre `username_env`, p. ej. `CYBERARK_PVWA_USERNAME` | Usuario de PVWA (valor ficticio: `usuario-ficticio`) | Escritura del token |
| La que nombre `password_env`, p. ej. `CYBERARK_PVWA_AUTH` | Contraseña de PVWA (valor ficticio: `<PASSWORD>`) | Escritura del token |

Llegan como **variables de entorno** inyectadas por la credencial del Job Template; nunca en el YAML ni en el JSON.

### 6 Checklist: qué pedirle al equipo de CyberArk

* ☐ URL del **CCP** y URL de **PVWA** (HTTPS), y la **CA corporativa** para instalarla en el control node o EE.
* ☐ **AppID** creado y autorizado en el Safe, con el permiso *Retrieve*; restricciones por máquina, usuario del SO y certificado de cliente.
* ☐ **Certificado de cliente** (y su clave) para mTLS, si se usa.
* ☐ **Safe** y **nombres de los objetos** (uno por clave: token, CA…).
* ☐ Solicita para el usuario PVWA del golden path permiso de actualización exclusivamente sobre la cuenta del token.
* ☐ Configura la rotación mediante CPM o un Job Template separado de mantenimiento de credenciales.
* ☐ Red: el control node o EE debe alcanzar el CCP y PVWA por HTTPS.

### 7 Rotación de credenciales

El golden path renueva el token próximo a vencer y actualiza su cuenta de origen por PVWA. Configura la rotación de otras credenciales en CyberArk CPM o en un Job Template separado.

PVWA recorta espacios al inicio y al final del valor al actualizarlo, por lo que el adaptador rechaza valores con esos espacios. Todo lo que toca valores o credenciales lleva `no_log: true`.

## Ejemplo de ejecución del playbook deploy-k8s

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm. Organiza los archivos así. El playbook publicado recibe las variables del archivo del entorno y del JSON mediante extra_vars, sin definirlas dentro del playbook.

```text
inventories/dev/hosts.yml
inventories/dev/host_vars/control-node.yml
vars/deploy-k8s/dev.yml
playbooks/deploy-k8s.yml
deploy-vars.json
```

El valor de `target` tiene que ser `localhost` o un host definido en el inventario. El inventario publicado define `control-node` y su conexión local; `localhost` implícito usa conexión local. Las variables de estrategia están en `vars/deploy-k8s/dev.yml`.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del golden path deploy-k8s: solo el control node, que se ejecuta a sí mismo en local.
# Extracto de inventories/dev/hosts.yml de ansible-platform; los nodos gestionados no participan.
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

La fuente C es el Execution Environment: la credencial de AAP inyecta `CYBERARK_APP_ID`, `CYBERARK_PVWA_USERNAME` y `CYBERARK_PVWA_AUTH` y, si el CCP exige mTLS, el certificado y la clave en `/run/secrets/client.crt` y `/run/secrets/client.key`. Monta la CA corporativa y configura `SSL_CERT_FILE`, `https_proxy` y `no_proxy` según la red. El adaptador recibe el AppID y, si se usa mTLS, las rutas desde el EE. No pongas sus valores en el inventario ni en el JSON. Para navigator local, configura los valores del entorno y los montajes antes de ejecutar, por ejemplo:

```yaml
# ansible-navigator.yml
ansible-navigator:
  execution-environment:
    environment-variables:
      pass: [CYBERARK_APP_ID, CYBERARK_PVWA_USERNAME, CYBERARK_PVWA_AUTH, SSL_CERT_FILE, https_proxy, no_proxy]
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

El paquete de JFrog Artifactory contiene un único archivo de ambiente `values-dev.yaml`. El JSON activa `strategy_deploy_k8s_render_manifests: true`; en el paso 6, `k8s_ops.render_manifests` ejecuta `helm template` con `charts/k8s-app` y genera el YAML multi-documento que valida el paso 7. Declara exactamente los kinds renderizados: un kind extra o faltante detiene la ejecución antes de conectar. Sustituye el checksum de ejemplo de cada JSON por el SHA-256 real del paquete.

#### 1A. Solo Deployment

Crea `deploy-vars.json`:

```json
{
  "target": "localhost",
  "app_name": "app-demo",
  "namespace": "demo",
  "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": [
    "Deployment"
  ],
  "strategy_deploy_k8s_render_manifests": true,
  "k8s_restart_after_config": false
}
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
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml --extra-vars @deploy-vars.json -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml -e @deploy-vars.json
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
app_name: app-demo
namespace: demo
artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz
k8s_manifest_kinds:
- Deployment
artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
strategy_deploy_k8s_cluster: demo
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_api_url: https://api.example.com:6443
strategy_deploy_k8s_auth: token
strategy_deploy_k8s_work_dir: /tmp
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets_fallback: []
strategy_deploy_k8s_secrets_backend_options:
  cyberark:
    pvwa_url: https://pvwa.example.com
    username_env: CYBERARK_PVWA_USERNAME
    password_env: CYBERARK_PVWA_AUTH
    auth_type: cyberark
    concurrent_session: false
    ccp_url: https://cyberark.example.com
    app_id: "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}"
    validate_certs: true
    timeout: 30
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: Safe=OCP-DEV;Object=sa-deploy-app-demo
strategy_deploy_k8s_secrets:
- ocp_token
strategy_deploy_k8s_render_manifests: true
strategy_deploy_k8s_lock_dir: /tmp
strategy_deploy_k8s_lock_host: localhost
strategy_deploy_k8s_lock_stale_seconds: 3600
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_stack: deploy-k8s
strategy_deploy_k8s_strategy: rolling
strategy_deploy_k8s_facts_dir: /tmp/facts
strategy_deploy_k8s_record_dir: /tmp/records
strategy_deploy_k8s_wait_timeout: 600
strategy_deploy_k8s_restart_targets: []
strategy_deploy_k8s_token_check: true
strategy_deploy_k8s_token_min_days: 15
strategy_deploy_k8s_token_duration: 2592000
strategy_deploy_k8s_token_serviceaccount:
  namespace: demo
  name: despliegue
k8s_restart_after_config: false
strategy_deploy_k8s_secrets_warn_before_days: 7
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
    "app_name": "app-demo",
    "namespace": "demo",
    "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
    "k8s_manifest_kinds": [
      "Deployment"
    ],
    "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "strategy_deploy_k8s_cluster": "demo",
    "strategy_deploy_k8s_flavor": "openshift",
    "strategy_deploy_k8s_api_url": "https://api.example.com:6443",
    "strategy_deploy_k8s_auth": "token",
    "strategy_deploy_k8s_work_dir": "/tmp",
    "strategy_deploy_k8s_secrets_backend": "cyberark",
    "strategy_deploy_k8s_secrets_fallback": [],
    "strategy_deploy_k8s_secrets_backend_options": {
      "cyberark": {
        "pvwa_url": "https://pvwa.example.com",
        "username_env": "CYBERARK_PVWA_USERNAME",
        "password_env": "CYBERARK_PVWA_AUTH",
        "auth_type": "cyberark",
        "concurrent_session": false,
        "ccp_url": "https://cyberark.example.com",
        "app_id": "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}",
        "validate_certs": true,
        "timeout": 30
      }
    },
    "strategy_deploy_k8s_secrets_map": {
      "ocp_token": {
        "path": "Safe=OCP-DEV;Object=sa-deploy-app-demo"
      }
    },
    "strategy_deploy_k8s_secrets": [
      "ocp_token"
    ],
    "strategy_deploy_k8s_render_manifests": true,
    "strategy_deploy_k8s_lock_dir": "/tmp",
    "strategy_deploy_k8s_lock_host": "localhost",
    "strategy_deploy_k8s_lock_stale_seconds": 3600,
    "strategy_deploy_k8s_environment": "dev",
    "strategy_deploy_k8s_stack": "deploy-k8s",
    "strategy_deploy_k8s_strategy": "rolling",
    "strategy_deploy_k8s_facts_dir": "/tmp/facts",
    "strategy_deploy_k8s_record_dir": "/tmp/records",
    "strategy_deploy_k8s_wait_timeout": 600,
    "strategy_deploy_k8s_restart_targets": [],
    "strategy_deploy_k8s_token_check": true,
    "strategy_deploy_k8s_token_min_days": 15,
    "strategy_deploy_k8s_token_duration": 2592000,
    "strategy_deploy_k8s_token_serviceaccount": {
      "namespace": "demo",
      "name": "despliegue"
    },
    "k8s_restart_after_config": false,
    "strategy_deploy_k8s_secrets_warn_before_days": 7
  }
}
```


#### 1B. ConfigMap + Deployment + Route

Crea `deploy-vars.json`:

```json
{
  "target": "localhost",
  "app_name": "app-demo",
  "namespace": "demo",
  "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": [
    "ConfigMap",
    "Deployment",
    "Route"
  ],
  "strategy_deploy_k8s_render_manifests": true,
  "k8s_restart_after_config": true
}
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
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml --extra-vars @deploy-vars.json -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml -e @deploy-vars.json
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
app_name: app-demo
namespace: demo
artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz
k8s_manifest_kinds:
- ConfigMap
- Deployment
- Route
artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
strategy_deploy_k8s_cluster: demo
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_api_url: https://api.example.com:6443
strategy_deploy_k8s_auth: token
strategy_deploy_k8s_work_dir: /tmp
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets_fallback: []
strategy_deploy_k8s_secrets_backend_options:
  cyberark:
    pvwa_url: https://pvwa.example.com
    username_env: CYBERARK_PVWA_USERNAME
    password_env: CYBERARK_PVWA_AUTH
    auth_type: cyberark
    concurrent_session: false
    ccp_url: https://cyberark.example.com
    app_id: "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}"
    validate_certs: true
    timeout: 30
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: Safe=OCP-DEV;Object=sa-deploy-app-demo
strategy_deploy_k8s_secrets:
- ocp_token
strategy_deploy_k8s_render_manifests: true
strategy_deploy_k8s_lock_dir: /tmp
strategy_deploy_k8s_lock_host: localhost
strategy_deploy_k8s_lock_stale_seconds: 3600
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_stack: deploy-k8s
strategy_deploy_k8s_strategy: rolling
strategy_deploy_k8s_facts_dir: /tmp/facts
strategy_deploy_k8s_record_dir: /tmp/records
strategy_deploy_k8s_wait_timeout: 600
strategy_deploy_k8s_restart_targets: []
strategy_deploy_k8s_token_check: true
strategy_deploy_k8s_token_min_days: 15
strategy_deploy_k8s_token_duration: 2592000
strategy_deploy_k8s_token_serviceaccount:
  namespace: demo
  name: despliegue
k8s_restart_after_config: true
strategy_deploy_k8s_secrets_warn_before_days: 7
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
    "app_name": "app-demo",
    "namespace": "demo",
    "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
    "k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Route"
    ],
    "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "strategy_deploy_k8s_cluster": "demo",
    "strategy_deploy_k8s_flavor": "openshift",
    "strategy_deploy_k8s_api_url": "https://api.example.com:6443",
    "strategy_deploy_k8s_auth": "token",
    "strategy_deploy_k8s_work_dir": "/tmp",
    "strategy_deploy_k8s_secrets_backend": "cyberark",
    "strategy_deploy_k8s_secrets_fallback": [],
    "strategy_deploy_k8s_secrets_backend_options": {
      "cyberark": {
        "pvwa_url": "https://pvwa.example.com",
        "username_env": "CYBERARK_PVWA_USERNAME",
        "password_env": "CYBERARK_PVWA_AUTH",
        "auth_type": "cyberark",
        "concurrent_session": false,
        "ccp_url": "https://cyberark.example.com",
        "app_id": "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}",
        "validate_certs": true,
        "timeout": 30
      }
    },
    "strategy_deploy_k8s_secrets_map": {
      "ocp_token": {
        "path": "Safe=OCP-DEV;Object=sa-deploy-app-demo"
      }
    },
    "strategy_deploy_k8s_secrets": [
      "ocp_token"
    ],
    "strategy_deploy_k8s_render_manifests": true,
    "strategy_deploy_k8s_lock_dir": "/tmp",
    "strategy_deploy_k8s_lock_host": "localhost",
    "strategy_deploy_k8s_lock_stale_seconds": 3600,
    "strategy_deploy_k8s_environment": "dev",
    "strategy_deploy_k8s_stack": "deploy-k8s",
    "strategy_deploy_k8s_strategy": "rolling",
    "strategy_deploy_k8s_facts_dir": "/tmp/facts",
    "strategy_deploy_k8s_record_dir": "/tmp/records",
    "strategy_deploy_k8s_wait_timeout": 600,
    "strategy_deploy_k8s_restart_targets": [],
    "strategy_deploy_k8s_token_check": true,
    "strategy_deploy_k8s_token_min_days": 15,
    "strategy_deploy_k8s_token_duration": 2592000,
    "strategy_deploy_k8s_token_serviceaccount": {
      "namespace": "demo",
      "name": "despliegue"
    },
    "k8s_restart_after_config": true,
    "strategy_deploy_k8s_secrets_warn_before_days": 7
  }
}
```


#### 1C. Completo

Crea `deploy-vars.json`:

```json
{
  "target": "localhost",
  "app_name": "app-demo",
  "namespace": "demo",
  "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": [
    "ConfigMap",
    "Deployment",
    "Service",
    "Route",
    "HorizontalPodAutoscaler"
  ],
  "strategy_deploy_k8s_render_manifests": true,
  "k8s_restart_after_config": false
}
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
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml --extra-vars @deploy-vars.json -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml -e @deploy-vars.json
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
app_name: app-demo
namespace: demo
artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz
k8s_manifest_kinds:
- ConfigMap
- Deployment
- Service
- Route
- HorizontalPodAutoscaler
artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
strategy_deploy_k8s_cluster: demo
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_api_url: https://api.example.com:6443
strategy_deploy_k8s_auth: token
strategy_deploy_k8s_work_dir: /tmp
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets_fallback: []
strategy_deploy_k8s_secrets_backend_options:
  cyberark:
    pvwa_url: https://pvwa.example.com
    username_env: CYBERARK_PVWA_USERNAME
    password_env: CYBERARK_PVWA_AUTH
    auth_type: cyberark
    concurrent_session: false
    ccp_url: https://cyberark.example.com
    app_id: "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}"
    validate_certs: true
    timeout: 30
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: Safe=OCP-DEV;Object=sa-deploy-app-demo
strategy_deploy_k8s_secrets:
- ocp_token
strategy_deploy_k8s_render_manifests: true
strategy_deploy_k8s_lock_dir: /tmp
strategy_deploy_k8s_lock_host: localhost
strategy_deploy_k8s_lock_stale_seconds: 3600
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_stack: deploy-k8s
strategy_deploy_k8s_strategy: rolling
strategy_deploy_k8s_facts_dir: /tmp/facts
strategy_deploy_k8s_record_dir: /tmp/records
strategy_deploy_k8s_wait_timeout: 600
strategy_deploy_k8s_restart_targets: []
strategy_deploy_k8s_token_check: true
strategy_deploy_k8s_token_min_days: 15
strategy_deploy_k8s_token_duration: 2592000
strategy_deploy_k8s_token_serviceaccount:
  namespace: demo
  name: despliegue
k8s_restart_after_config: false
strategy_deploy_k8s_secrets_warn_before_days: 7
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
    "app_name": "app-demo",
    "namespace": "demo",
    "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/values.tar.gz",
    "k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Service",
      "Route",
      "HorizontalPodAutoscaler"
    ],
    "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "strategy_deploy_k8s_cluster": "demo",
    "strategy_deploy_k8s_flavor": "openshift",
    "strategy_deploy_k8s_api_url": "https://api.example.com:6443",
    "strategy_deploy_k8s_auth": "token",
    "strategy_deploy_k8s_work_dir": "/tmp",
    "strategy_deploy_k8s_secrets_backend": "cyberark",
    "strategy_deploy_k8s_secrets_fallback": [],
    "strategy_deploy_k8s_secrets_backend_options": {
      "cyberark": {
        "pvwa_url": "https://pvwa.example.com",
        "username_env": "CYBERARK_PVWA_USERNAME",
        "password_env": "CYBERARK_PVWA_AUTH",
        "auth_type": "cyberark",
        "concurrent_session": false,
        "ccp_url": "https://cyberark.example.com",
        "app_id": "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}",
        "validate_certs": true,
        "timeout": 30
      }
    },
    "strategy_deploy_k8s_secrets_map": {
      "ocp_token": {
        "path": "Safe=OCP-DEV;Object=sa-deploy-app-demo"
      }
    },
    "strategy_deploy_k8s_secrets": [
      "ocp_token"
    ],
    "strategy_deploy_k8s_render_manifests": true,
    "strategy_deploy_k8s_lock_dir": "/tmp",
    "strategy_deploy_k8s_lock_host": "localhost",
    "strategy_deploy_k8s_lock_stale_seconds": 3600,
    "strategy_deploy_k8s_environment": "dev",
    "strategy_deploy_k8s_stack": "deploy-k8s",
    "strategy_deploy_k8s_strategy": "rolling",
    "strategy_deploy_k8s_facts_dir": "/tmp/facts",
    "strategy_deploy_k8s_record_dir": "/tmp/records",
    "strategy_deploy_k8s_wait_timeout": 600,
    "strategy_deploy_k8s_restart_targets": [],
    "strategy_deploy_k8s_token_check": true,
    "strategy_deploy_k8s_token_min_days": 15,
    "strategy_deploy_k8s_token_duration": 2592000,
    "strategy_deploy_k8s_token_serviceaccount": {
      "namespace": "demo",
      "name": "despliegue"
    },
    "k8s_restart_after_config": false,
    "strategy_deploy_k8s_secrets_warn_before_days": 7
  }
}
```


Salida esperada resumida:

```text
1 preflight: parámetros y conectividad válidos
2 secrets_ops.read: ocp_token disponible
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

El paquete de JFrog Artifactory contiene manifiestos YAML ya renderizados. Con `strategy_deploy_k8s_render_manifests: false`, el paso 6 se omite y el paso 7 lee `extraido/`, rechaza marcadores sin resolver y exige coincidencia exacta entre los kinds presentes y `k8s_manifest_kinds` antes de conectar. Crea `deploy-vars.json` para un Deployment:

```json
{
  "target": "localhost",
  "app_name": "app-demo",
  "namespace": "demo",
  "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": [
    "Deployment"
  ],
  "strategy_deploy_k8s_render_manifests": false,
  "k8s_restart_after_config": false
}
```

Sustituye el checksum de ejemplo por el SHA-256 real del paquete. Ejecuta una de estas llamadas:

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --eei <imagen-ee> --extra-vars @vars/deploy-k8s/dev.yml --extra-vars @deploy-vars.json -m stdout
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml -e @deploy-vars.json
```


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
target: localhost
app_name: app-demo
namespace: demo
artifact_url: https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz
k8s_manifest_kinds:
- Deployment
artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
strategy_deploy_k8s_cluster: demo
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_api_url: https://api.example.com:6443
strategy_deploy_k8s_auth: token
strategy_deploy_k8s_work_dir: /tmp
strategy_deploy_k8s_secrets_backend: cyberark
strategy_deploy_k8s_secrets_fallback: []
strategy_deploy_k8s_secrets_backend_options:
  cyberark:
    pvwa_url: https://pvwa.example.com
    username_env: CYBERARK_PVWA_USERNAME
    password_env: CYBERARK_PVWA_AUTH
    auth_type: cyberark
    concurrent_session: false
    ccp_url: https://cyberark.example.com
    app_id: "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}"
    validate_certs: true
    timeout: 30
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: Safe=OCP-DEV;Object=sa-deploy-app-demo
strategy_deploy_k8s_secrets:
- ocp_token
strategy_deploy_k8s_render_manifests: false
strategy_deploy_k8s_lock_dir: /tmp
strategy_deploy_k8s_lock_host: localhost
strategy_deploy_k8s_lock_stale_seconds: 3600
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_stack: deploy-k8s
strategy_deploy_k8s_strategy: rolling
strategy_deploy_k8s_facts_dir: /tmp/facts
strategy_deploy_k8s_record_dir: /tmp/records
strategy_deploy_k8s_wait_timeout: 600
strategy_deploy_k8s_restart_targets: []
strategy_deploy_k8s_token_check: true
strategy_deploy_k8s_token_min_days: 15
strategy_deploy_k8s_token_duration: 2592000
strategy_deploy_k8s_token_serviceaccount:
  namespace: demo
  name: despliegue
k8s_restart_after_config: false
strategy_deploy_k8s_secrets_warn_before_days: 7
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
    "app_name": "app-demo",
    "namespace": "demo",
    "artifact_url": "https://artifactory.example.com/artifactory/generic-local/app-demo/1.4.2/manifests.tar.gz",
    "k8s_manifest_kinds": [
      "Deployment"
    ],
    "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "strategy_deploy_k8s_cluster": "demo",
    "strategy_deploy_k8s_flavor": "openshift",
    "strategy_deploy_k8s_api_url": "https://api.example.com:6443",
    "strategy_deploy_k8s_auth": "token",
    "strategy_deploy_k8s_work_dir": "/tmp",
    "strategy_deploy_k8s_secrets_backend": "cyberark",
    "strategy_deploy_k8s_secrets_fallback": [],
    "strategy_deploy_k8s_secrets_backend_options": {
      "cyberark": {
        "pvwa_url": "https://pvwa.example.com",
        "username_env": "CYBERARK_PVWA_USERNAME",
        "password_env": "CYBERARK_PVWA_AUTH",
        "auth_type": "cyberark",
        "concurrent_session": false,
        "ccp_url": "https://cyberark.example.com",
        "app_id": "{{ lookup('ansible.builtin.env', 'CYBERARK_APP_ID') }}",
        "validate_certs": true,
        "timeout": 30
      }
    },
    "strategy_deploy_k8s_secrets_map": {
      "ocp_token": {
        "path": "Safe=OCP-DEV;Object=sa-deploy-app-demo"
      }
    },
    "strategy_deploy_k8s_secrets": [
      "ocp_token"
    ],
    "strategy_deploy_k8s_render_manifests": false,
    "strategy_deploy_k8s_lock_dir": "/tmp",
    "strategy_deploy_k8s_lock_host": "localhost",
    "strategy_deploy_k8s_lock_stale_seconds": 3600,
    "strategy_deploy_k8s_environment": "dev",
    "strategy_deploy_k8s_stack": "deploy-k8s",
    "strategy_deploy_k8s_strategy": "rolling",
    "strategy_deploy_k8s_facts_dir": "/tmp/facts",
    "strategy_deploy_k8s_record_dir": "/tmp/records",
    "strategy_deploy_k8s_wait_timeout": 600,
    "strategy_deploy_k8s_restart_targets": [],
    "strategy_deploy_k8s_token_check": true,
    "strategy_deploy_k8s_token_min_days": 15,
    "strategy_deploy_k8s_token_duration": 2592000,
    "strategy_deploy_k8s_token_serviceaccount": {
      "namespace": "demo",
      "name": "despliegue"
    },
    "k8s_restart_after_config": false,
    "strategy_deploy_k8s_secrets_warn_before_days": 7
  }
}
```


Si JFrog Artifactory exige autenticación, aplica esta variante a ambos casos: sustituye la lista y el mapa por el siguiente fragmento, en `vars/deploy-k8s/dev.yml` para ansible-navigator o ansible-playbook y en `aap-vars.yml` o en el cuerpo JSON para AAP, y conserva las demás variables. El JSON no lleva credenciales. El paso 4 usa `file_ops.download_auth` y CyberArk aporta el usuario y token de acceso.

```yaml
strategy_deploy_k8s_secrets: [ocp_token, jfrog_repo]
strategy_deploy_k8s_secrets_map:
  ocp_token:
    path: "Safe=OCP-DEV;Object=sa-deploy-app-demo"
  jfrog_repo:
    path: "Safe=ARTIFACTS;Object=jfrog-ro-app-demo"
    fields: [username, access_token]
```

Salida esperada resumida:

```text
1 preflight: parámetros y conectividad válidos
2 secrets_ops.read: ocp_token disponible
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
| `ERR_SECRET_MISSING` | Falta el secreto o el permiso; detiene el paso 2. |
| `ERR_SECRET_EXPIRED` | El secreto venció; detiene el paso 2. |
| `WARN_SECRET_EXPIRING` | Advierte el próximo vencimiento y registra el aviso. |
| `ERR_AUTH_REJECTED` | El destino rechaza la credencial después de una lectura fresca y un reintento. |

El preflight informa el parámetro obligatorio o el host y puerto que fallaron. Ante un fallo posterior al inicio, `rescue` revierte cuando corresponde y `always` limpia y cierra el registro con `failed`.

Documentación pública de diseño. Todos los nombres, URL y valores son de ejemplo. Sin secretos.
