# Estrategia de Credenciales y Secretos en Ansible Core — Arquitectura de 3 Planos y Guía del Proveedor Central

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

**Repositorio de referencia:** este repositorio (`public-docs-rules`, rama `main`) **Directorio base:** `ansible-platform/` **Alcance:** Gestión de credenciales y ciclo de vida de secretos en Ansible Core puro (sin servidores adicionales), lista para operar hoy con un proveedor central de credenciales, un gestor de secretos compatible con KV v2 y variables de entorno, y portable sin cambios a AAP u otro orquestador. La ejecución ocurre siempre dentro del Execution Environment descrito en la [guía golden path](../golden-path-deploy-k8s/index.md#plano-ejecucion).

---

## 1. Resumen ejecutivo: qué problema resuelve y por qué es el estándar de la industria

Un Golden Path de despliegue (hoy `roles/deploy_k8s`, mañana los equivalentes para VMs o bases de datos) debe tener una única responsabilidad: **desplegar de forma idempotente y segura**. Si un rol de despliegue incorpora lógica de conexión a un proveedor central de credenciales, renovación de tokens o evaluación de fechas de vencimiento, el acoplamiento rompe la plataforma:

- Cada gestor de secretos nuevo que entre en la organización obliga a modificar, probar y volver a certificar todos los roles de despliegue.  
- Un fallo en una API administrativa de rotación bloquea despliegues operativos que solo necesitaban leer una credencial vigente.  
- Los permisos mínimos de despliegue (solo lectura de credenciales) se mezclan con permisos privilegiados de escritura y rotación.

### Cero servidores ni licencias nuevas que instalar

Toda la estrategia corre en **Ansible Core puro** con código propio versionado dentro de `ansible-platform/`. No requiere desplegar agentes, proxies ni servidores adicionales. El día en que se adopte Red Hat AAP u otro orquestador, el contrato de entrada del Golden Path (`deploy_k8s_credentials`) permanece idéntico sin tocar una sola línea de `roles/deploy_k8s`.

---

## 2. La Arquitectura de 3 Planos Desacoplados

La plataforma separa de forma estricta **usar** una credencial, **inyectarla** en memoria y **gestionar su ciclo de vida**:

| Plano | Componentes en el repo | Responsabilidad única | Cuándo se ejecuta | Conocimiento de gestores de secretos |
| :---- | :---- | :---- | :---- | :---- |
| **Plano 1 — Despliegue** | `roles/deploy_k8s`, `roles/file_ops`, `roles/k8s_ops`, `playbooks/deploy-k8s.yml` | Desplegar artefactos y manifiestos usando credenciales ya resueltas en memoria. | En cada despliegue (CI/CD o manual). | **0 % (ciego).** Solo conoce el mapa `deploy_k8s_credentials`. |
| **Plano 2 — Inyección en el borde** | `plugins/lookup/secret.py`, `vars/deploy-k8s/*.yml` | Resolver cada credencial en memoria desde 1 o N gestores al evaluar las variables de entrada. | En el contenedor del Execution Environment justo antes de iniciar el rol. | **Solo lectura.** Conoce adaptadores registrados en `ADAPTERS`. |
| **Plano 3 — Ciclo de vida y rotación** | `roles/secrets_ops`, `roles/strategy_secrets_lifecycle`, `playbooks/secrets-lifecycle.yml` | Auditar fechas de vencimiento y ejecutar o disparar rotaciones sobre N secretos en N gestores. | Por cron, pipeline programado o bajo demanda. | **Lectura, escritura y rotación** encapsuladas por backend en `secrets_ops`. |

Consulta también la [guía golden path](../golden-path-deploy-k8s/index.md) y el código de [lookup de secretos](../../../ansible-platform/plugins/lookup/secret.py), [operaciones de secretos](../../../ansible-platform/roles/secrets_ops/README.md), [ciclo de vida](../../../ansible-platform/roles/strategy_secrets_lifecycle/README.md) y los ejemplos del [proveedor central](../../../ansible-platform/vars/deploy-k8s/example-central-provider.yml), [múltiples gestores](../../../ansible-platform/vars/deploy-k8s/example-multivault.yml) y [ciclo de vida](../../../ansible-platform/vars/secrets-lifecycle/example-multivault.yml).

### Backends y nombres

Los backends se nombran por categoría, no por producto. Son los mismos identificadores en el lookup (`ANSIBLE_SECRET_BACKEND` o `backend=`) y en `secrets_ops` (`tasks/backends/<backend>.yml`):

| Backend | Qué es | Plano 2 (lectura) | Plano 3 (lectura, escritura, rotación) |
| :---- | :---- | :---- | :---- |
| `central_provider` | Proveedor central de credenciales | Sí | Lectura, escritura y rotación |
| `kv_v2` | Gestor de secretos compatible con KV v2 | Sí | Lectura y escritura |
| `env` | Variables de entorno | Sí | Lectura |

Los gestores compatibles con KV v2 comparten un solo backend porque comparten el protocolo. No hay alias con nombres anteriores.

### Rutas genéricas y traducción nativa

El término del lookup y el `path` de cada secreto son siempre rutas genéricas: `<ámbito>/<objeto>` o `<ámbito>/<entorno>/<nombre>`, en minúsculas, con segmentos no vacíos formados por letras, dígitos y los separadores `.`, `_` y `-`, y sin espacios ni `;`, `+`, `&` o `%`. Ejemplos: `cluster/ocp-dev/sa-deploy-app-demo`, `artifacts/repo-user`, `artifacts/repo-password`. La única excepción es el backend `env`, cuyo término es el nombre de la variable de entorno.

Cada adaptador traduce la ruta a su sintaxis nativa por dentro y rechaza los términos que ya vengan en sintaxis nativa:

- **`kv_v2`:** la ruta es relativa al mount (`/v1/<mount>/data/<ruta>`).
- **`central_provider`:** regla determinista. El último segmento es el objeto; el penúltimo es el contenedor y se pasa a mayúsculas; un primer segmento adicional (el ámbito) solo clasifica la ruta. Se admiten dos o tres segmentos. Así, `cluster/ocp-dev/sa-deploy-app-demo` consulta el contenedor `OCP-DEV` y el objeto `sa-deploy-app-demo`, y `artifacts/repo-user` consulta `ARTIFACTS` y `repo-user`.

La misma regla vive en `plugins/lookup/secret.py` (Plano 2) y en los filtros `secret_path_valid`, `central_parts` y `central_query` de `roles/secrets_ops/filter_plugins/secrets_metadata.py` (Plano 3), con pruebas para la traducción en ambos.

### Detalle del Plano 1 — Despliegue (`roles/deploy_k8s`)

`roles/deploy_k8s` es completamente ciego al proveedor central de credenciales, al gestor compatible con KV v2 y a las variables de entorno. Su único contrato de entrada para autenticación consiste en:

- `deploy_k8s_credentials` (diccionario obligatorio, `required: true`, `no_log: true`): mapa nombrado donde cada clave representa una credencial resuelta.  
- `deploy_k8s_cluster.credential_ref` (referencia al mapa para autenticar contra la API del clúster).  
- `deploy_k8s_artifact_credential_ref` (opcional; referencia al mapa cuando el repositorio de artefactos, por ejemplo un servidor HTTPS interno, requiere autenticación).

**Tipos de credencial soportados en `deploy_k8s_credentials`:**

| Tipo (`type`) | Campos esperados | Comportamiento técnico relevante |
| :---- | :---- | :---- |
| `bearer` | `token` | En descarga de artefactos, `roles/file_ops/tasks/download_auth.yml` valida ausencia de `\r\n`, envía `Authorization: Bearer <token>`, configura `unredirected_headers: [Authorization]` para no filtrar el token en redirecciones y desactiva `use_netrc: false`. |
| `basic` | `username`, `password` | Autenticación HTTP básica con `force_basic_auth: true` y verificación SHA-256 obligatoria del artefacto. |
| `mtls` | `client_cert`, `client_key` | Certificado y llave cliente para autenticación del clúster; la descarga de artefactos admite solo `basic` y `bearer`. |

**Política de fallo rápido de autenticación:** si el servidor de artefactos responde `401` o `403` durante la descarga autenticada, la ejecución falla con `ERR_AUTH_REJECTED` sin reintentar la descarga. No reintenta con la misma credencial para evitar bloqueos de cuenta en directorios corporativos o ruido en alertas de seguridad.

### Detalle del Plano 2 — Inyección en el borde en memoria (`plugins/lookup/secret.py`)

El lookup plugin `secret` se ejecuta dentro del contenedor del Execution Environment (habilitado vía `lookup_plugins = ./plugins/lookup` en `ansible-platform/ansible.cfg`) al evaluar el YAML de entrada (`vars/deploy-k8s/*.yml`). En plataformas como AAP o CI/CD, este mismo plano puede sustituirse por un External Credential Plugin o un pre-paso CLI sin cambiar `deploy_k8s`.

- **Registro extensible:** mantiene un diccionario global `ADAPTERS` y la función `register_adapter(name, handler)`.  
- **Tres adaptadores incluidos de serie:** `central_provider`, `kv_v2` y `env`.  
- **Multi-gestor en una sola corrida:** cada invocación de `lookup('secret', ...)` acepta el argumento `backend='...'`, lo que permite traer el token del clúster desde el proveedor central y las credenciales del repositorio de artefactos desde un gestor compatible con KV v2 en el mismo despliegue.  
- **Protección de memoria y logs:** cuando está disponible `register_secret` registra cada valor resuelto mediante `ansible.module_utils.secrets.register_secret` para redacción automática en salidas; en versiones anteriores se combina con `no_log: true`. Los errores nunca imprimen el valor del secreto.

### Detalle del Plano 3 — Ciclo de Vida y Rotación (`secrets_ops` + `strategy_secrets_lifecycle`)

Corre desacoplado de cualquier despliegue mediante `playbooks/secrets-lifecycle.yml`:

- **`mode: audit`:** consulta cada secreto listado en `strategy_secrets_lifecycle_items`, evalúa su metadato de vencimiento contra `warn_before_days`, clasifica el estado (`valid`, `expiring`, `expired`, `expiry_unknown`) y emite un reporte sanitizado (`strategy_secrets_lifecycle_report`).  
- **`mode: rotate`:** sobre los secretos vencidos (`expired`), por vencer (`expiring`) o marcados con `force_rotate: true`, ejecuta la estrategia configurada (`vault_managed` o `renew_and_write`); `none` omite la rotación. `vault_managed` está implementada para el proveedor central de credenciales.

---

## 3. Reglas del estándar de ingeniería (arquitectura Ansible Core de 3 capas)

Todo el código de `ansible-platform/` respeta una arquitectura estricta de tres capas para evitar lógica duplicada y asegurar auditabilidad:

### Capa 1 — Roles atómicos (`roles/secrets_ops`)

- **Una capacidad por entrypoint:** `tasks/read.yml`, `tasks/write.yml` y `tasks/rotate.yml`, cada uno con su contrato declarado en `roles/secrets_ops/meta/argument_specs.yml`.  
- **Sin bloques `rescue`:** los roles atómicos no ocultan ni compensan errores de negocio; fallan de forma explícita y delegan la recuperación o reporte a la Capa 2.  
- **Fallback real y seguro en `read`:** permite una cadena ordenada (`secrets_ops_backend` + `secrets_ops_fallback`). Un `404` (secreto no encontrado) pasa al siguiente gestor de la lista; un `401`, `403` o `500` falla de inmediato sin saltar al respaldo.  
- **Escritura no destructiva en KV v2 (`tasks/backends/write_kv_v2.yml`):** antes de escribir, lee el objeto existente y fusiona la clave nueva para no borrar claves hermanas almacenadas en la misma ruta.

### Capa 2 — Roles estratégicos (`roles/strategy_secrets_lifecycle`)

- **Estructura uniforme:** `preflight` (`tasks/validate.yml`) → `block` → `rescue` → `always`.  
- **100 % desacoplada de nombres concretos de gestores:** no contiene condicionales del tipo `if backend == '<nombre>'`. Valida únicamente que el formato del nombre `backend` sea válido y que exista su entrada correspondiente en `strategy_secrets_lifecycle_backend_options`.  
- **Reporte sanitizado garantizado en `always`:** ante fallos durante el procesamiento (`ERR_SECRETS_LIFECYCLE`; la validación inicial ocurre antes del bloque), limpia variables temporales (`__lifecycle_secret`, `__lifecycle_renewed`) y publica `strategy_secrets_lifecycle_report` únicamente con metadatos seguros (`id`, `backend`, `status`, `expiry`, `days_remaining`, `rotation_strategy`, `action`, `changed`, `error`).

### Capa 3 — Playbooks delgados (`playbooks/deploy-k8s.yml`, `playbooks/secrets-lifecycle.yml`)

- Cada playbook invoca **un solo rol estratégico**, con `gather_facts: false` cuando no se requieren facts del sistema. No contienen tareas sueltas ni lógica condicional.

### Variables operativas y seguridad transversal

- **Contratos estrictos:** las variables operativas obligatorias se declaran con `required: true` en `meta/argument_specs.yml` y se suministran desde archivos YAML externos (`vars/`). Nunca se colocan valores de cliente o entorno en `defaults/main.yml`.  
- **Validación estricta de esquema URL:** tanto `plugins/lookup/secret.py` como `roles/secrets_ops` exigen `^(https://|http://127\.0\.0\.1(:[0-9]+)?(/|$))`. Se rechaza HTTP en texto plano hacia cualquier host remoto.  
- **Limpieza y cierre de sesión de administración garantizado:** las operaciones contra la API de administración del proveedor central envuelven el flujo en `block` / `always` para cerrar la sesión (`POST /PasswordVault/API/Auth/Logoff`) y vaciar en memoria `secrets_ops_admin_login`, `secrets_ops_admin_search`, `__secrets_ops_values`, `__central_results` y `__kv_results`.  
- **Cero secretos en logs:** `no_log: true` en todas las tareas que tocan credenciales, `register_secret` en el lookup plugin y mensajes de error sanitizados.

---

## 4. Guía práctica paso a paso: cómo integrar el proveedor central de credenciales hoy

### Distinción crítica en el proveedor central (banca / enterprise)

En un proveedor central de credenciales existen dos superficies API distintas con modelos de permisos y propósitos diferentes. Confundirlas suele trabar aprobaciones con el equipo de Seguridad:

| Superficie | Endpoint(s) utilizados en el repo | Autenticación | Plano donde se usa | Propósito |
| :---- | :---- | :---- | :---- | :---- |
| **Lectura del proveedor central** | `GET <url>/AIMWebService/api/Accounts?AppID=...&Query=...` (`&Reason=...` opcional) | Identidad de aplicación (`app_id`); mTLS opcional (`client_cert`, `client_key`) y CA configurable | **Plano 2** (lookup `secret.py`) y **Plano 3** (`secrets_ops` en lectura/auditoría) | **Solo lectura al vuelo.** Recupera credenciales vigentes en memoria sin abrir sesión interactiva. La consulta nativa se arma desde la ruta genérica. |
| **API de administración del gestor** | `POST <api_url>/PasswordVault/API/Auth/<método>/Logon` `GET <api_url>/PasswordVault/api/Accounts?filter=safeName eq ...&search=...` `POST <api_url>/PasswordVault/API/Accounts/{id}/Change` `POST <api_url>/PasswordVault/API/Accounts/{id}/Password/Update` `POST <api_url>/PasswordVault/API/Auth/Logoff` | Usuario y contraseña de administración desde variables de entorno (`username_env`, `password_env`) | **Exclusivamente Plano 3** (`secrets_ops` en `rotate` y `write`) | **Solo ciclo de vida.** Solicita la rotación gestionada por el propio gestor (`/Change`, con `ChangeEntireGroup` opcional) o actualiza una credencial renovada externamente (`/Password/Update`). Siempre exige coincidencia exacta de cuenta única (`name` y `safeName`, derivados de la ruta) y cierra sesión en `always`. |

En la API de administración, `auth_type` es el método de inicio de sesión que admita el gestor (por ejemplo `ldap` o `radius`); se usa como segmento `<método>` de la ruta de `Logon`. Los valores `ldap` y `radius` se normalizan a `LDAP` y `RADIUS` (sin distinguir mayúsculas) tanto al escribir como al rotar; cualquier otro método se envía tal cual.

---

### Escenario A — Inyectar credenciales del proveedor central a `deploy_k8s`

#### 1. Exportar variables de entorno exactas del lookup plugin (`plugins/lookup/secret.py`)

```sh
export ANSIBLE_SECRET_BACKEND=central_provider
export ANSIBLE_SECRET_CENTRAL_URL=https://central.example.com
export ANSIBLE_SECRET_CENTRAL_APP_ID=app-ansible-deploy
export ANSIBLE_SECRET_CENTRAL_CLIENT_CERT=/run/secrets/client.crt
export ANSIBLE_SECRET_CENTRAL_CLIENT_KEY=/run/secrets/client.key
export ANSIBLE_SECRET_CENTRAL_CA_CERT=/etc/pki/ca-trust/corporate-ca.pem
export ANSIBLE_SECRET_CENTRAL_VERIFY_SSL=true
export ANSIBLE_SECRET_CENTRAL_TIMEOUT=15
# Opcional si tu política exige un motivo de auditoría:
# export ANSIBLE_SECRET_CENTRAL_REASON="Despliegue OCP app-demo"
```

Las rutas del certificado, la clave y la CA son las del contenedor: `ansible-navigator.yml` monta en solo lectura `/run/secrets/client.crt`, `/run/secrets/client.key` y la CA corporativa. Todas las variables `ANSIBLE_SECRET_*` llegan al contenedor por `environment-variables.pass` de `ansible-navigator.yml`: el archivo del repositorio lista `ANSIBLE_SECRET_BACKEND`, `ANSIBLE_SECRET_FIELD` y las `ANSIBLE_SECRET_KV_*` comunes; agrega allí las `ANSIBLE_SECRET_CENTRAL_*` del backend elegido. Consulta [En el repositorio: `ansible.cfg` y `ansible-navigator.yml`](../golden-path-deploy-k8s/index.md#ee-configuracion).

> **Nota:** Las opciones específicas del adaptador pueden pasarse como argumentos explícitos en `lookup('secret', ..., url=..., app_id=...)`. Si no se indica `field`, el adaptador `central_provider` devuelve `Content`; si se indica un campo ausente en la respuesta y `Content` contiene un objeto JSON, busca allí la clave pedida.

#### 2. Archivo de variables de entrada — solo proveedor central (`ansible-platform/vars/deploy-k8s/example-central-provider.yml`)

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
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
# Lock
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
# Registro
deploy_k8s_record:
  backend: configmap
  namespace: demo
```

#### 3. Variante multi-gestor en la misma corrida (`ansible-platform/vars/deploy-k8s/example-multivault.yml`)

Cuando el token del clúster vive en el proveedor central y las credenciales del repositorio de artefactos viven en un gestor compatible con KV v2, basta con indicar `backend` por campo:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
  artifacts:
    type: basic
    username: "{{ lookup('secret', 'artifacts/repo-user', backend='kv_v2') }}"
    password: "{{ lookup('secret', 'artifacts/repo-password', backend='kv_v2') }}"
deploy_k8s_artifact_credential_ref: artifacts
```

Para el adaptador `kv_v2` en esa misma corrida se exportan `ANSIBLE_SECRET_KV_ADDR` y `ANSIBLE_SECRET_KV_TOKEN`, y opcionalmente `ANSIBLE_SECRET_KV_NAMESPACE`, `ANSIBLE_SECRET_KV_MOUNT` (por defecto `secret`), `ANSIBLE_SECRET_KV_CA_CERT`, `ANSIBLE_SECRET_KV_VERIFY_SSL=true` y `ANSIBLE_SECRET_KV_TIMEOUT=30`. Cuando una ruta guarda varias claves, `field` (o `ANSIBLE_SECRET_FIELD`) selecciona una.

#### 4. Comando exacto de ejecución

Ejecutar siempre desde `ansible-platform/`, que `ansible-navigator` monta en el contenedor para que `ansible.cfg` cargue `lookup_plugins = ./plugins/lookup`. La imagen por digest, el motor y las variables que se pasan salen de `ansible-navigator.yml`:

```sh
cd ansible-platform
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml \
  --extra-vars @vars/deploy-k8s/example-central-provider.yml
```

---

### Escenario B — Auditar vencimientos y rotar secretos con `playbooks/secrets-lifecycle.yml`

#### 1. Variables de entorno requeridas para la API de administración y KV v2

```sh
# Requeridas solo si el archivo incluye rotación o escritura con la API de administración
# (son los nombres que declaran username_env y password_env):
export SECRETS_ADMIN_USERNAME=usuario-ficticio
export SECRETS_ADMIN_PASSWORD='...'

# Requerida si hay ítems en un gestor compatible con KV v2 (nombre declarado en token_env):
export SECRETS_KV_TOKEN='...'

# Requerida solo para ítems con rotation_strategy: renew_and_write:
export APP_RENEWED_TOKEN='...'
```

Estas variables no van en el YAML, en el JSON ni en la imagen: el nodo de control las pasa al contenedor con `--penv`, y en AAP llegan por la credencial del Job Template.

#### 2. Archivo de entrada (`ansible-platform/vars/secrets-lifecycle/example-multivault.yml`)

```yaml
---
# Playbook
target: localhost
strategy_secrets_lifecycle_mode: audit
strategy_secrets_lifecycle_warn_before_days: 30
strategy_secrets_lifecycle_fail_on_expired: true
strategy_secrets_lifecycle_backend_options:
  central_provider:
    # Lectura: URL e identidad de la aplicación. Para mTLS, define client_cert y client_key
    # (ambos con ruta absoluta). Escritura y rotación: API de administración y sus credenciales,
    # que llegan por variables de entorno.
    url: https://central.example.com
    app_id: platform
    api_url: https://admin.example.com
    username_env: SECRETS_ADMIN_USERNAME
    password_env: SECRETS_ADMIN_PASSWORD
    auth_type: ldap  # Método de inicio de sesión: ldap o radius (se normalizan a LDAP y RADIUS) u otro que admita el gestor.
    concurrent_session: false
    validate_certs: true
    timeout: 30
  kv_v2:
    addr: https://kv.example.com
    mount: secret
    token_env: SECRETS_KV_TOKEN
    validate_certs: true
    timeout: 30
  env: {}
strategy_secrets_lifecycle_items:
  - id: cluster
    backend: central_provider
    path: cluster/ocp-dev/sa-deploy-app-demo
    rotation_strategy: vault_managed  # Solicita al gestor el cambio de la credencial.
    # change_entire_group: false      # Opcional para cuentas que pertenecen a un grupo.
  - id: app
    backend: kv_v2
    path: apps/demo/deploy
    rotation_strategy: renew_and_write  # Lee renew_env y escribe el valor en el gestor.
    renew_env: APP_RENEWED_TOKEN
  - id: service
    backend: env
    path: SERVICE_TOKEN  # En el backend env, el nombre de la variable de entorno.
    rotation_strategy: none  # Solo auditoría, nunca rota.
```

#### 3. Ejecutar en `mode: audit` (compatible con `--check`)

```sh
cd ansible-platform
ansible-navigator run playbooks/secrets-lifecycle.yml -i inventories/dev/hosts.yml \
  --extra-vars @vars/secrets-lifecycle/example-multivault.yml \
  --extra-vars strategy_secrets_lifecycle_mode=audit \
  --penv SECRETS_ADMIN_USERNAME \
  --penv SECRETS_ADMIN_PASSWORD \
  --penv SECRETS_KV_TOKEN \
  --check
```

**Qué devuelve `strategy_secrets_lifecycle_report`:**

- `mode`: `audit` o `rotate`.  
- `status`: `ok` o `error`.  
- `summary`: contadores sanitizados (`total`, `valid`, `expiring`, `expired`, `expiry_unknown`, `rotated`, `rotation_requested`, `skipped`, `failed`).  
- `items`: lista por secreto con `id`, `backend`, `status` (`valid`, `expiring`, `expired`, `expiry_unknown`), `expiry`, `days_remaining`, `rotation_strategy`, `action` (`audited`, `skipped`, `rotation_requested`, `rotated`, `failed`), `changed` y `error`. **Nunca incluye valores secretos.**  
- Si `strategy_secrets_lifecycle_fail_on_expired: true` en `mode: audit`, procesa todos los ítems primero y falla al final si existe al menos un secreto con `status == 'expired'`.

#### 4. Ejecutar en `mode: rotate`

```sh
cd ansible-platform
ansible-navigator run playbooks/secrets-lifecycle.yml -i inventories/dev/hosts.yml \
  --extra-vars @vars/secrets-lifecycle/example-multivault.yml \
  --extra-vars strategy_secrets_lifecycle_mode=rotate \
  --penv SECRETS_ADMIN_USERNAME \
  --penv SECRETS_ADMIN_PASSWORD \
  --penv SECRETS_KV_TOKEN \
  --penv APP_RENEWED_TOKEN
```

**Comportamiento según estrategia:**

- `vault_managed` (rotación gestionada por el gestor): solicita el cambio inmediato vía `POST /PasswordVault/API/Accounts/{id}/Change` (con `ChangeEntireGroup` según configuración). Como el gestor ejecuta la rotación de forma asíncrona, el reporte marca `action: rotation_requested` y `changed: true`.  
- `renew_and_write`: lee el nuevo secreto desde la variable de entorno indicada en `renew_env`, verifica que no esté vacío, lo escribe en el gestor (`POST .../Password/Update` en la API de administración o fusión KV v2) y marca `action: rotated` y `changed: true`.  
- En modo `--check`, ninguna operación de escritura/rotación modifica el gestor y los ítems quedan con `action: skipped` y `changed: false`; `renew_and_write` aún exige que `renew_env` contenga un valor no vacío.

---

## 5. Cómo conectar cualquier otro gestor mañana (Patrón Adaptador en 3 pasos)

Si mañana la empresa incorpora un gestor de secretos de una nube pública u otro gestor interno, **nunca se modifica `roles/deploy_k8s` ni `roles/strategy_secrets_lifecycle`**. Solo se extienden los adaptadores:

1. **Inyección en el borde (Plano 2):** escribir una función adaptadora en `ansible-platform/plugins/lookup/secret.py` con firma `(term: str, kwargs: dict[str, Any]) -> str`, que valide la ruta genérica con `secret_path`, la traduzca a la sintaxis nativa y la registre con `register_adapter("<nuevo_backend>", handler)`. Añadir sus pruebas unitarias, incluida la traducción, en `plugins/lookup/tests/test_secret.py`.  
2. **Ciclo de vida (Plano 3, solo si requiere auditoría o rotación):** crear `ansible-platform/roles/secrets_ops/tasks/backends/<nuevo_backend>.yml` (y, si aplica escritura o rotación, `write_<nuevo_backend>.yml` y `rotate_<nuevo_backend>.yml`), añadir `<nuevo_backend>` a `choices` en `roles/secrets_ops/meta/argument_specs.yml` y en el campo `backend` de `roles/strategy_secrets_lifecycle/meta/argument_specs.yml`.  
3. **Configuración de entrada:** declarar el bloque `strategy_secrets_lifecycle_backend_options.<nuevo_backend>` y referenciar `backend: <nuevo_backend>` en el archivo YAML bajo `vars/`. Agregar sus variables `ANSIBLE_SECRET_*` a `environment-variables.pass` de `ansible-navigator.yml`.

---

## 6. Checklist de revisión crítica para Seguridad y Operaciones

Preguntas concretas para validar y ajustar esta arquitectura:

1. **Permisos de la identidad de aplicación y mTLS en el proveedor central:** ¿La identidad asignada a Ansible tiene acceso restringido únicamente a los contenedores de credenciales de despliegue por entorno (DEV/QA/PROD), con validación por certificado cliente mTLS y restricción de IP/subnet del nodo de ejecución?  
2. **Requisito de motivo de acceso en auditoría:** ¿La política de la organización exige enviar un motivo (por ejemplo número de ticket o cambio) en cada consulta al proveedor central? Si es obligatorio, ya está soportado vía `ANSIBLE_SECRET_CENTRAL_REASON` o `secrets_ops_backend_options.central_provider.reason`.  
3. **API de administración habilitada vs. rotación 100 % programada en el gestor:** ¿El equipo de Seguridad autoriza una cuenta de servicio con acceso a la API de administración para disparar `/Change` bajo demanda desde Ansible, o prefiere dejar la rotación exclusivamente en la política programada del gestor y correr `playbooks/secrets-lifecycle.yml` solo en `mode: audit` para alertas preventivas?  
4. **Cuentas agrupadas (`ChangeEntireGroup`):** ¿Existen cuentas de servicio compartidas entre nodos o clústeres que pertenezcan a un grupo de cuentas en el gestor? Confirmar en qué ítems debe declararse `change_entire_group: true` para evitar desincronización al rotar.  
5. **Política de `warn_before_days` y `fail_on_expired`:** ¿Con cuántos días de anticipación quiere el equipo recibir alertas (por ejemplo 30 días en PROD, 15 en DEV) y en qué pipelines debe bloquear (`fail_on_expired: true`) frente a solo notificar (`false`)?  
6. **Búsqueda exacta en la API de administración (contenedor y objeto):** En `roles/secrets_ops`, la API de administración exige una coincidencia única exacta (`__admin_matches | length == 1`) por contenedor y objeto, derivados de la ruta genérica. Si coexisten objetos con el mismo nombre en un mismo contenedor, la operación falla en lugar de elegir uno: renombra el objeto o separa el contenedor.  
7. **Versión de `ansible-core` en la imagen:** Confirmar si la imagen del Execution Environment dispone de `ansible.module_utils.secrets.register_secret` para aprovecharlo en `plugins/lookup/secret.py`. En versiones anteriores, verificar que todo playbook/rol mantenga `no_log: true` y que el callback de logs no exponga variables de entrada.  
8. **Estrategia `renew_and_write` para tokens no gestionados por el gestor:** Para tokens de ServiceAccount de OpenShift/Kubernetes o credenciales de un repositorio de artefactos que el gestor no rota de forma nativa, definir qué paso del pipeline genera el token nuevo y lo inyecta temporalmente en la variable `renew_env` antes de invocar `playbooks/secrets-lifecycle.yml`.

---

## 7. Evolución reversible: Ansible Core y Red Hat AAP

### Fase 0 — Base cero en Ansible Core puro

Opere sin servidores ni licencias adicionales de automatización:

1. **Plano 1:** los Golden Paths agnósticos, incluido `roles/deploy_k8s`, reciben `deploy_k8s_credentials` ya resuelto y las referencias `deploy_k8s_cluster.credential_ref` y, si corresponde, `deploy_k8s_artifact_credential_ref`.
2. **Plano 2:** CI o el nodo de control exporta las variables `ANSIBLE_SECRET_*` y las credenciales de acceso que correspondan, y `ansible-navigator` las pasa al contenedor. El archivo `vars/deploy-k8s/*.yml` evalúa `lookup('secret', ...)` mediante `plugins/lookup/secret.py`. Ejecute `ansible-navigator run` desde `ansible-platform/`, como en el escenario A de la sección 4.
3. **Plano 3:** CI programado o cron ejecuta `playbooks/secrets-lifecycle.yml` en modo `audit` o `rotate`, con su propio archivo de variables y credenciales de mínimo privilegio; siga el escenario B de la sección 4.

### Fase 1 — Transición a Red Hat AAP

El siguiente paso mantiene intactos los Golden Paths y los roles atómicos y estratégicos. Configure el proyecto de AAP con el mismo repositorio y revisión, y registre como Execution Environment la misma imagen, por digest, que usa `ansible-navigator`. La imagen se define en `ansible-platform/execution-environment.yml` (esquema `version: 3`, base por digest, `ansible-core`, `ansible-runner`, colecciones y bibliotecas con versión exacta) y se construye, firma y publica en el registro OCI privado desde el pipeline de CI, como describe la [guía golden path](../golden-path-deploy-k8s/index.md#ee-imagen). `requirements.yml` de `ansible-platform/` lista las mismas colecciones para validar el repositorio fuera de la imagen. El proyecto sincronizado aporta playbooks, roles, configuración y plugins propios en tiempo de ejecución; verifique que el directorio de trabajo y `ansible.cfg` permitan descubrir `plugins/lookup/secret.py` si usa ese lookup. No incluya secretos en la imagen. Consulte la [definición de EE de ansible-builder](https://ansible.readthedocs.io/projects/builder/en/stable/definition/).

Configure una credencial externa de AAP con el plugin nativo de búsqueda que corresponda al proveedor central de credenciales o al gestor compatible con KV v2, sus datos de conexión y permisos de solo lectura. Cree la credencial personalizada siguiente y vincule su campo secreto `cluster_token` a la credencial externa mediante la fuente de entrada y los metadatos de consulta del plugin. AAP consulta el gestor al lanzar el job; el campo de la credencial personalizada referencia el resultado externo, no contiene una referencia al gestor en el inyector.

Definición YAML del Custom Credential Type (en la interfaz, introduzca el contenido de `inputs` en Input configuration y el de `injectors` en Injector configuration):

```yaml
inputs:
  fields:
    - id: cluster_token
      label: Token del clúster
      type: string
      secret: true
  required:
    - cluster_token
injectors:
  extra_vars:
    deploy_k8s_credentials:
      cluster:
        type: bearer
        token: '{{ cluster_token }}'
```

Se recomienda inyectar `deploy_k8s_credentials` ya resuelto como `extra_vars`: AAP asume el Plano 2 y el contrato del Plano 1 permanece igual. Para otras credenciales, amplíe el mapa y vincule cada campo secreto a su fuente externa. Como alternativa, el lookup propio puede conservarse con configuración y autenticación provistas en el entorno del job; sin embargo, AAP reserva los nombres `ANSIBLE_*` y no permite inyectarlos mediante `injectors.env` de un Custom Credential Type. Proporcione esas variables por un mecanismo de entorno admitido y controlado por su instalación, o use opciones explícitas del lookup y variables de entorno permitidas. No suponga que un inyector personalizado puede establecer `ANSIBLE_SECRET_*`. Consulte la [documentación de tipos de credencial personalizados](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.5/html/using_automation_execution/assembly-controller-custom-credentials).

Use [example-aap.yml](../../../ansible-platform/vars/deploy-k8s/example-aap.yml) como variables del proyecto, sin definir allí `deploy_k8s_credentials`. Cree un Job Template con `playbooks/deploy-k8s.yml`, el inventario, el EE y la credencial personalizada adjunta; cargue ese archivo como variables del job sin registrar secretos. Compruebe que la referencia `cluster` coincide con la clave inyectada y evite colisiones con otras fuentes de `extra_vars`.

Para el Plano 3, cree otro Job Template con `playbooks/secrets-lifecycle.yml`, el archivo de variables de ciclo de vida y un Schedule; configure el modo `audit` o `rotate` según la operación autorizada. Adjunte credenciales de mínimo privilegio que inyecten `SECRETS_ADMIN_USERNAME`, `SECRETS_ADMIN_PASSWORD` y `SECRETS_KV_TOKEN` mediante `injectors.env`, solo cuando correspondan. Por ejemplo, un tipo para la API de administración:

```yaml
inputs:
  fields:
    - id: admin_user
      label: Usuario de administración
      type: string
    - id: admin_password
      label: Contraseña de administración
      type: string
      secret: true
  required:
    - admin_user
    - admin_password
injectors:
  env:
    SECRETS_ADMIN_USERNAME: '{{ admin_user }}'
    SECRETS_ADMIN_PASSWORD: '{{ admin_password }}'
```

Defina de igual forma un campo secreto vinculado a la fuente externa para `SECRETS_KV_TOKEN` cuando se use; proporcione `APP_RENEWED_TOKEN` por un mecanismo apropiado si la estrategia lo requiere. Restrinja mediante RBAC quién puede usar credenciales, lanzar o modificar plantillas y programaciones. Revise Activity Stream y el historial de jobs, sin exponer valores secretos.

### Reversibilidad bidireccional

| Plano | Ida: Core → AAP | Vuelta: AAP → Core puro | Verificación |
| :---- | :---- | :---- | :---- |
| 1 — Despliegue | Mantenga el mismo repositorio, playbooks, roles y contrato. | Use la misma revisión y la misma imagen por digest en `ansible-navigator.yml`. | Confirme referencias y ejecute una prueba de despliegue controlada. |
| 2 — Inyección | Vincule la credencial externa al tipo personalizado y adjúntelo al Job Template; use las variables sin lookup. | Restituya las variables de entorno y el archivo con lookup de la fase 0; ejecute desde `ansible-platform/`. | Compruebe acceso al gestor y que el mapa y sus referencias coincidan sin imprimir secretos. |
| 3 — Ciclo de vida | Traslade la programación de CI o cron al Schedule del Job Template y adjunte sus credenciales. | Restablezca CI programado o cron y sus variables de entorno; desactive el Schedule anterior para evitar ejecuciones duplicadas. | Ejecute `audit` y contraste el reporte sanitizado; pruebe `rotate` solo con autorización. |

Una instalación que ya usa AAP puede ejecutar el mismo repositorio en Core local, recuperación ante desastres o CI, o retirar AAP definitivamente en minutos si el nodo de control con `ansible-navigator`, la imagen, el acceso a los gestores y los permisos ya están preparados. Cambie únicamente el inyector del Plano 2 y el programador del Plano 3; valide ambos antes de retirar la programación anterior.

**Regla de oro contra la dependencia de proveedor:** no incorpore colecciones `awx.*` ni `ansible.controller.*`, ni lookups exclusivos de Controller, en playbooks de negocio o roles atómicos o estratégicos. Mantenga toda integración específica de AAP en la configuración del borde.
