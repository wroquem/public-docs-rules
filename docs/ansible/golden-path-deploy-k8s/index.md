# Golden path de despliegue con Ansible

Del rol atómico al Job Template: cómo se arman las capas, cómo viaja cada variable desde el JSON y cómo `strategy_deploy_k8s` cubre los tres escenarios con una sola estrategia.

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

> Estado y límites. Usa esta guía como diseño de referencia. El flujo, Job Template, adaptador y backend de secretos requieren implementación y comprobación en el destino; los ejemplos no se han probado en un clúster real.

## Qué es el golden path

Usa este camino repetible para desplegar manifiestos: la herramienta de release o AAP lanza el playbook, que ejecuta `strategy_deploy_k8s`. La estrategia coordina el adaptador OpenShift de `k8s_ops` para conectar con la API, clasificar y aplicar objetos, verificar el rollout y recuperar ante fallos. También encadena `secrets_ops`, `file_ops`, `template_ops`, `k8s_ops` y `deploy_record` para gestionar secretos, artefactos, plantillas, operaciones y registro.

<a id="capas"></a>
## Las capas, de abajo hacia arriba

**Cadena de ejecución del golden path**

```mermaid
flowchart LR
  A["Job Template"] --> B["playbook deploy_k8s.yml"] --> C["strategy_deploy_k8s"] --> D["adaptador OpenShift"] --> E["roles atómicos"] --> F["API del clúster"]
  G["extra_vars e inventario"] -->|"variables"| C
  G -->|"variables para cada operación"| E
```

Seis capas. Los roles atómicos hacen una sola cosa; la estrategia los encadena; el playbook solo llama a la estrategia; el Execution Environment trae las herramientas (no las variables); el Job Template junta todo y recibe el JSON; la herramienta de release lo lanza por la API de AAP.

Capas: del rol atómico al Job Template

**Capas: del rol atómico al Job Template**

```mermaid
flowchart TD
  A["6. Herramienta de release / API de AAP<br/>POST …/job_templates/#lt;id#gt;/launch/<br/>JSON de extra_vars"] -->|"llama a"| B["5. Job Template en AAP<br/>Playbook, inventario, credenciales, Execution Environment<br/>Survey / extra_vars al lanzar"]
  B -->|"llama a"| C["4. Execution Environment (imagen de contenedor)<br/>ansible-core, kubernetes.core, oc / kubectl<br/>colección del gestor de secretos, librería Python kubernetes<br/>Aporta herramientas y colecciones, no variables"]
  C -->|"llama a"| D["3. Playbook deploy_k8s.yml<br/>hosts: destino del inventario<br/>roles: strategy_deploy_k8s"]
  D -->|"llama a"| E["2. strategy_deploy_k8s<br/>classify, orden por kind y namespace<br/>block / rescue / always, rollout_restart"]
  E -->|"llama a"| F["1. Roles atómicos"]
  F --> G["secrets_ops.read: resuelve credenciales por nombre<br/>Adaptador gestor de secretos"]
  F --> H["file_ops.download: descarga, verifica SHA-256 y descomprime"]
  F --> I["template_ops.render: reemplaza placeholders"]
  F --> J["deploy_record.start / finish: abre y cierra el registro"]
  F --> K["k8s_ops: connect, classify, info, apply,<br/>rollout_restart, rollout_status, rollback<br/>Opera el clúster por API"]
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

Prepara un execution environment con Ansible, oc y las colecciones necesarias, acceso HTTPS con CA confiable y credenciales de mínimo privilegio. En el inventario, cada alias de destino representa el acceso a una API y namespace; usa conexión local, no SSH a los nodos. Conserva solo referencias a credenciales. La [plantilla de inventario](inventario-plantilla.xlsx) incluye hojas de servidores y destinos Kubernetes; verifica el proceso de generación antes de usarla.

<a id="json"></a>
## El JSON del Job Template

La herramienta de release llama a `POST /api/v2/job_templates/<id>/launch/` y envía este JSON como `extra_vars`. Son las mismas variables, con los mismos nombres, que recibe el playbook y que se le pasan a `strategy_deploy_k8s`.

### Atributos

**Atributos**

| Atributo | Obligatorio | Para qué sirve |
| --- | --- | --- |
| `target` | Sí | Alias del host en el inventario. El playbook lo usa en `hosts:` para elegir el clúster. |
| `app_name` | Sí | Nombre de la aplicación. Lo usa el registro del despliegue y, si hace falta, para identificar el Deployment a reiniciar. |
| `namespace` | Sí | Namespace por defecto. Si un YAML trae su propio `metadata.namespace`, ese manda. |
| `artifact_url` | Sí | URL del `tar.gz` de manifiestos en un repositorio de artefactos. |
| `artifact_sha256` | Sí | Checksum SHA-256 del paquete. `file_ops.download` lo exige; si no coincide, el job falla antes de tocar el clúster. |
| `k8s_manifest_kinds` | Sí | Tipos que el paquete debe traer. Si falta uno de los declarados o está fuera del catálogo, el job falla antes de tocar el clúster. Un tipo extra no declarado da una advertencia y se aplica. |
| `k8s_restart_after_config` | No | Por defecto `false`. Solo importa en el escenario de solo ConfigMap. Cuando viene un Deployment, el rollout se da solo y el flag se ignora. |

El CI publica por separado la imagen en el registro de contenedores y el `tar.gz` de manifiestos en el repositorio de artefactos. La referencia de la imagen vive en el `deployment.yml`, con el tag que fijó el CI. Ansible nunca descarga la imagen: OpenShift la baja del registro al aplicar el Deployment.

Entre escenarios, la única diferencia real en el JSON es el flag, y solo en el caso de solo ConfigMap. Lo que cambia de un escenario a otro es el contenido del paquete, que lo arma el CI. El resto del JSON (`target`, `app_name`, `namespace`, `artifact_url`, `artifact_sha256`) es el mismo patrón; solo cambian la URL y el hash de cada versión.

### Solo ConfigMap

```json
{
  "target": "ocp-dev-pagos",
  "app_name": "ms-pagos",
  "namespace": "pagos-dev",
  "artifact_url": "https://artifacts.example.com/generic/ms-pagos/1.4.3/manifests.tar.gz",
  "artifact_sha256": "c3d4e5f67890abcdef1234567890abcdef1234567890abcdef1234567890ab12",
  "k8s_manifest_kinds": ["ConfigMap"],
  "k8s_restart_after_config": true,
  "strategy_deploy_k8s_restart_targets": [
    {"kind": "Deployment", "name": "ms-pagos", "namespace": "pagos-dev"}
  ]
}
```

### Solo Deployment

```json
{
  "target": "ocp-dev-pagos",
  "app_name": "ms-pagos",
  "namespace": "pagos-dev",
  "artifact_url": "https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz",
  "artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
  "k8s_manifest_kinds": ["Deployment"]
}
```

### ConfigMap y Deployment

```json
{
  "target": "ocp-dev-pagos",
  "app_name": "ms-pagos",
  "namespace": "pagos-dev",
  "artifact_url": "https://artifacts.example.com/generic/ms-pagos/1.5.0/manifests.tar.gz",
  "artifact_sha256": "e5f67890abcdef1234567890abcdef1234567890abcdef1234567890abcdef12",
  "k8s_manifest_kinds": ["ConfigMap", "Deployment"]
}
```

<a id="mapeo"></a>
## Cómo viaja cada variable, capa por capa

El ejemplo concreto es el escenario de **solo Deployment** de `ms-pagos` `1.4.2`, con `namespace: pagos-dev` y `target: ocp-dev-pagos`. En cada capa se muestra la **clave y el valor**. La variable solo cambia de nombre al llegar al rol atómico (el prefijo `file_ops_`, `k8s_ops_`, `deploy_record_`, `secrets_ops_` o `template_ops_`).

En **solo ConfigMap** el JSON añade `k8s_restart_after_config: true` y `strategy_deploy_k8s_restart_targets`, y cambian `artifact_url` (`https://artifacts.example.com/generic/ms-pagos/1.4.3/manifests.tar.gz`) y `artifact_sha256`. En **ConfigMap + Deployment** solo cambian la URL (`https://artifacts.example.com/generic/ms-pagos/1.5.0/manifests.tar.gz`) y el hash. El flag no va.

### Mapa de variables por capa

Los nombres atómicos salen de `argument_specs.yml` del laboratorio v2.13.0. Los marcados como son propuestos: `k8s_ops.classify`, `k8s_ops.rollout_restart`, el adaptador de gestor de secretos en `secrets_ops.read`, y el propio `strategy_deploy_k8s`. Una raya (—) significa que la variable no viaja por esa capa. El token nunca va en el JSON.

**Mapa de variables por capa**

| Variable | 1. JSON del Job Template | 2. AAP extra_vars | 3. Execution Environment | 4. Playbook deploy_k8s.yml | 5. strategy_deploy_k8s | 6. Rol atómico · paso |
| --- | --- | --- | --- | --- | --- | --- |
| Variables del JSON del Job Template | | | | | | |
| `target` JSON (obligatorio) | `target: ocp-dev-pagos` | `target: ocp-dev-pagos` | `extra_vars.json target: ocp-dev-pagos` | `hosts: "{{ target }}" → host del inventario ocp-dev-pagos` | `No entra a la estrategia. Solo elige el clúster.` | `No aplica a un atómico. Resuelve el inventario.` |
| `app_name` JSON (obligatorio) | `app_name: ms-pagos` | `app_name: ms-pagos` | `extra_vars.json app_name: ms-pagos` | `Sin vars: en el playbook. El rol lee app_name por su nombre.` | `app_name: ms-pagos` | `deploy_record.start / .finish deploy_record_app: ms-pagos pasos 3 y 12` |
| `namespace` JSON (obligatorio) | `namespace: pagos-dev` | `namespace: pagos-dev` | `extra_vars.json namespace: pagos-dev` | `Sin vars: en el playbook. El rol lee namespace por su nombre.` | `namespace: pagos-dev Default; gana metadata.namespace del YAML, si viene.` | `k8s_ops.classify / info / apply / rollout_* / rollback k8s_ops_namespace: pagos-dev pasos 5, 7, 8, 9, 10 y 11` |
| `artifact_url` JSON (obligatorio) | `artifact_url: https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz` | `artifact_url: https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz` | `extra_vars.json artifact_url: https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz` | `Sin vars: en el playbook. El rol lee artifact_url por su nombre.` | `artifact_url: https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz` | `file_ops.download file_ops_url: https://artifacts.example.com/generic/ms-pagos/1.4.2/manifests.tar.gz paso 4` |
| `artifact_sha256` JSON (obligatorio) | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `extra_vars.json artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `Sin vars: en el playbook. El rol lee artifact_sha256 por su nombre.` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `file_ops.download file_ops_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890 paso 4 También: deploy_record_artifact_checksum pasos 3 y 12` |
| `k8s_manifest_kinds` JSON (obligatorio) | `k8s_manifest_kinds: ["Deployment"] Obligatorio en el JSON.` | `extra_vars del Job Template. Obligatorio en el JSON.` | `extra_vars.json: ["Deployment"]` | `Sin vars: en el playbook. El rol lee k8s_manifest_kinds por su nombre.` | `k8s_manifest_kinds: ["Deployment"]` | `k8s_ops.classify k8s_ops_kinds: ["Deployment"] (declaración: el paquete debe traer esos tipos) paso 5` |
| `k8s_restart_after_config` JSON (opcional) | `No viene en este ejemplo (solo Deployment). Default del rol: false En solo ConfigMap: true` | `No es extra_vars en este job. Vale el default: false` | `No está en extra_vars.json. El rol aplica false.` | `Sin vars: en el playbook. El rol lee k8s_restart_after_config por su nombre.` | `k8s_restart_after_config: false Con Deployment se ignora. Solo manda en solo ConfigMap.` | `La estrategia lo evalúa en el paso 9. Si fuera true y solo ConfigMap: k8s_ops.rollout_restart` |
| Variables del inventario (no van en el JSON) | | | | | | |
| `ansible_connection` Inventario | `—` | `—` | `host_vars/ocp-dev-pagos.yml ansible_connection: local` | `El playbook corre en ocp-dev-pagos con conexión local (API del clúster, no SSH).` | `La estrategia no la pisa.` | `No es variable de un atómico. AAP/Ansible la usa al conectar.` |
| `cluster` Inventario | `—` | `—` | `host_vars/ocp-dev-pagos.yml cluster: ocp-dev` | `Disponible como host_vars del host ocp-dev-pagos.` | `cluster: ocp-dev` | `k8s_ops.connect k8s_ops_cluster: ocp-dev paso 2` |
| `strategy_deploy_k8s_api_url` Inventario | `—` | `—` | `host_vars/ocp-dev-pagos.yml strategy_deploy_k8s_api_url: https://api.ocp-dev.example.com:6443` | `Disponible como host_vars del host ocp-dev-pagos.` | `strategy_deploy_k8s_api_url: https://api.ocp-dev.example.com:6443` | `k8s_ops.connect k8s_ops_api_url: https://api.ocp-dev.example.com:6443 paso 2` |
| `strategy_deploy_k8s_secrets` Inventario | `—` | `—` | `host_vars/ocp-dev-pagos.yml strategy_deploy_k8s_secrets: [token] (solo el NOMBRE)` | `El playbook no recibe el token. Solo el nombre de la credencial.` | `strategy_deploy_k8s_secrets: [token]` | `AAP o gestor de secretos resuelven el token. secrets_ops.read lo deja en el fact. Nunca viaja en el JSON.` |
| `strategy_deploy_k8s_ca_path` Inventario | `—` | `—` | `group_vars/k8s_api.yml validate_certs: true (en connect)` | `Disponible como group_vars del grupo k8s_api.` | `validate_certs: true (en connect)` | `k8s_ops.connect (y el resto de operaciones) usan validate_certs: true en el lab v2.13.0. No hay variable k8s_ops_* equivalente.` |
| Credenciales (nunca van en el JSON ni en el repositorio) | | | | | | |
| `strategy_deploy_k8s_secrets_backend` Estrategia / gestor de secretos | `—` | `—` | `AAP monta la credencial en el EE (archivo o variable de entorno). No va en extra_vars.json.` | `El playbook no declara el secreto. La estrategia llama a secrets_ops.read.` | `strategy_deploy_k8s_secrets_backend: openbao` | `secrets_ops.read strategy_deploy_k8s_secrets_backend: openbao paso 1` |
| `strategy_deploy_k8s_secrets_fallback` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_fallback: []` | `secrets_ops.read secrets_ops_fallback: [] paso 1` |
| `strategy_deploy_k8s_secrets` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_names: [token]` | `secrets_ops.read secrets_ops_names: [token] paso 1` |
| `strategy_deploy_k8s_secrets_map` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_map: token: {path: apps/ocp-dev-pagos/serviceaccount#token}` | `secrets_ops.read Mismo mapa, paso 1. Los valores nunca se imprimen.` |
| `secrets_ops_fact` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_fact: deploy_secrets` | `secrets_ops.read secrets_ops_fact: deploy_secrets Salida: deploy_secrets.ocp_token, etc. paso 1` |
| `strategy_deploy_k8s_secrets_backend_options` Estrategia | `—` | `—` | `—` | `—` | `secrets_ops_backend_options: secrets_manager: url: https://secrets.example.com validate_certs: true` | `secrets_ops.read Mismas opciones, paso 1. El token del gestor no va aquí.` |
| `ocp_token / k8s_ops_token` Credencial AAP / gestor de secretos | `—` | `—` | `Llega al EE como archivo o variable de entorno, no en extra_vars.json.` | `El playbook no la declara.` | `k8s_ops_token: {{ deploy_secrets.ocp_token }} (secreto)` | `k8s_ops.connect k8s_ops_auth: token k8s_ops_token: (secreto) paso 2` |
| Variables que arma la estrategia (prefijos atómicos) | | | | | | |
| `file_ops_dest` La elige la estrategia | `—` | `—` | `—` | `—` | `file_ops_dest: /tmp/strategy-deploy-k8s/ms-pagos/manifests.tar.gz` | `file_ops.download file_ops_dest: /tmp/strategy-deploy-k8s/ms-pagos/manifests.tar.gz Descomprime en /tmp/strategy-deploy-k8s/ms-pagos paso 4` |
| `file_ops_paths / file_ops_patterns` classify usa file_ops.find | `—` | `—` | `—` | `—` | `file_ops_paths: [/tmp/strategy-deploy-k8s/ms-pagos] file_ops_patterns: [*.yml, *.yaml]` | `file_ops.find (lo llama classify) file_ops_paths: [/tmp/strategy-deploy-k8s/ms-pagos] file_ops_patterns: [*.yml, *.yaml] paso 5` |
| `k8s_ops_src` Lo arma classify | `—` | `—` | `—` | `—` | `k8s_ops_src: /tmp/strategy-deploy-k8s/ms-pagos` | `k8s_ops.classify k8s_ops_src: /tmp/strategy-deploy-k8s/ms-pagos paso 5 Después, apply puede usar k8s_ops_src o k8s_ops_definition con cada manifiesto, paso 8.` |
| `k8s_ops_classified` Salida de classify | `—` | `—` | `—` | `—` | `Lo deja classify; la estrategia lo lee para apply, info y rollout.` | `k8s_ops.classify k8s_ops_classified: pagos-dev: config: [] service: [] workload: [deployment.yml] route: [] paso 5 (salida)` |
| `template_ops_src / template_ops_dest` Si hay placeholders .j2 | `—` | `—` | `—` | `—` | `Si el paquete trae .j2: template_ops_src: /tmp/strategy-deploy-k8s/ms-pagos/deployment.yml.j2 template_ops_dest: /tmp/strategy-deploy-k8s/ms-pagos/deployment.yml Si no hay placeholders, se omite el paso 6.` | `template_ops.render template_ops_src / template_ops_dest como arriba, paso 6` |
| `k8s_ops_flavor / k8s_ops_auth` Default de la estrategia | `—` | `—` | `—` | `—` | `k8s_ops_flavor: openshift k8s_ops_auth: token` | `k8s_ops.connect k8s_ops_flavor: openshift k8s_ops_auth: token paso 2` |
| `k8s_ops_connection` Salida de k8s_ops.connect | `—` | `—` | `—` | `—` | `Lo deja connect; se reusa en info, apply, rollout y rollback.` | `k8s_ops.connect (salida) k8s_ops_connection: (dict de sesión) Entrada de info, apply, rollout_restart, rollout_status y rollback pasos 2, 7, 8, 9, 10 y 11` |
| `k8s_ops_kind / k8s_ops_name / k8s_ops_save_as` Sale de k8s_ops_classified | `—` | `—` | `—` | `—` | `k8s_ops_kind: Deployment k8s_ops_name: ms-pagos k8s_ops_save_as: k8s_app_anterior` | `k8s_ops.info k8s_ops_kind: Deployment k8s_ops_name: ms-pagos k8s_ops_namespace: pagos-dev k8s_ops_save_as: k8s_app_anterior paso 7` |
| `k8s_ops_definition / k8s_ops_state` Sale de los manifiestos | `—` | `—` | `—` | `—` | `k8s_ops_src o k8s_ops_definition: /tmp/strategy-deploy-k8s/ms-pagos/deployment.yml k8s_ops_state: present` | `k8s_ops.apply k8s_ops_src: /tmp/strategy-deploy-k8s/ms-pagos/deployment.yml k8s_ops_namespace: pagos-dev k8s_ops_state: present k8s_ops_connection: (sesión) paso 8` |
| `k8s_ops_wait_timeout` Default de la estrategia | `—` | `—` | `—` | `—` | `k8s_ops_wait_timeout: 600` | `k8s_ops.rollout_status k8s_ops_name: ms-pagos k8s_ops_namespace: pagos-dev k8s_ops_wait_timeout: 600 paso 10` |
| `k8s_ops.rollout_restart (vars)` Lo arma la estrategia | `—` | `—` | `—` | `—` | `En este ejemplo (solo Deployment) NO se llama. Solo si hay ConfigMap sin Deployment y el flag es true.` | `k8s_ops.rollout_restart k8s_ops_name: ms-pagos k8s_ops_namespace: pagos-dev k8s_ops_connection: (sesión) paso 9 (omitido aquí)` |
| `k8s_ops_container / k8s_ops_previous_image` Salida de k8s_ops.info | `—` | `—` | `—` | `—` | `Las lee del fact k8s_app_anterior si el job entra en Rescue.` | `k8s_ops.rollback k8s_ops_name: ms-pagos k8s_ops_namespace: pagos-dev k8s_ops_container: ms-pagos k8s_ops_previous_image: (imagen anterior, la dejó info) paso 11 (solo si falla)` |
| Registro del despliegue (deploy_record) | | | | | | |
| `deploy_record_app` Desde app_name | `app_name: ms-pagos` | `app_name: ms-pagos` | `extra_vars.json app_name: ms-pagos` | `Sin vars: en el playbook. El rol lee app_name por su nombre.` | `app_name: ms-pagos → deploy_record_app: ms-pagos` | `deploy_record.start / .finish deploy_record_app: ms-pagos pasos 3 y 12` |
| `deploy_record_version` Versión del paquete (URL) | `No es un campo del JSON. Se deduce de la versión del paquete (1.4.2 en artifact_url).` | `—` | `—` | `El playbook no la declara.` | `deploy_record_version: 1.4.2` | `deploy_record.start / .finish deploy_record_version: 1.4.2 pasos 3 y 12` |
| `deploy_record_artifact_checksum` Desde artifact_sha256 | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `extra_vars.json artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `Sin vars: en el playbook. El rol lee artifact_sha256 por su nombre.` | `deploy_record_artifact_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890` | `deploy_record.start / .finish deploy_record_artifact_checksum: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890 pasos 3 y 12` |
| `deploy_record_strategy / stack / environment` Defaults de la estrategia | `—` | `—` | `—` | `—` | `deploy_record_strategy: strategy_deploy_k8s deploy_record_stack: openshift deploy_record_environment: dev` | `deploy_record.start / .finish deploy_record_strategy: strategy_deploy_k8s deploy_record_stack: openshift deploy_record_environment: dev pasos 3 y 12` |
| `deploy_record_facts_dir / log_dir` Defaults de la estrategia | `—` | `—` | `—` | `—` | `deploy_record_facts_dir: /etc/ansible/facts.d deploy_record_log_dir: /var/log/despliegues` | `deploy_record.start / .finish deploy_record_facts_dir: /etc/ansible/facts.d deploy_record_log_dir: /var/log/despliegues pasos 3 y 12` |
| `deploy_record_result` Lo define el block / rescue | `—` | `—` | `—` | `—` | `ok si el block terminó bien; failed si entró al rescue.` | `deploy_record.finish deploy_record_result: ok (o failed) paso 12` |

Las rutas `deploy_record_facts_dir` y `deploy_record_log_dir` se detallan en [Qué escribe deploy_record](#deploy-record-archivos): la primera es el directorio estándar de custom facts de Ansible; la segunda es nuestra y se puede cambiar.

### El playbook que recibe esas variables

`target` no entra a la estrategia: lo usa el playbook para elegir el clúster del inventario. El resto llega al rol con los mismos nombres, directamente desde las extra_vars: el playbook mínimo no declara `vars`. Las extra_vars son globales y pisan group_vars, host_vars y los valores del rol.

### deploy_k8s.yml

```yaml
# deploy_k8s.yml
- name: Desplegar manifiestos Kubernetes
  hosts: "{{ target }}"
  gather_facts: false
  roles:
    - strategy_deploy_k8s
```

### Cómo llegan las variables

```yaml
# El playbook no define vars ni vars_files.
# Las extra_vars del Job Template (JSON) y el inventario
# (group_vars, host_vars) llegan al rol con su propio nombre.
# Las extra_vars pisan a group_vars, host_vars y a los valores del rol.
# Con gathering = explicit en ansible.cfg no hace falta gather_facts.
```

Para ejecutarlo directamente, selecciona el inventario y el archivo de variables del entorno:

```bash
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy_k8s.yml -e @vars/deploy-k8s/dev.yml
```

En AAP, configura el Job Template con el playbook, inventario, credenciales y variables. El adaptador recibe la URL HTTPS y la autenticación desde el inventario y el gestor de secretos; devuelve una conexión usada para consultar, aplicar y verificar los objetos. El resultado de la estrategia se publica en `strategy_deploy_k8s_result`.

### Inventario: el alias y la conexión

El valor de `target` tiene que existir como host en el inventario. Ahí viven la URL de la API y el nombre de la credencial. El token no va en el inventario.

```yaml
# inventories/dev/hosts.yml  (extracto)
all:
  children:
    k8s_api:
      hosts:
        ocp-dev-pagos:

# inventories/dev/host_vars/ocp-dev-pagos.yml
ansible_connection: local
strategy_deploy_k8s_cluster: ocp-dev
strategy_deploy_k8s_api_url: https://api.ocp-dev.example.com:6443
strategy_deploy_k8s_environment: dev
strategy_deploy_k8s_secrets: [token]
strategy_deploy_k8s_secrets_map:
  token:
    path: apps/ocp-dev-pagos/serviceaccount#token

# inventories/dev/group_vars/k8s_api.yml
ansible_connection: local
strategy_deploy_k8s_flavor: openshift
strategy_deploy_k8s_auth: token
```

La prioridad crece desde los valores del rol, `group_vars` y `host_vars` hasta las `extra_vars`. Consulta el [mapa de variables por capa](#mapeo) para sus orígenes y destinos.

<a id="estrategia"></a>
## La estrategia, paso a paso

**Secuencia de despliegue y recuperación**

```mermaid
flowchart LR
 A["Job Template"] --> B["playbook"] --> C["deploy_record.start"] --> D["conexión y descarga"] --> E["clasificar y renderizar"] --> F["aplicar"] --> G["verificar rollout"] --> H["deploy_record.finish: resultado"]
 F -->|"si falla un paso"| I["rescue"]
 G -->|"si falla un paso"| I
 I --> J["rollback cuando corresponda y exista revisión"] --> K["verificar"] --> L["always: cierre y limpieza"]
 K -->|"si falla la recuperación"| M["registrar el fallo"] --> L
```

`strategy_deploy_k8s` es la única estrategia para los tres escenarios. Las piezas marcadas como son `secrets_ops.read` (adaptador de gestor de secretos), `k8s_ops.classify`, `k8s_ops.rollout_restart` y el propio rol de estrategia.

strategy_deploy_k8s: flujo con block, rescue y always

**strategy_deploy_k8s: flujo con block, rescue y always**

```mermaid
flowchart TD
 A["Entrada: artifact_url, artifact_sha256, namespace,<br/>k8s_manifest_kinds, k8s_restart_after_config"] --> B["1. secrets_ops.read: credenciales"] --> C["2. k8s_ops.connect: conexión y permisos"] --> D["3. deploy_record.start"]
 D --> E["4. file_ops.download: descarga, verifica SHA-256 y descomprime"] --> F["5. k8s_ops.classify: valida kinds y agrupa por namespace"] --> G["6. template_ops.render: placeholders si los hay"] --> H["7. k8s_ops.info: guarda estado anterior"] --> I["8. k8s_ops.apply: Secret → ConfigMap → Service → Deployment / StatefulSet → Route"] --> J{"¿Solo ConfigMap y flag true?"}
 J -->|"Sí"| K["9. k8s_ops.rollout_restart"] --> L["10. k8s_ops.rollout_status"]
 J -->|"No, hay workload"| L
 J -->|"No hay workload ni restart"| N["12. deploy_record.finish: OK o FALLÓ"]
 L --> N
 E & F & G & H & I & K & L -->|"si falla"| M["11. rescue: restaurar en orden inverso<br/>rollback de Deployment y apply del estado guardado"] --> N
```

1. `secrets_ops.read` (adaptador): trae el token del clúster y, si hace falta, la credencial del repositorio de artefactos.
2. `k8s_ops.connect`: valida la conexión al clúster y los permisos en el namespace de destino.
3. `deploy_record.start`: abre el registro del despliegue y lee el fact local de la versión anterior.
4. `file_ops.download`: baja el `tar.gz`, verifica el SHA-256 y lo descomprime.
5. `k8s_ops.classify` : lista los YAML con `file_ops.find`, lee el `kind` de cada documento (también si un archivo trae varios separados por `---`), valida que sea permitido (Secret, ConfigMap, Service, Deployment, StatefulSet, Route) y los agrupa por namespace y por kind (config, service, workload, route). Si un tipo declarado falta o no es permitido, falla aquí, sin tocar el clúster.
6. `template_ops.render`: reemplaza placeholders, si los hay (namespace, tag).
7. `k8s_ops.info`: guarda el estado actual de cada objeto, para poder revertir.
8. `k8s_ops.apply`: aplica en orden config, service, workload y route, en el namespace de destino.
9. `k8s_ops.rollout_restart` : solo si vino ConfigMap sin Deployment y el flag está en `true`.
10. `k8s_ops.rollout_status`: espera cada Deployment, si hubo Deployment o restart.
11. **Rescue.** Revierte en orden inverso: `k8s_ops.rollback` del Deployment y `k8s_ops.apply` del estado guardado en el paso 7 para el resto.
12. **Always.** `deploy_record.finish` cierra el registro con OK o FALLÓ. Escribe el fact local y una línea en el log, si corresponde.

<a id="deploy-record-archivos"></a>
### Qué escribe deploy_record

El rol deja constancia en **dos archivos**. Solo `finish` (paso 12) escribe, y solo si cambió la versión, el resultado no fue `ok` o no había registro anterior: una segunda corrida idéntica no genera cambios. `start` (paso 3) no escribe: lee el fact local para saber la versión anterior.

Estándar de Ansible

### Fact local

`/etc/ansible/facts.d/deploy_ms-pagos.fact`

* La carpeta `/etc/ansible/facts.d` es el directorio estándar de custom facts locales de Ansible. El formato JSON es el que Ansible acepta para esos archivos `.fact`.
* Ansible lo lee solo durante `gather_facts` y lo expone como `ansible_local.deploy_ms-pagos`. `start` también lo lee de forma directa, así funciona aunque el playbook tenga `gather_facts: false`.
* El contenido lo definimos nosotros: `version` (la versión activa), `estado_nodo` y `artifact_checksum`.
* `finish` lo escribe; `start` lo lee en el siguiente despliegue.
* La ruta se configura con `deploy_record_facts_dir`.

Nuestro (no es de Ansible)

### Log de despliegues

`/var/log/despliegues/ms-pagos.log`

* Este archivo no es de Ansible: el nombre y la ruta los definimos nosotros y se pueden cambiar (`deploy_record_log_dir`).
* Cada despliegue agrega una línea JSON con la versión intentada, el resultado (`ok`, `fallido` o `rollback`), la fecha y los orígenes de los secretos (nunca los valores).
* De forma opcional envía esa misma línea a un colector (`deploy_record_ship_url`).
* Rota por tamaño: `deploy_record_log_max_bytes` y `deploy_record_log_keep`.

<a id="escenarios"></a>
## Los tres escenarios, lado a lado

**Decisión según manifiestos**

```mermaid
flowchart TD
 A{"¿Qué contiene el paquete?"} -->|"Solo ConfigMap"| B["Aplicar ConfigMap"] --> C{"¿Se solicita reinicio?"}
 C -->|"Sí"| D["Reiniciar Deployment"]
 C -->|"No"| E["Sin reinicio"]
 A -->|"Solo Deployment"| F["Aplicar Deployment"] --> G["Verificar rollout"]
 A -->|"Ambos"| H["Aplicar ConfigMap y Deployment"] --> G
 A -->|"Falla validación"| I["Detener antes de aplicar"]
 B & D & F & H & G -->|"Fallo posterior"| J["Evaluar rollback"]
```

Lo que cambia es el contenido del paquete (lo arma el CI). La única diferencia en el JSON es `k8s_restart_after_config`, y solo importa cuando viene solo ConfigMap.

Tres escenarios de strategy_deploy_k8s

**Tres escenarios de strategy_deploy_k8s**

```mermaid
flowchart TD
 P["Preparación compartida: secrets_ops.read → k8s_ops.connect → deploy_record.start"] --> A{"Paquete"}
 A -->|"Caso A: solo Deployment; flag no aplica"| B["8. apply Deployment: imagen y tag del YAML"] --> C["10. rollout_status: espera réplicas"] --> Z["Always: deploy_record.finish"]
 B & C -->|"rescue"| D["11. rollback a imagen anterior por digest"] --> Z
 A -->|"Caso B: solo ConfigMap; flag true"| E["8. apply ConfigMap"] --> F{"¿flag true?"}
 F -->|"Sí"| G["9. rollout_restart del Deployment existente"] --> H["10. rollout_status"] --> Z
 F -->|"No"| Z
 E & G & H -->|"rescue"| I["11. apply ConfigMap anterior"] --> Z
 A -->|"Caso C: ConfigMap y Deployment; flag no aplica"| J["8. apply ConfigMap primero"] --> K["8. apply Deployment después"] --> L["10. rollout_status"] --> Z
 J & K & L -->|"rescue"| M["11. rollback Deployment primero"] --> N["apply ConfigMap anterior"] --> Z
```

**6. Los tres escenarios, lado a lado**

| Escenario | Contenido del paquete | JSON | Pasos del block que corren |
| --- | --- | --- | --- |
| Solo Deployment | `deployment.yml` | Sin flag | 8 y 10. El cambio de imagen dispara el rollout solo. |
| Solo ConfigMap | `configmap.yml` | `k8s_manifest_kinds: ["ConfigMap"]`, `k8s_restart_after_config: true` y `strategy_deploy_k8s_restart_targets` | 8, luego 9 si el flag está en `true`, luego 10. |
| ConfigMap y Deployment | Los dos | Sin flag | 8 (config primero) y 10, sin restart. |

## Comprobación y renovación del token

* `k8s_ops/token_check` pregunta al clúster si el token funciona y lee su vencimiento. Estados: `ok`, `por_vencer`, `vencido`, `inoperativo`.
* Si está `por_vencer`: exige un gestor de origen (`secrets_ops_sources.token`) y `token_serviceaccount.namespace` y `name`. Pide un token nuevo con **TokenRequest** (`k8s_ops/token_renew`), lo vuelve a comprobar, exige que venza después del anterior, lo **guarda en el gestor de origen** (`secrets_ops/write`) y lo usa.
* Si está `vencido` o `inoperativo`, falla: no se puede renovar con él.
* En modo `--check` solo se comprueba y no se renueva. Un token opaco que funciona sigue con un aviso (no tiene vencimiento legible).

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

Estado: el adaptador CyberArk requiere implementación y validación antes de su uso.

### 1 Idea en una frase

**Leer** se hace por el **CCP** (Central Credential Provider). **Escribir** se hace por la **API REST de PVWA**, porque el CCP solo lee. Escribir hace falta para guardar el token renovado de Kubernetes.

**Lectura (CCP)**

* Módulo oficial `cyberark.pas.cyberark_credential` (colección `cyberark.pas` 1.0.40, versión fijada).
* Autenticación de la aplicación: **AppID**, más las restricciones que configure CyberArk (máquinas, usuario del SO y, recomendado, **certificado de cliente / mTLS**).
* Consulta exacta: `Safe=…;Folder=…;Object=…`. El valor del secreto es el `Content` de la cuenta.

**Escritura (PVWA)**

1. Iniciar sesión: `cyberark.pas.cyberark_authentication` (`auth_type` = `cyberark`, `ldap` o `radius`).
2. Buscar la cuenta con `ansible.builtin.uri` (exige **exactamente una** coincidencia).
3. Actualizar con `cyberark.pas.cyberark_account` (`new_secret`).
4. **Cerrar sesión siempre** (logoff en `always`).
5. **Nunca crea cuentas:** si la cuenta no existe, falla.

Se usa **una cuenta de CyberArk por cada clave**: una cuenta guarda un solo secreto. Así, escribir una clave nunca toca a sus vecinas.

### 2 Opciones del backend (`secrets_ops_backend_options.cyberark`)

**Tabla: Opciones del backend ( secrets_ops_backend_options.cyberark )**

| Opción | Para | ¿Obligatoria? | Qué es | Regla |
| --- | --- | --- | --- | --- |
| `ccp_url` | Lectura | Sí (lectura) | URL del CCP | Empieza con `https://` (solo se admite `http://127.0.0.1` para pruebas). |
| `app_id` | Lectura | Sí (lectura) | AppID autorizado en el Safe (no es secreto) | Patrón `^[A-Za-z0-9_.-]+$`. |
| `validate_certs` | Lectura y escritura | Sí (ambas) | Verificar el certificado TLS | Booleano obligatorio, sin default escondido. |
| `timeout` | Lectura y escritura | Sí (ambas) | Tiempo de espera en segundos | Entero de 1 a 300. En lectura se usa como `connection_timeout` del CCP. |
| `client_cert` | Lectura | No | Ruta del certificado de cliente para mTLS (archivo) | Va junto con `client_key`; ruta absoluta. Si se declara y falta el archivo, la lectura falla. |
| `client_key` | Lectura | No | Ruta de la clave del certificado de cliente | Igual que `client_cert`. |
| `reason` | Lectura | No | Texto de motivo que se envía al CCP | Texto libre sin `;`. |
| `pvwa_url` | Escritura | Sí (escritura) | URL de PVWA | Igual que `ccp_url` en cuanto a HTTPS. |
| `username_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae el usuario de PVWA | Patrón `^[A-Z_][A-Z0-9_]*$`. Es el nombre de la variable, no el usuario. |
| `password_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae la contraseña de PVWA | Igual. La contraseña llega por el entorno, nunca en el YAML. |
| `auth_type` | Escritura | No | Método de login en PVWA | `cyberark`, `ldap` o `radius`. Si se omite: `cyberark`. Sin Windows integrado ni certificado para PVWA. |
| `concurrent_session` | Escritura | No | Permite sesión concurrente | Booleano; si se omite: `false`. |

* `read` exige `ccp_url`, `app_id`, `validate_certs` y `timeout`. `write` exige `pvwa_url`, `username_env`, `password_env`, `validate_certs` y `timeout`.
* Ninguna opción lleva valores secretos. La CA corporativa se instala en el almacén de confianza del control node o se usa `SSL_CERT_FILE` del entorno (los módulos no tienen `ca_path`).
* No hay reintentos dentro del adaptador. Un gestor caído pasa al respaldo en lectura; en escritura falla (no hay cadena de respaldo).

### 3 Formato del mapa: `Safe[/Folder]#Object`

Cada entrada de `secrets_map` tiene `path` y, si hace falta, `backends.cyberark`. Para CyberArk la ubicación es `Safe[/Folder]#Object`. `Folder` es opcional y por defecto es `Root`.

```text
# EJEMPLOS de ubicación (ficticios)
SAFE-EJEMPLO#ocp-deploy-token            # Safe = SAFE-EJEMPLO, Folder = Root, Object = ocp-deploy-token
SAFE-EJEMPLO/Root#ocp-deploy-token       # igual, con la carpeta escrita
SAFE-EJEMPLO/Carpeta/Sub#ocp-deploy-token # carpetas anidadas
```

* `Object` = lo que va después de `#`. Si la ruta no tiene `/`: `Safe` = la ruta y `Folder` = `Root`. Si tiene `/`: el primer segmento es el Safe y el resto la carpeta.
* Safe, Folder y Object solo pueden usar los caracteres del patrón: sin espacios, `;`, `+`, `&` ni `%`.
* `Safe` o `Folder` vacíos (por ejemplo `APP/` o `/X`) son inválidos.

### 4 Qué pasa con los errores (resumen del diseño)

**Tabla: Qué pasa con los errores (resumen del diseño)**

| Situación | Lectura (CCP) | Escritura (PVWA) |
| --- | --- | --- |
| Encontrado (200 con `Content`) | Se resuelve | Se actualiza |
| No existe (404) | Queda pendiente y sigue al siguiente gestor | Falla: la cuenta no existe o falta *List Accounts*. No se crea. |
| Caído (sin conexión, timeout, 5xx) | Pasa al gestor de respaldo | Falla (no hay respaldo) |
| Credencial, AppID, certificado o permiso inválido (400, 401, 403) | Falla en el acto, no pasa al respaldo | Falla |

Detalle completo de códigos y mensajes en la especificación (secciones 7 a 9).

### 5 Variables de entorno que se necesitan

**Tabla: Variables de entorno que se necesitan**

| Variable de entorno | Contenido | Cuándo |
| --- | --- | --- |
| (ninguna para leer) | La lectura por CCP se autentica con AppID y certificado de cliente, sin usuario ni clave. | Lectura |
| La que nombre `username_env`, p. ej. `CYBERARK_PVWA_USERNAME` | Usuario de PVWA (valor ficticio: `usuario-ficticio`) | Escritura (renovación del token) |
| La que nombre `password_env`, p. ej. `CYBERARK_PVWA_AUTH` | Contraseña de PVWA (valor ficticio: `<PASSWORD>`) | Escritura (renovación del token) |

Los nombres de ejemplo son los de la especificación; la especificación no fija nombres obligatorios. Llegan como **variables de entorno** inyectadas por la credencial del Job Template; nunca en el YAML ni en el JSON.

### 6 Checklist: qué pedirle al equipo de CyberArk

* ☐ URL del **CCP** y URL de **PVWA** (HTTPS), y la **CA corporativa** para instalarla en el control node o EE.
* ☐ **AppID** creado y autorizado en el Safe, con el permiso *Retrieve*; restricciones por máquina, usuario del SO y certificado de cliente.
* ☐ **Certificado de cliente** (y su clave) para mTLS, si se usa.
* ☐ **Safe** y **nombres de los objetos** (uno por clave: token, CA…).
* ☐ **Usuario de aplicación** en PVWA (tipo `cyberark`, `ldap` o `radius`) con **permisos mínimos**: *List Accounts* y *Update password value* en los Safes usados. Nada más.
* ☐ **CPM desactivado** en las cuentas usadas como secretos de aplicación (ver Requisito: CPM desactivado).
* ☐ Red: el control node o EE debe alcanzar el CCP y PVWA por HTTPS.

### 7 Requisito: CPM desactivado

**CPM** es el Central Policy Manager de CyberArk, que rota contraseñas automáticamente. Si rota el token de Kubernetes por su cuenta, el valor guardado dejaría de servir. Por eso **las cuentas del token deben tener la gestión automática del CPM desactivada**. El token lo renueva la propia estrategia cuando está por vencer.

Otras notas del diseño: PVWA recorta espacios al inicio y al final del valor al actualizarlo, por lo que el adaptador rechaza valores con esos espacios. Todo lo que toca valores o credenciales lleva `no_log: true`.

Documentación pública de diseño. Todos los nombres, URL y valores son de ejemplo. Sin secretos.