# Estrategia de Credenciales y Secretos en Ansible Core — Arquitectura de 3 Planos y Guía CyberArk

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

**Repositorio de referencia:** `wroquem/public-docs-rules` (rama `main`, commits `a360807` y `a8224f9`) **Directorio base:** `ansible-platform/` **Alcance:** Gestión de credenciales y ciclo de vida de secretos en Ansible Core puro (sin servidores adicionales), lista para operar hoy con CyberArk, OpenBao y HashiCorp Vault, y portable sin cambios a AAP u otro orquestador.

---

## 1. Resumen ejecutivo: qué problema resuelve y por qué es el estándar de la industria

Un Golden Path de despliegue (hoy `roles/deploy_k8s`, mañana los equivalentes para VMs o bases de datos) debe tener una única responsabilidad: **desplegar de forma idempotente y segura**. Si un rol de despliegue incorpora lógica de conexión a CyberArk, renovación de tokens o evaluación de fechas de vencimiento, el acoplamiento rompe la plataforma:

- Cada bóveda nueva que entre en la organización obliga a modificar, probar y volver a certificar todos los roles de despliegue.  
- Un fallo en una API administrativa de rotación (por ejemplo PVWA) bloquea despliegues operativos que solo necesitaban leer una credencial vigente.  
- Los permisos mínimos de despliegue (solo lectura de credenciales) se mezclan con permisos privilegiados de escritura y rotación.

### Cero servidores ni licencias nuevas que instalar

Toda la estrategia corre en **Ansible Core puro** con código propio versionado dentro de `ansible-platform/`. No requiere desplegar agentes, proxies ni servidores adicionales. El día en que se adopte Red Hat AAP u otro orquestador, el contrato de entrada del Golden Path (`deploy_k8s_credentials`) permanece idéntico sin tocar una sola línea de `roles/deploy_k8s`.

---

## 2. La Arquitectura de 3 Planos Desacoplados

La plataforma separa de forma estricta **usar** una credencial, **inyectarla** en memoria y **gestionar su ciclo de vida**:

| Plano | Componentes en el repo | Responsabilidad única | Cuándo se ejecuta | Conocimiento de bóvedas |
| :---- | :---- | :---- | :---- | :---- |
| **Plano 1 — Despliegue** | `roles/deploy_k8s`, `roles/file_ops`, `roles/k8s_ops`, `playbooks/deploy-k8s.yml` | Desplegar artefactos y manifiestos usando credenciales ya resueltas en memoria. | En cada despliegue (CI/CD o manual). | **0 % (ciego).** Solo conoce el mapa `deploy_k8s_credentials`. |
| **Plano 2 — Inyección en el borde** | `plugins/lookup/secret.py`, `vars/deploy-k8s/*.yml` | Resolver cada credencial en memoria desde 1 o N bóvedas al evaluar las variables de entrada. | En el controlador Ansible justo antes de iniciar el rol. | **Solo lectura.** Conoce adaptadores registrados en `ADAPTERS`. |
| **Plano 3 — Ciclo de vida y rotación** | `roles/secrets_ops`, `roles/strategy_secrets_lifecycle`, `playbooks/secrets-lifecycle.yml` | Auditar fechas de vencimiento y ejecutar o disparar rotaciones sobre N secretos en N bóvedas. | Por cron, pipeline programado o bajo demanda. | **Lectura, escritura y rotación** encapsuladas por backend en `secrets_ops`. |

Consulta también la [guía golden path](../golden-path-deploy-k8s/index.md) y el código de [lookup de secretos](../../../ansible-platform/plugins/lookup/secret.py), [operaciones de secretos](../../../ansible-platform/roles/secrets_ops/README.md), [ciclo de vida](../../../ansible-platform/roles/strategy_secrets_lifecycle/README.md) y los ejemplos de [CyberArk CCP](../../../ansible-platform/vars/deploy-k8s/example-cyberark-ccp.yml), [múltiples bóvedas](../../../ansible-platform/vars/deploy-k8s/example-multivault.yml) y [ciclo de vida](../../../ansible-platform/vars/secrets-lifecycle/example-multivault.yml).

### Detalle del Plano 1 — Despliegue (`roles/deploy_k8s`)

`roles/deploy_k8s` es completamente ciego a CyberArk, OpenBao, HashiCorp Vault o variables de entorno. Su único contrato de entrada para autenticación consiste en:

- `deploy_k8s_credentials` (diccionario obligatorio, `required: true`, `no_log: true`): mapa nombrado donde cada clave representa una credencial resuelta.  
- `deploy_k8s_cluster.credential_ref` (referencia al mapa para autenticar contra la API del clúster).  
- `deploy_k8s_artifact_credential_ref` (opcional; referencia al mapa cuando el repositorio de artefactos, por ejemplo Harbor o un servidor HTTPS interno, requiere autenticación).

**Tipos de credencial soportados en `deploy_k8s_credentials`:**

| Tipo (`type`) | Campos esperados | Comportamiento técnico relevante |
| :---- | :---- | :---- |
| `bearer` | `token` | En descarga de artefactos, `roles/file_ops/tasks/download_auth.yml` valida ausencia de `\r\n`, envía `Authorization: Bearer <token>`, configura `unredirected_headers: [Authorization]` para no filtrar el token en redirecciones y desactiva `use_netrc: false`. |
| `basic` | `username`, `password` | Autenticación HTTP básica con `force_basic_auth: true` y verificación SHA-256 obligatoria del artefacto. |
| `mtls` | `client_cert`, `client_key` | Certificado y llave cliente para autenticación del clúster; la descarga de artefactos admite solo `basic` y `bearer`. |

**Política de fallo rápido de autenticación:** si el servidor de artefactos responde `401` o `403` durante la descarga autenticada, la ejecución falla con `ERR_AUTH_REJECTED` sin reintentar la descarga. No reintenta con la misma credencial para evitar bloqueos de cuenta en directorios corporativos o ruido en alertas de seguridad.

### Detalle del Plano 2 — Inyección en el borde en memoria (`plugins/lookup/secret.py`)

El lookup plugin `secret` se ejecuta en el controlador de Ansible (habilitado vía `lookup_plugins = ./plugins/lookup` en `ansible-platform/ansible.cfg`) al evaluar el YAML de entrada (`vars/deploy-k8s/*.yml`). En plataformas como AAP o CI/CD, este mismo plano puede sustituirse por un External Credential Plugin o un pre-paso CLI sin cambiar `deploy_k8s`.

- **Registro extensible:** mantiene un diccionario global `ADAPTERS` y la función `register_adapter(name, handler)`.  
- **Cuatro adaptadores incluidos de serie:** `cyberark_ccp`, `openbao`, `hashicorp_vault` y `env`.  
- **Multi-bóveda en una sola corrida:** cada invocación de `lookup('secret', ...)` acepta el argumento `backend='...'`, lo que permite traer el token de OpenShift desde CyberArk CCP y las credenciales del repositorio de artefactos desde OpenBao o HashiCorp Vault en el mismo despliegue.  
- **Protección de memoria y logs:** cuando está disponible `register_secret` registra cada valor resuelto mediante `ansible.module_utils.secrets.register_secret` para redacción automática en salidas; en versiones anteriores se combina con `no_log: true`. Los errores nunca imprimen el valor del secreto.

### Detalle del Plano 3 — Ciclo de Vida y Rotación (`secrets_ops` + `strategy_secrets_lifecycle`)

Corre desacoplado de cualquier despliegue mediante `playbooks/secrets-lifecycle.yml`:

- **`mode: audit`:** consulta cada secreto listado en `strategy_secrets_lifecycle_items`, evalúa su metadato de vencimiento contra `warn_before_days`, clasifica el estado (`valid`, `expiring`, `expired`, `expiry_unknown`) y emite un reporte sanitizado (`strategy_secrets_lifecycle_report`).  
- **`mode: rotate`:** sobre los secretos vencidos (`expired`), por vencer (`expiring`) o marcados con `force_rotate: true`, ejecuta la estrategia configurada (`vault_managed` o `renew_and_write`); `none` omite la rotación. `vault_managed` está implementada para CyberArk.

---

## 3. Reglas del estándar de ingeniería (arquitectura Ansible Core de 3 capas)

Todo el código de `ansible-platform/` respeta una arquitectura estricta de tres capas para evitar lógica duplicada y asegurar auditabilidad:

### Capa 1 — Roles atómicos (`roles/secrets_ops`)

- **Una capacidad por entrypoint:** `tasks/read.yml`, `tasks/write.yml` y `tasks/rotate.yml`, cada uno con su contrato declarado en `roles/secrets_ops/meta/argument_specs.yml`.  
- **Sin bloques `rescue`:** los roles atómicos no ocultan ni compensan errores de negocio; fallan de forma explícita y delegan la recuperación o reporte a la Capa 2.  
- **Fallback real y seguro en `read`:** permite una cadena ordenada (`secrets_ops_backend` + `secrets_ops_fallback`). Un `404` (secreto no encontrado) pasa al siguiente gestor de la lista; un `401`, `403` o `500` falla de inmediato sin saltar al respaldo.  
- **Escritura no destructiva en KV v2 (`tasks/backends/kv_v2_write.yml`):** antes de escribir en OpenBao o HashiCorp Vault, lee el objeto existente y fusiona la clave nueva para no borrar claves hermanas almacenadas en la misma ruta.

### Capa 2 — Roles estratégicos (`roles/strategy_secrets_lifecycle`)

- **Estructura uniforme:** `preflight` (`tasks/validate.yml`) → `block` → `rescue` → `always`.  
- **100 % desacoplada de nombres concretos de bóvedas:** no contiene condicionales del tipo `if backend == 'cyberark'`. Valida únicamente que el formato del nombre `backend` sea válido y que exista su entrada correspondiente en `strategy_secrets_lifecycle_backend_options`.  
- **Reporte sanitizado garantizado en `always`:** ante fallos durante el procesamiento (`ERR_SECRETS_LIFECYCLE`; la validación inicial ocurre antes del bloque), limpia variables temporales (`__lifecycle_secret`, `__lifecycle_renewed`) y publica `strategy_secrets_lifecycle_report` únicamente con metadatos seguros (`id`, `backend`, `status`, `expiry`, `days_remaining`, `rotation_strategy`, `action`, `changed`, `error`).

### Capa 3 — Playbooks delgados (`playbooks/deploy-k8s.yml`, `playbooks/secrets-lifecycle.yml`)

- Cada playbook invoca **un solo rol estratégico**, con `gather_facts: false` cuando no se requieren facts del sistema. No contienen tareas sueltas ni lógica condicional.

### Variables operativas y seguridad transversal

- **Contratos estrictos:** las variables operativas obligatorias se declaran con `required: true` en `meta/argument_specs.yml` y se suministran desde archivos YAML externos (`vars/`). Nunca se colocan valores de cliente o entorno en `defaults/main.yml`.  
- **Validación estricta de esquema URL:** tanto `plugins/lookup/secret.py` como `roles/secrets_ops` exigen `^(https://|http://127\.0\.0\.1(:[0-9]+)?(/|$))`. Se rechaza HTTP en texto plano hacia cualquier host remoto.  
- **Limpieza y cierre de sesión PVWA garantizado:** las operaciones contra CyberArk PVWA envuelven el flujo en `block` / `always` para ejecutar `POST /PasswordVault/API/Auth/Logoff` y vaciar en memoria `secrets_ops_pvwa_login`, `secrets_ops_pvwa_search`, `__secrets_ops_values`, `__ccp_results` y `__kv_results`.  
- **Cero secretos en logs:** `no_log: true` en todas las tareas que tocan credenciales, `register_secret` en el lookup plugin y mensajes de error sanitizados.

---

## 4. Guía práctica paso a paso: cómo integrar CyberArk hoy

### Distinción crítica en CyberArk (banca / enterprise)

En CyberArk existen dos superficies API distintas con modelos de permisos y propósitos diferentes. Confundirlas suele trabar aprobaciones con el equipo de Seguridad:

| Superficie CyberArk | Endpoint(s) utilizados en el repo | Autenticación | Plano donde se usa | Propósito |
| :---- | :---- | :---- | :---- | :---- |
| **CyberArk CCP** (Central Credential Provider) | `GET <ccp_url>/AIMWebService/api/Accounts?AppID=...&Query=...` (`&Reason=...` opcional) | `AppID`; mTLS opcional (`client_cert`, `client_key`) y CA configurable | **Plano 2** (lookup `secret.py`) y **Plano 3** (`secrets_ops` en lectura/auditoría) | **Solo lectura al vuelo.** Recupera credenciales vigentes en memoria sin abrir sesión interactiva. |
| **CyberArk PVWA / CPM** (REST API administrativa) | `POST /PasswordVault/API/Auth/<CyberArk\|LDAP\|radius>/Logon` `GET /PasswordVault/api/Accounts?filter=safeName eq ...&search=...` `POST /PasswordVault/API/Accounts/{id}/Change` `POST /PasswordVault/API/Accounts/{id}/Password/Update` `POST /PasswordVault/API/Auth/Logoff` | Usuario/contraseña PVWA desde variables de entorno (`username_env`, `password_env`) | **Exclusivamente Plano 3** (`secrets_ops` en `rotate` y `write`) | **Solo ciclo de vida.** Dispara rotación gestionada por CPM (`/Change`, con `ChangeEntireGroup` opcional) o actualiza una credencial renovada externamente (`/Password/Update`). Siempre exige coincidencia exacta de cuenta única (`name`, `safeName` y `folder` si aplica) y cierra sesión en `always`. |

---

### Escenario A — Inyectar credenciales de CyberArk CCP a `deploy_k8s`

#### 1. Exportar variables de entorno exactas del lookup plugin (`plugins/lookup/secret.py`)

```sh
export ANSIBLE_SECRET_BACKEND=cyberark_ccp
export ANSIBLE_SECRET_CYBERARK_CCP_URL=https://ccp.banco.interno
export ANSIBLE_SECRET_CYBERARK_APP_ID=APP_ANSIBLE_DEPLOY
export ANSIBLE_SECRET_CYBERARK_CLIENT_CERT=/etc/pki/ansible/ccp-client.crt
export ANSIBLE_SECRET_CYBERARK_CLIENT_KEY=/etc/pki/ansible/ccp-client.key
export ANSIBLE_SECRET_CYBERARK_CA_CERT=/etc/pki/ansible/corp-ca.crt
export ANSIBLE_SECRET_CYBERARK_VERIFY_SSL=true
export ANSIBLE_SECRET_CYBERARK_TIMEOUT=15
# Opcional si tu política CCP exige motivo de auditoría:
# export ANSIBLE_SECRET_CYBERARK_REASON="Despliegue OCP app-demo"
```

> **Nota:** Las opciones específicas del adaptador pueden pasarse como argumentos explícitos en `lookup('secret', ..., ccp_url=..., app_id=...)`. Si no se indica `field`, el adaptador `cyberark_ccp` devuelve `Content`; si se indica un campo ausente en la respuesta y `Content` contiene un objeto JSON, busca allí la clave pedida.

#### 2. Archivo de variables de entrada — solo CyberArk CCP (`ansible-platform/vars/deploy-k8s/example-cyberark-ccp.yml`)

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

#### 3. Variante multi-bóveda en la misma corrida (`ansible-platform/vars/deploy-k8s/example-multivault.yml`)

Cuando el token del clúster vive en CyberArk CCP y las credenciales del repositorio de artefactos (por ejemplo Harbor) viven en OpenBao y/o HashiCorp Vault, basta con indicar `backend` por campo:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
  artifacts:
    type: basic
    username: "{{ lookup('secret', 'artifacts/service', backend='openbao', field='username') }}"
    password: "{{ lookup('secret', 'artifacts/service', backend='hashicorp_vault', field='password') }}"
deploy_k8s_artifact_credential_ref: artifacts
```

Para los adaptadores KV v2 en esa misma corrida se exportan `OPENBAO_ADDR` / `OPENBAO_TOKEN` (o `VAULT_ADDR` / `VAULT_TOKEN`), y opcionalmente `ANSIBLE_SECRET_KV_MOUNT` (por defecto `secret`), `ANSIBLE_SECRET_KV_CA_CERT`, `ANSIBLE_SECRET_KV_VERIFY_SSL=true` y `ANSIBLE_SECRET_KV_TIMEOUT=30`.

#### 4. Comando exacto de ejecución

Ejecutar siempre desde `ansible-platform/` para que `ansible.cfg` cargue `lookup_plugins = ./plugins/lookup`:

```sh
cd ansible-platform
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml \
  -e @vars/deploy-k8s/example-cyberark-ccp.yml
```

---

### Escenario B — Auditar vencimientos y rotar secretos con `playbooks/secrets-lifecycle.yml`

#### 1. Variables de entorno requeridas para PVWA y KV v2

```sh
# Requeridas solo si el archivo incluye rotación/escritura en CyberArk PVWA:
export PVWA_USER=svc_ansible_pvwa
export PVWA_PASSWORD='...'

# Requeridas si hay ítems en OpenBao o HashiCorp Vault:
export OPENBAO_TOKEN='...'
export VAULT_TOKEN='...'

# Requerida solo para ítems con rotation_strategy: renew_and_write:
export APP_RENEWED_TOKEN='...'
```

#### 2. Archivo de entrada (`ansible-platform/vars/secrets-lifecycle/example-multivault.yml`)

```yaml
---
target: localhost
strategy_secrets_lifecycle_mode: audit
strategy_secrets_lifecycle_warn_before_days: 30
strategy_secrets_lifecycle_fail_on_expired: true
strategy_secrets_lifecycle_backend_options:
  cyberark:
    ccp_url: https://ccp.example.com
    app_id: platform
    # Opcional para mTLS en CCP (deben definirse ambos con ruta absoluta):
    # client_cert: /etc/pki/ansible/ccp-client.crt
    # client_key: /etc/pki/ansible/ccp-client.key
    pvwa_url: https://pvwa.example.com
    username_env: PVWA_USER
    password_env: PVWA_PASSWORD
    auth_type: cyberark          # Valores admitidos: cyberark | ldap | radius
    concurrent_session: false
    validate_certs: true
    timeout: 30
  openbao:
    addr: https://bao.example.com
    mount: secret
    token_env: OPENBAO_TOKEN
    validate_certs: true
    timeout: 30
  hashicorp_vault:
    addr: https://vault.example.com
    mount: secret
    token_env: VAULT_TOKEN
    validate_certs: true
    timeout: 30
strategy_secrets_lifecycle_items:
  - id: cluster
    backend: cyberark
    path: Safe=platform;Object=cluster
    rotation_strategy: vault_managed   # Dispara POST .../Accounts/{id}/Change en CPM
    # change_entire_group: false       # Opcional para cuentas en grupo CyberArk
  - id: app
    backend: openbao
    path: apps/service
    rotation_strategy: renew_and_write # Lee renew_env y escribe en la bóveda
    renew_env: APP_RENEWED_TOKEN
  - id: service
    backend: hashicorp_vault
    path: apps/other
    rotation_strategy: none            # Solo auditoría, nunca rota
```

#### 3. Ejecutar en `mode: audit` (compatible con `--check`)

```sh
cd ansible-platform
ansible-playbook -i inventories/dev/hosts.yml playbooks/secrets-lifecycle.yml \
  -e @vars/secrets-lifecycle/example-multivault.yml \
  -e strategy_secrets_lifecycle_mode=audit --check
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
ansible-playbook -i inventories/dev/hosts.yml playbooks/secrets-lifecycle.yml \
  -e @vars/secrets-lifecycle/example-multivault.yml \
  -e strategy_secrets_lifecycle_mode=rotate
```

**Comportamiento según estrategia:**

- `vault_managed` (CyberArk CPM): solicita el cambio inmediato vía `POST /PasswordVault/API/Accounts/{id}/Change` (con `ChangeEntireGroup` según configuración). Como CPM ejecuta la rotación de forma asíncrona, el reporte marca `action: rotation_requested` y `changed: true`.  
- `renew_and_write`: lee el nuevo secreto desde la variable de entorno indicada en `renew_env`, verifica que no esté vacío, lo escribe en la bóveda (`POST .../Password/Update` en CyberArk PVWA o fusión KV v2 en OpenBao/HashiCorp Vault) y marca `action: rotated` y `changed: true`.  
- En modo `--check`, ninguna operación de escritura/rotación modifica la bóveda y los ítems quedan con `action: skipped` y `changed: false`; `renew_and_write` aún exige que `renew_env` contenga un valor no vacío.

---

## 5. Cómo conectar cualquier otra bóveda mañana (Patrón Adaptador en 3 pasos)

Si mañana la empresa incorpora AWS Secrets Manager, Azure Key Vault, Google Secret Manager u otro gestor interno, **nunca se modifica `roles/deploy_k8s` ni `roles/strategy_secrets_lifecycle`**. Solo se extienden los adaptadores:

1. **Inyección en el borde (Plano 2):** escribir una función adaptadora en `ansible-platform/plugins/lookup/secret.py` con firma `(term: str, kwargs: dict[str, Any]) -> str` y registrarla con `register_adapter("<nuevo_backend>", handler)`. Añadir sus pruebas unitarias en `plugins/lookup/tests/test_secret.py`.  
2. **Ciclo de vida (Plano 3, solo si requiere auditoría o rotación):** crear `ansible-platform/roles/secrets_ops/tasks/backends/<nuevo_backend>.yml` (y, si aplica escritura o rotación, `write_<nuevo_backend>.yml` y `rotate_<nuevo_backend>.yml`) y añadir `<nuevo_backend>` a `choices` en `roles/secrets_ops/meta/argument_specs.yml`.  
3. **Configuración de entrada:** declarar el bloque `strategy_secrets_lifecycle_backend_options.<nuevo_backend>` y referenciar `backend: <nuevo_backend>` en el archivo YAML bajo `vars/`.

---

## 6. Checklist de revisión crítica para Warren

Preguntas concretas para validar y ajustar esta arquitectura con Seguridad y Operaciones en el proyecto bancario actual:

1. **Permisos de `AppID` y mTLS en CyberArk CCP:** ¿El `AppID` asignado a Ansible tiene acceso restringido únicamente a los Safes de despliegue por entorno (DEV/QA/PROD), con validación por certificado cliente mTLS y restricción de IP/subnet del controlador?  
2. **Requisito de campo `Reason` en auditoría CCP:** ¿La política del banco exige enviar `Reason` (por ejemplo número de ticket o cambio) en cada llamada `AIMWebService/api/Accounts`? Si es obligatorio, ya está soportado vía `ANSIBLE_SECRET_CYBERARK_REASON` o `secrets_ops_backend_options.cyberark.reason`.  
3. **PVWA API habilitada vs. rotación 100 % programada en CPM:** ¿El equipo de Seguridad autoriza una cuenta de servicio con acceso a PVWA REST API para disparar `/Change` bajo demanda desde Ansible, o prefiere dejar la rotación exclusivamente en la política programada de CPM y correr `playbooks/secrets-lifecycle.yml` solo en `mode: audit` para alertas preventivas?  
4. **Cuentas agrupadas (`ChangeEntireGroup`):** ¿Existen cuentas de servicio compartidas entre nodos o clústeres que pertenezcan a un Account Group en CyberArk? Confirmar en qué ítems debe declararse `change_entire_group: true` para evitar desincronización al rotar.  
5. **Política de `warn_before_days` y `fail_on_expired`:** ¿Con cuántos días de anticipación quiere el equipo recibir alertas (por ejemplo 30 días en PROD, 15 en DEV) y en qué pipelines debe bloquear (`fail_on_expired: true`) frente a solo notificar (`false`)?  
6. **Búsqueda exacta en PVWA (`Safe`, `Object`, `Folder`):** En `roles/secrets_ops`, PVWA exige una coincidencia única exacta (`__pvwa_matches | length == 1`). Validar si hay Safes donde coexistan objetos con el mismo nombre en carpetas distintas, en cuyo caso la consulta `path` debe incluir `Folder=...`.  
7. **Versión de `ansible-core` en el controlador:** Confirmar si el controlador dispone de `ansible.module_utils.secrets.register_secret` para aprovecharlo en `plugins/lookup/secret.py`. En versiones anteriores, verificar que todo playbook/rol mantenga `no_log: true` y que el callback de logs no exponga variables de entrada.  
8. **Estrategia `renew_and_write` para tokens no gestionados por CPM:** Para tokens de ServiceAccount de OpenShift/Kubernetes o credenciales de Harbor que CPM no rota de forma nativa, definir qué paso del pipeline genera el token nuevo y lo inyecta temporalmente en la variable `renew_env` antes de invocar `playbooks/secrets-lifecycle.yml`.

---

## 7. Evolución reversible: Ansible Core y Red Hat AAP

### Fase 0 — Base cero en Ansible Core puro

Opere sin servidores ni licencias adicionales de automatización:

1. **Plano 1:** los Golden Paths agnósticos, incluido `roles/deploy_k8s`, reciben `deploy_k8s_credentials` ya resuelto y las referencias `deploy_k8s_cluster.credential_ref` y, si corresponde, `deploy_k8s_artifact_credential_ref`.
2. **Plano 2:** CI o el runner/controlador local exporta las variables `ANSIBLE_SECRET_*` y las credenciales de acceso que correspondan. El archivo `vars/deploy-k8s/*.yml` evalúa `lookup('secret', ...)` mediante `plugins/lookup/secret.py`. Ejecute `ansible-playbook` desde `ansible-platform/`, como en el escenario A de la sección 4.
3. **Plano 3:** CI programado o cron ejecuta `playbooks/secrets-lifecycle.yml` en modo `audit` o `rotate`, con su propio archivo de variables y credenciales de mínimo privilegio; siga el escenario B de la sección 4.

### Fase 1 — Transición a Red Hat AAP

El siguiente paso mantiene intactos los Golden Paths y los roles atómicos y estratégicos. Configure el proyecto de AAP con el mismo repositorio y revisión, y construya un Execution Environment (EE) con las mismas colecciones y dependencias. Por ejemplo, ubique este `execution-environment.yml` en `ansible-platform/` y sustituya la imagen base por una disponible y aprobada:

```yaml
---
version: 3
images:
  base_image:
    name: registry.example.com/automation/ee-base:latest
dependencies:
  galaxy: requirements.yml
  python: requirements.txt
```

Construya con `ansible-builder build -f execution-environment.yml -t harbor.example.com/automation/ee-deploy:1.0.0` y publique la imagen en Harbor como registro OCI según el procedimiento de su organización. El proyecto sincronizado aporta playbooks, roles, configuración y plugins propios en tiempo de ejecución; verifique que el directorio de trabajo y `ansible.cfg` permitan descubrir `plugins/lookup/secret.py` si usa ese lookup. Si su instalación no expone el proyecto o los plugins al job, inclúyalos explícitamente en la imagen y configure su ruta. No incluya secretos en la imagen. Consulte la [definición de EE de ansible-builder](https://ansible.readthedocs.io/projects/builder/en/stable/definition/).

Configure una credencial externa de AAP con el plugin nativo **CyberArk Central Credential Provider Lookup** o **HashiCorp Vault Secret Lookup**, sus datos de conexión y permisos de solo lectura. Cree la credencial personalizada siguiente y vincule su campo secreto `cluster_token` a la credencial externa mediante la fuente de entrada y los metadatos de consulta del plugin. AAP consulta la bóveda al lanzar el job; el campo de la credencial personalizada referencia el resultado externo, no contiene una referencia de bóveda en el inyector.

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

Para el Plano 3, cree otro Job Template con `playbooks/secrets-lifecycle.yml`, el archivo de variables de ciclo de vida y un Schedule; configure el modo `audit` o `rotate` según la operación autorizada. Adjunte credenciales de mínimo privilegio que inyecten `PVWA_USER`, `PVWA_PASSWORD`, `OPENBAO_TOKEN` y `VAULT_TOKEN` mediante `injectors.env`, solo cuando correspondan. Por ejemplo, un tipo para PVWA:

```yaml
inputs:
  fields:
    - id: pvwa_user
      label: Usuario PVWA
      type: string
    - id: pvwa_password
      label: Contraseña PVWA
      type: string
      secret: true
  required:
    - pvwa_user
    - pvwa_password
injectors:
  env:
    PVWA_USER: '{{ pvwa_user }}'
    PVWA_PASSWORD: '{{ pvwa_password }}'
```

Defina de igual forma campos secretos vinculados a la fuente externa para `OPENBAO_TOKEN` y `VAULT_TOKEN` cuando se usen; proporcione `APP_RENEWED_TOKEN` por un mecanismo apropiado si la estrategia lo requiere. Restrinja mediante RBAC quién puede usar credenciales, lanzar o modificar plantillas y programaciones. Revise Activity Stream y el historial de jobs, sin exponer valores secretos.

### Reversibilidad bidireccional

| Plano | Ida: Core → AAP | Vuelta: AAP → Core puro | Verificación |
| :---- | :---- | :---- | :---- |
| 1 — Despliegue | Mantenga el mismo repositorio, playbooks, roles y contrato. | Use la misma revisión y dependencias en el controlador local o CI. | Confirme referencias y ejecute una prueba de despliegue controlada. |
| 2 — Inyección | Vincule la credencial externa al tipo personalizado y adjúntelo al Job Template; use las variables sin lookup. | Restituya las variables de entorno y el archivo con lookup de la fase 0; ejecute desde `ansible-platform/`. | Compruebe acceso a la bóveda y que el mapa y sus referencias coincidan sin imprimir secretos. |
| 3 — Ciclo de vida | Traslade la programación de CI o cron al Schedule del Job Template y adjunte sus credenciales. | Restablezca CI programado o cron y sus variables de entorno; desactive el Schedule anterior para evitar ejecuciones duplicadas. | Ejecute `audit` y contraste el reporte sanitizado; pruebe `rotate` solo con autorización. |

Una instalación que ya usa AAP puede ejecutar el mismo repositorio en Core local, recuperación ante desastres o CI, o retirar AAP definitivamente en minutos si el entorno Core, las dependencias, el acceso a bóvedas y los permisos ya están preparados. Cambie únicamente el inyector del Plano 2 y el programador del Plano 3; valide ambos antes de retirar la programación anterior.

**Regla de oro contra la dependencia de proveedor:** no incorpore colecciones `awx.*` ni `ansible.controller.*`, ni lookups exclusivos de Controller, en playbooks de negocio o roles atómicos o estratégicos. Mantenga toda integración específica de AAP en la configuración del borde.
