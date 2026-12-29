# k8s_ops

Opera recursos de Kubernetes y OpenShift desde el host lógico local del inventario dentro del Execution Environment. `connect` arma la sesión con un adaptador por sabor de clúster (vanilla, openshift, eks, aks, gke, oke) y comprueba que el clúster es del sabor declarado; las operaciones sobre recursos reciben esa sesión en `k8s_ops_connection` y usan `kubernetes.core`.

**Manejo de errores:** rol primitivo, atómico e idempotente. Propaga los errores de operación: el error sube a la estrategia que lo incluyó, que es la única que hace rollback. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

**Colecciones:** `kubernetes.core` (k8s, k8s_info, k8s_cluster_info, k8s_scale) y `community.okd` (openshift_auth) (versiones fijas en `ansible-platform/requirements.yml`). Necesita la biblioteca Python `kubernetes` en el EE y, según el sabor, `aws`, `kubelogin`, `gke-gcloud-auth-plugin` u `oci` en el entorno de ejecución.

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí |
| Vuelta atrás | `rollback` a la imagen guardada con `info` y `k8s_ops_save_as`, y `rollout_status`. |

Las operaciones `token_check` y `token_renew` funcionan antes de `connect`: la primera consulta el clúster y lee el vencimiento del JWT localmente sin validar su firma; un token operativo sin `exp` legible produce `ok` con `exp_conocida: false`. La segunda solicita un token mediante TokenRequest. El servidor puede acortar la duración solicitada y el token anterior no se revoca. La estrategia debe comprobar el nuevo token y guardarlo de forma segura.

## Entry points

- `token_check` (`tasks_from: token_check`): Comprueba el acceso y el vencimiento local del token.
- `token_renew` (`tasks_from: token_renew`): Solicita un token para un ServiceAccount.
- `classify` (`tasks_from: classify`): Clasifica manifiestos; `k8s_ops_reject_jinja` permite rechazar marcadores Jinja.
- `connect` (`tasks_from: connect`): Arma la sesión con el clúster según su sabor y comprueba que responde y es del sabor declarado.
- `apply` (`tasks_from: apply`): Aplica (server-side apply, field manager ansible) o borra manifiestos.
- `info` (`tasks_from: info`): Lee recursos del clúster sin cambiar nada.
- `rollout_status` (`tasks_from: rollout_status`): Espera a que un Deployment termine su despliegue y, opcionalmente, que los pods corran la imagen con el digest esperado.
- `rollback` (`tasks_from: rollback`): Vuelve un contenedor de un Deployment a la imagen anterior (por digest).
- `scale` (`tasks_from: scale`): Cambia las réplicas de un Deployment o StatefulSet.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`. Ningún valor del entorno va en duro: lo que el rol necesita llega por variables desde la estrategia (`strategy_x_*` en el ejemplo) y lo opcional se reenvía al módulo con `default(omit)`.

## Ejemplo

```yaml
- name: Conectar con el clúster de la aplicación
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: connect
    apply:
      no_log: true
  no_log: true
  vars:
    k8s_ops_cluster: "{{ strategy_x_cluster }}"
    k8s_ops_flavor: "{{ k8s_clusters[strategy_x_cluster].flavor }}"
    k8s_ops_api_url: "{{ k8s_clusters[strategy_x_cluster].api_url }}"
    k8s_ops_auth: "{{ k8s_clusters[strategy_x_cluster].auth }}"
    k8s_ops_ca_path: "{{ k8s_clusters[strategy_x_cluster].ca_path }}"
    k8s_ops_token: "{{ app_secrets.k8s_token }}"

- name: Aplicar los manifiestos
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: apply
    apply:
      no_log: true
  no_log: true
  vars:
    k8s_ops_connection: "{{ k8s_ops_session }}"
    k8s_ops_namespace: "{{ strategy_x_namespace }}"
    k8s_ops_template: "{{ strategy_x_manifest_template }}"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `connect`

Arma la sesión con el clúster según su sabor y comprueba que responde y es del sabor declarado.

**Cuándo usarla:** Al inicio de una estrategia de Kubernetes, antes de operar sobre el clúster (strategy_deploy_k8s conecta dentro del block, ver ADR-011), para armar la sesión y comprobar que es del sabor declarado en la CMDB.

**Salida:** k8s_ops_session (sesión para las demás operaciones; nunca se imprime) y k8s_ops_result (cluster, flavor, version).

```yaml
- name: Pagos | Conectar con el clúster de producción
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: connect
  vars:
    k8s_ops_cluster: ocp-prod-lima
    k8s_ops_flavor: openshift
    k8s_ops_api_url: https://api.ocp-prod.example.com:6443
    k8s_ops_auth: token
    k8s_ops_ca_path: /etc/pki/ansible/ocp-prod-ca.crt
    k8s_ops_token: '{{ app_secrets.ocp_deployer_token }}'
```

### `token_check`

Comprueba acceso y vencimiento local de un token.

**Cuándo usarla:** Antes de conectar, para comprobar el acceso y vencimiento del token.

**Salida:** k8s_ops_result con estado y exp_conocida.

```yaml
- name: Pagos | Comprobar token de conexión
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: token_check
  vars:
    k8s_ops_api_url: https://api.example.com:6443
    k8s_ops_token: '{{ app_secrets.token }}'
    k8s_ops_token_min_days: 15
```

### `token_renew`

Solicita un token mediante TokenRequest.

**Cuándo usarla:** Para solicitar un token del ServiceAccount con un token operativo.

**Salida:** k8s_ops_result.token, que debe comprobarse y guardarse como secreto.

```yaml
- name: Pagos | Solicitar token de conexión
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: token_renew
  vars:
    k8s_ops_api_url: https://api.example.com:6443
    k8s_ops_token: '{{ app_secrets.token }}'
    k8s_ops_namespace: despliegue
    k8s_ops_name: despliegue
    k8s_ops_token_duration: 2592000
```

### `apply`

Aplica (server-side apply, field manager ansible) o borra manifiestos.

**Cuándo usarla:** Para aplicar los manifiestos de la aplicación (Deployment, Service, Route) con la imagen por digest.

**Salida:** k8s_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Aplicar los manifiestos
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: apply
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_namespace: pagos
    k8s_ops_template: /opt/ansible/manifiestos/pagos-api.yml.j2
```

### `info`

Lee recursos del clúster sin cambiar nada.

**Cuándo usarla:** Para leer un recurso antes de cambiarlo (por ejemplo la imagen actual del Deployment, para la vuelta atrás).

**Salida:** k8s_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Leer el Deployment actual
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: info
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_kind: Deployment
    k8s_ops_api_version: apps/v1
    k8s_ops_name: pagos-api
    k8s_ops_namespace: pagos
    k8s_ops_save_as: k8s_app_anterior
```

### `rollout_status`

Espera a que un Deployment termine su despliegue y, opcionalmente, que los pods corran la imagen con el digest esperado.

**Cuándo usarla:** Después de apply o rollback, para esperar a que el Deployment termine y corra el digest esperado.

**Salida:** k8s_ops_result (resultado del módulo: changed, failed y los datos que devuelve) y k8s_ops_pending.

**Espera por tramos:** con `k8s_ops_allow_pending: true`, vencer `k8s_ops_wait_timeout` no falla: devuelve `k8s_ops_pending: true` sin evaluar el resultado, para que quien llama haga otra tarea (por ejemplo renovar un lock) y vuelva a llamar. Cualquier otro error sigue fallando. Por defecto es `false` y el comportamiento no cambia.

```yaml
- name: Pagos | Esperar el despliegue en el clúster
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: rollout_status
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_name: pagos-api
    k8s_ops_namespace: pagos
    k8s_ops_wait_timeout: 600
    k8s_ops_expected_image: registry.example.com/pagos/pagos-api@sha256:0000000000000000000000000000000000000000000000000000000000000000
```

### `rollback`

Vuelve un contenedor de un Deployment a la imagen anterior (por digest).

**Cuándo usarla:** En la vuelta atrás, para devolver el contenedor a la imagen anterior por digest.

**Salida:** k8s_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Volver a la imagen anterior
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: rollback
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_name: pagos-api
    k8s_ops_namespace: pagos
    k8s_ops_container: pagos-api
    k8s_ops_previous_image: registry.example.com/pagos/pagos-api@sha256:0000000000000000000000000000000000000000000000000000000000000000
```

### `scale`

Cambia las réplicas de un Deployment o StatefulSet.

**Cuándo usarla:** Para bajar a cero un Deployment antes de una migración de base y volver a subirlo después.

**Salida:** k8s_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Bajar el worker a cero réplicas
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: scale
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_kind: Deployment
    k8s_ops_name: pagos-worker
    k8s_ops_namespace: pagos
    k8s_ops_replicas: 0
    k8s_ops_wait_timeout: 120
```

### `rollout_restart`

Reinicia un Deployment o StatefulSet mediante una anotación.

**Cuándo usarla:** Después de actualizar configuración consumida por la carga de trabajo.

**Salida:** k8s_ops_result con el resultado del parche.

```yaml
- name: Pagos | Reiniciar el Deployment tras el cambio de configuración
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: rollout_restart
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_kind: Deployment
    k8s_ops_name: pagos-api
    k8s_ops_namespace: pagos
    k8s_ops_restart_token: release-1.4.2
```

### `classify`

Clasifica manifiestos del host de la ejecución por namespace y tipo.

**Cuándo usarla:** Antes de consultar permisos y aplicar manifiestos.

**Salida:** Mapa k8s_ops_classified por namespace con listas base, config, service, workload, hpa y route.

```yaml
- name: Pagos | Clasificar los manifiestos del paquete
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: classify
  vars:
    k8s_ops_directory: /opt/apps/pagos-api/releases/1.4.2/manifiestos
    k8s_ops_namespace: pagos
    k8s_ops_reject_jinja: true
    k8s_ops_kinds:
      - ConfigMap
      - Deployment
      - Service
```

### `check_access`

Comprueba permisos para los recursos clasificados.

**Cuándo usarla:** Antes de aplicar recursos clasificados.

**Salida:** Falla si falta alguno de los permisos necesarios.

```yaml
- name: Pagos | Comprobar permisos en los namespaces del paquete
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: check_access
  vars:
    k8s_ops_connection: '{{ k8s_ops_session }}'
    k8s_ops_classified: '{{ k8s_ops_classified }}'
```

## Clasificación, permisos y reinicio

`classify` busca y lee todos los documentos YAML en el host donde corre la tarea (el host lógico de k8s_deploy_targets, que se ejecuta localmente en el Execution Environment) y agrupa cada objeto por namespace en `base`, `config`, `service`, `workload`, `hpa` y `route`. `base` reúne ServiceAccount, PersistentVolumeClaim, PodDisruptionBudget y NetworkPolicy: se aplica antes que el resto, pasa por la revisión de permisos y el dry-run, pero no es una carga (no se espera su rollout ni dispara reinicios). `k8s_ops_kinds` declara los tipos que deben aparecer; no filtra objetos. Un tipo del catálogo que aparezca en el paquete sin estar declarado también se rechaza: la declaración y el contenido deben coincidir exactamente. Si falta un tipo declarado o cualquier tipo está fuera del catálogo, falla antes de aplicar. El catálogo incluye Secret, ConfigMap, Service, Deployment, StatefulSet, HorizontalPodAutoscaler, Route, ServiceAccount, PersistentVolumeClaim, PodDisruptionBudget y NetworkPolicy (cubre todo lo que renderiza el chart k8s-app); `k8s_ops_allowed_kinds` puede restringirlo. La opción booleana `k8s_ops_reject_jinja`, por defecto false, rechaza las aperturas Jinja `{{`, `{%` y `{#` en todos los archivos .yml y .yaml recursivamente antes de clasificarlos; informa el archivo relativo y el tipo de marcador sin mostrar el contenido. Con la opción en false esa revisión no rechaza esas aperturas; un archivo que no sea UTF-8 válido se rechaza siempre. Los archivos deben ser YAML válido y `kind`, `apiVersion` y `metadata` deben ser literales. Los facts solo contienen referencias a documentos, nunca sus contenidos.

`check_access` consulta SelfSubjectAccessReview para get, create, patch, update y delete de cada tipo y namespace clasificado, y list de pods donde hay workloads; falla si falta un permiso. `rollout_restart` parchea la anotación de la plantilla de un Deployment o StatefulSet y admite check mode. Sin `k8s_ops_restart_token` cada ejecución reinicia; una marca estable igual a la existente evita otro cambio. `rollout_status` y `rollback` admiten ambos tipos. Para StatefulSet, `rollout_status` exige réplicas actualizadas y revisiones coincidentes; rechaza la estrategia `OnDelete`, que requiere actualización manual.

## Sabores y autenticación

| `k8s_ops_flavor` | `k8s_ops_auth` | Qué hace `connect` | Binario en el EE |
|---|---|---|---|
| `vanilla` | `token`, `client_cert` | Token de ServiceAccount en `api_key` o certificado de cliente | ninguno |
| `openshift` | `token`, `oauth` | Token de ServiceAccount, o usuario y clave canjeados por un token OAuth (`community.okd.openshift_auth`) | ninguno |
| `eks` | `exec_iam` | kubeconfig en memoria con `aws eks get-token` (rol IAM del nodo de control o del EE) | `aws` |
| `aks` | `exec_msi`, `exec_workloadidentity`, `exec_spn` | kubeconfig en memoria con `kubelogin get-token` (identidad administrada, workload identity o service principal) | `kubelogin` |
| `gke` | `exec_adc` | kubeconfig en memoria con `gke-gcloud-auth-plugin` (Application Default Credentials) | `gke-gcloud-auth-plugin` |
| `oke` | `exec_instance_principal`, `exec_api_key` | kubeconfig en memoria (v2.0.0) con `oci ce cluster generate-token` | `oci` |

Reglas:

- La salida de `connect` es `k8s_ops_session` (nunca se imprime). Las demás operaciones la reciben
  en `k8s_ops_connection` (`"{{ k8s_ops_session }}"` en la estrategia). Los nombres distintos evitan
  la recursión de una variable que se define con su propio valor.
- Con token, el token va en `api_key`, que el módulo enmascara. Con `exec_*`, la sesión es un
  kubeconfig sin secretos: el binario pide un token corto en cada llamada. `exec_spn` es la única
  excepción (la clave del service principal va en el entorno del exec) y por eso toda tarea que
  recibe la sesión lleva `no_log`.
- `connect` falla si el clúster no es del sabor declarado (por ejemplo, un OpenShift declarado como
  vanilla o un EKS declarado como GKE), antes de tocar nada.
- Toda llamada que recibe la sesión debe ir con `apply: {no_log: true}` y `no_log: true` en la
  estrategia (regla `no-log-include` de `check_rules.py`).
- DeploymentConfig no está soportado (deprecado en OpenShift 4.14); ImageStream no se usa: la imagen
  se fija por digest.
- Sin probar contra clústeres reales: la lógica se verificó con validación estática, syntax-check y
  ansible-lint.

Los archivos YAML que no sean manifiestos Kubernetes, incluidos archivos sin metadata, se rechazan. La revisión de permisos SelfSubjectAccessReview con `kubernetes.core.k8s` no se ha contrastado con una API real.

## token_check y token_renew

`token_check` recibe `k8s_ops_api_url`, `k8s_ops_token` y opcionalmente `k8s_ops_ca_path` y `k8s_ops_token_min_days` (15 por defecto). Devuelve `k8s_ops_result.estado`: `ok`, `por_vencer`, `vencido` o `inoperativo`, y `exp_conocida`. El acceso se comprueba con `k8s_cluster_info`; el vencimiento se lee localmente y no verifica la firma.

`token_renew` recibe la URL, token y CA anteriores, además de `k8s_ops_namespace` y `k8s_ops_name` del ServiceAccount. `k8s_ops_token_duration` solicita 2592000 segundos por defecto y `k8s_ops_token_timeout` espera 10 segundos por defecto. Devuelve el secreto en `k8s_ops_result.token`. Un fallo de la solicitud interrumpe la operación.

### render_manifests y dry_run

`render_manifests` renderiza un chart y registra checksums SHA-256. `dry_run` valida en el servidor los objetos clasificados, en orden, antes de aplicar.
