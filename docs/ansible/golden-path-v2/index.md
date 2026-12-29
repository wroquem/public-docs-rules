# Golden Path v2: una entrada para todas las familias

> **Estado: diseño propuesto (v2), pendiente de implementación. La versión implementada vigente es la v1**: consulta el [archivo de versiones](../v1/README.md), la [guía v1](../v1/golden-path-deploy-k8s/index.md), la [guía vigente de despliegue](../golden-path-deploy-k8s/index.md) y la [estrategia vigente de credenciales y secretos](../estrategia-credenciales-secretos/index.md).

[Inicio](../../../index.html) · [Ejemplos completos](ejemplos/index.md) · [Catálogo de adaptadores](adaptadores/index.md) · [Versión HTML](index.html)

## Contexto y problema

Una plataforma de desarrolladores (IDP) solo se comunica con Ansible Automation Platform (AAP) por API. Necesita un contrato JSON genérico para seis familias con atributos distintos: Kubernetes, Linux, Windows, API, base de datos y mobile. Mobile es candidata, aún sin confirmar: normalmente un pipeline de CI firma y publica la aplicación en las tiendas; no figura en las opciones del contrato. Cada proyecto conserva su configuración en `deployment/`. Un solo playbook de interfaz recibe la solicitud y delega la ejecución.

## Decisiones

| Tema | Decisión acordada |
| --- | --- |
| Entrada | Un contrato mínimo y un playbook de un play y un rol. |
| Configuración | Índice y archivos nativos bajo `deployment/`, descargados en una revisión fija. |
| Ejecución | Entrada, familia y adaptador coordinan; los roles atómicos hacen el trabajo. |
| Credenciales | Se reciben valores resueltos fuera del Golden Path; la forma de entrega sigue abierta. |
| API | Publica en el gateway; el backend tiene su propio despliegue y prueba de salud. |
| Mobile | Candidata, fuera de las opciones hasta su confirmación. |

## Arquitectura

```mermaid
flowchart LR
  IDP --> API[API de AAP] --> JT[Job template o workflow]
  JT --> EE[Execution Environment] --> PB[Playbook de interfaz]
  PB --> GP[strategy_golden_path] --> F[strategy_gp_familia]
  F --> A[familia_adapter_tecnologia] --> O[Roles atómicos _ops]
  GP --> C[Atomicos comunes: inventario, fuente, configuracion, lock y registro]
  F --> C
  EXT[Plano externo de credenciales] --> P[Playbook propio de secretos]
  EXT --> I[Credenciales de AAP]
  P --> EE
  I --> EE
```

El EE es el entorno de ejecución, no una capa. La entrada descarga y valida el proyecto; la familia controla el ciclo y la recuperación; el adaptador traduce la configuración tecnológica a operaciones. Los fallos atómicos suben a la familia.

## Capas y nombres

| Capa | Componentes | Responsabilidad |
| --- | --- | --- |
| 3 | `playbooks/golden-path.yml` | Un play y un rol de interfaz. |
| 2 | `strategy_golden_path`, `strategy_gp_<familia>`, adaptadores | Despacho y orquestación; la familia aplica preflight, `block`, `rescue` y `always`, incluido rollback cuando sea posible. |
| 1 | `*_ops` | Operaciones concretas y reutilizables. Un rol atómico en uso conserva todas sus tareas aunque una estrategia use solo algunas. |

Las variables operativas obligatorias se declaran con `required: true` en `meta/argument_specs.yml`, nunca en `defaults/`. Los puntos de entrada alternativos con `tasks_from` tienen su propia especificación. El checker actual reconoce la capa 2 por `strategy_*`; queda abierta la decisión de aceptar `*_adapter_*` o nombrar los adaptadores `strategy_<familia>_adapter_<tecnología>`.

El playbook propuesto conserva el patrón de guardia de inventario:

```yaml
---
- name: Golden Path
  hosts: localhost,all
  gather_facts: false
  roles:
    - strategy_golden_path
```

`hosts: localhost,all` garantiza que el play corra aunque falte el destino. `inventory_guard_ops` valida inventario, límite y ambiente antes de conectar y excluye hosts que no sean destino. La conexión proviene del inventario.

## Árbol de la colección

Este árbol es **propuesto y todavía no existe**; los nombres y esquemas requieren implementación y revisión.

```text
ansible-platform/
├── playbooks/golden-path.yml
├── execution-environments/{platform,windows}/execution-environment.yml
├── roles/
│   ├── strategy_golden_path/{meta,tasks,vars}/
│   ├── strategy_gp_{k8s,linux,windows,api,database}/
│   ├── k8s_adapter_helm/
│   ├── linux_adapter_{nodejs,python,websphere,weblogic}/
│   ├── windows_adapter_{iis,service}/
│   ├── api_adapter_gateway/
│   ├── database_adapter_{oracle,postgresql,teradata,mongodb}/
│   └── {inventory_guard,deploy_source,deploy_config,lock,deploy_record,artifact,credentials,healthcheck,k8s,linux_service,websphere,weblogic,iis,windows_service,api_gateway,db_migration}_ops/
├── schemas/{request,golden-path}.schema.json
├── schemas/{linux,windows,api,database}/
└── charts/k8s-app/{Chart.yaml,values.yaml,values.schema.json,templates/}
```

## Contrato JSON y survey

La IDP autoriza proyecto y ambiente, resuelve `gp_project` mediante un catálogo de repositorios permitidos y llama a `POST /api/v2/job_templates/<id>/launch/`. No acepta una URL arbitraria ni una rama. El inventario es parámetro de lanzamiento, separado de `extra_vars`; la IDP lo selecciona con un mapa fijo, no el usuario final.

```json
{
  "extra_vars": {
    "gp_family": "linux",
    "gp_project": "orders",
    "gp_ref": "4f2a9c7d1e8b6035a4c2d9e7f1b3086a5c4d2e10",
    "gp_environment": "prod",
    "gp_request_id": "6f1c2a9e-3b7d-4c8a-9e21-5d0f7a6b8c43"
  },
  "inventory": 12
}
```

`gp_ref` es un SHA completo o un tag, no una rama. Se recomienda exigir SHA en producción porque un tag puede moverse; se registra siempre el commit resuelto y se verifica su pertenencia a una rama protegida en producción. El survey contiene solo estas cinco variables, con opciones cerradas para familia y ambiente; los campos de texto tienen formato y longitud validados, sin variables libres. Se desactiva `ask_variables_on_launch` y se habilita `ask_inventory_on_launch`; credencial, límite y EE no se pueden elegir al lanzar. El rol valida de nuevo el contrato y la autorización mediante un JSON Schema cerrado. Las variables adicionales tienen precedencia máxima: no se acepta Jinja ni variables internas, de conexión o credenciales.

```yaml
# Fragmento propuesto de meta/argument_specs.yml
argument_specs:
  main:
    options:
      gp_family: {type: str, required: true, choices: [k8s, linux, windows, api, database]}
      gp_project: {type: str, required: true}
      gp_ref: {type: str, required: true}
      gp_environment: {type: str, required: true, choices: [dev, staging, prod]}
      gp_request_id: {type: str, required: true}
      gp_platform: {type: dict, required: true}
```

`gp_platform` procede del inventario y contiene catálogo y destinos permitidos; los valores sensibles llegan por separado desde el plano externo, no desde la solicitud. Las tablas de despacho se mantienen en `vars/main.yml` revisado con el código.

La siguiente representación declarativa es propuesta; el survey de cada track debe restringir sus familias y el workflow único puede aceptar las cinco.

```yaml
# Representación declarativa como código del job template
job_template:
  name: golden-path
  playbook: playbooks/golden-path.yml
  execution_environment: ee-golden-path-platform
  ask_variables_on_launch: false
  ask_inventory_on_launch: true
  ask_credential_on_launch: false
  ask_limit_on_launch: false
  ask_execution_environment_on_launch: false
  job_slicing: 0
  survey_enabled: true
survey_spec:
  name: Solicitud Golden Path
  spec:
    - {variable: gp_family, question_name: Familia, type: multiplechoice, choices: "k8s\nlinux\nwindows\napi\ndatabase", required: true}
    - {variable: gp_project, question_name: Proyecto, type: text, min: 1, max: 100, required: true}
    - {variable: gp_ref, question_name: Commit o tag, type: text, min: 1, max: 128, required: true}
    - {variable: gp_environment, question_name: Ambiente, type: multiplechoice, choices: "dev\nstaging\nprod", required: true}
    - {variable: gp_request_id, question_name: ID de solicitud, type: text, min: 36, max: 36, required: true}
```

## deployment/ e índice

Tras validar el contrato de la solicitud, la primera precondición sobre los datos del proyecto es descargar **solo** `deployment/` en el ref fijado con `deploy_source_ops` y un token de solo lectura ya resuelto externamente, sin ponerlo en URL ni argumentos; se registra el commit resuelto incluso ante fallo. Puede usarse sparse checkout o un archive del proveedor Git, con límites de tamaño y verificación del SHA.

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: nodejs
  files: [linux.yaml]
```

El índice debe coincidir con proyecto y familia. Para varias familias se admite `deployment/<familia>/golden-path.yaml`; se rechaza la ambigüedad si también aplica el índice raíz. Cada archivo usa formato nativo de su tecnología: `values.yaml` para Helm y YAML propio para Linux, Windows, API o BD. Helm valida los valores sin modificarlos con `values.schema.json` del chart; el índice y cada familia/adaptador usan JSON Schema con `additionalProperties: false`. La lectura no usa `include_vars`: se conserva en una estructura acotada, sin volcar claves al espacio global.

Se rechazan rutas fuera de `deployment/`, enlaces simbólicos, Jinja y claves desconocidas; también se verifican las inclusiones transitivas de archivos. Los YAML no pueden pisar conexión ni credenciales. Los secretos aparecen solo como referencias autorizadas: un proceso externo entrega los valores ya resueltos, y el despliegue no consulta el gestor de secretos. Consulta los [ejemplos completos](ejemplos/index.md).

## Enlace dinámico

`import_playbook` es estático, se resuelve al parsear y solo se admite en el nivel superior; no existe `include_playbook`. En cambio `include_role` es dinámico y su `name` acepta una variable. El despacho sigue esta secuencia:

1. Filtrar familia y adaptador con `choices` y validar el índice.
2. Traducir cada valor mediante una tabla cerrada revisada, sin concatenar texto del usuario.
3. Comprobar que el rol seleccionado existe.
4. Invocarlo con `rolespec_validate: true` y argumentos completos.

```yaml
# Tabla de despacho propuesta para la entrada
strategy_golden_path_dispatch:
  k8s: strategy_gp_k8s
  linux: strategy_gp_linux
  windows: strategy_gp_windows
  api: strategy_gp_api
  database: strategy_gp_database
# Invocación tras validar y comprobar existencia
# ansible.builtin.include_role:
#   name: "{{ strategy_golden_path_dispatch[gp_family] }}"
#   rolespec_validate: true
```

Ansible valida `argument_specs` antes de las tasks, pero las dependencias de `meta/main.yml` corren antes incluso de esa validación. Solo la entrada declara `inventory_guard_ops` como dependencia, y este valida por sí mismo lo mínimo sin resolver secretos. Familias y adaptadores no declaran dependencias: reciben valores completos después de la validación. Las claves permitidas se cierran en JSON Schema, ya que los argument specs no cierran todas las variables globales.

## Ejemplos de roles propuestos

Los siguientes contratos son ilustrativos y todavía no están implementados. Los atómicos devuelven facts internos `__gp_`; cada entrada alternativa requiere su propio argument spec. Los valores sensibles se pasan desde fuera. Las tareas de limpieza deben ser idempotentes y los fallos de auditoría o liberación requieren tratamiento y pruebas de implementación.

### strategy_golden_path
`roles/strategy_golden_path/meta/argument_specs.yml`
```yaml
---
argument_specs:
  main:
    short_description: Valida la solicitud y enruta al Golden Path
    options:
      gp_family:
        type: str
        required: true
        choices: [k8s, linux, windows, api, database]
      gp_project:
        type: str
        required: true
      gp_ref:
        type: str
        required: true
      gp_environment:
        type: str
        required: true
        choices: [dev, staging, prod]
      gp_request_id:
        type: str
        required: true
      gp_platform:
        type: dict
        required: true
        description: Catálogo y destinos definidos por la plataforma
      gp_credentials:
        type: dict
        required: true
        no_log: true
        description: Valores resueltos por el plano externo
```
`gp_platform` viene del inventario; `gp_credentials` contiene valores ya resueltos fuera del Golden Path. Las tablas de despacho viven en `vars/main.yml` de cada rol, revisadas con el código. No se usan `defaults/` para variables operativas.
```yaml
---
# strategy_golden_path/vars/main.yml
strategy_golden_path_dispatch:
  k8s: strategy_gp_k8s
  linux: strategy_gp_linux
  windows: strategy_gp_windows
  api: strategy_gp_api
  database: strategy_gp_database
```
`roles/strategy_golden_path/tasks/main.yml`
```yaml
---
- name: Entrada | Inicializar estado
  ansible.builtin.set_fact:
    __gp_status: failed
    __gp_locked: false
    __gp_source: {}
    __gp_credentials: "{{ gp_credentials }}"
  no_log: true

- name: Entrada | Ejecución auditada
  block:
    - name: Entrada | Preflight de la solicitud
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: request
      vars:
        deploy_config_ops_request:
          gp_family: "{{ gp_family }}"
          gp_project: "{{ gp_project }}"
          gp_ref: "{{ gp_ref }}"
          gp_environment: "{{ gp_environment }}"
          gp_request_id: "{{ gp_request_id }}"
        deploy_config_ops_platform: "{{ gp_platform }}"

    - name: Entrada | Descargar deployment/ en una revisión fija
      ansible.builtin.include_role:
        name: deploy_source_ops
        tasks_from: fetch
        apply:
          no_log: true
      vars:
        deploy_source_ops_repository: "{{ __gp_request.repository }}"
        deploy_source_ops_ref: "{{ gp_ref }}"
        deploy_source_ops_path: deployment
        deploy_source_ops_family: "{{ gp_family }}"
        deploy_source_ops_token: "{{ gp_credentials.git_token }}"
      run_once: true
      no_log: true

    - name: Entrada | Cargar índice y validar archivos
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: load
      vars:
        deploy_config_ops_directory: "{{ __gp_source.directory }}"
        deploy_config_ops_family: "{{ gp_family }}"
        deploy_config_ops_project: "{{ gp_project }}"
        deploy_config_ops_environment: "{{ gp_environment }}"
        deploy_config_ops_dispatch: "{{ strategy_golden_path_dispatch }}"
      run_once: true

    - name: Entrada | Resolver clave del lock
      ansible.builtin.set_fact:
        __gp_lock_key: "{{ __gp_targets.database_lock_key if gp_family == 'database' else [gp_environment, gp_project, gp_family] | join('/') }}"

    - name: Entrada | Tomar lock con la clave resuelta
      ansible.builtin.include_role:
        name: lock_ops
        tasks_from: acquire
      vars:
        lock_ops_key: "{{ __gp_lock_key }}"
        lock_ops_owner: "{{ gp_request_id }}"
        lock_ops_backend: "{{ gp_platform.lock_backend }}"
      run_once: true

    - name: Entrada | Marcar lock adquirido
      ansible.builtin.set_fact:
        __gp_locked: true

    - name: Entrada | Comprobar que la ruta existe
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: check_role
      vars:
        deploy_config_ops_role: "{{ strategy_golden_path_dispatch[gp_family] }}"

    - name: Entrada | Registrar inicio
      ansible.builtin.include_role:
        name: deploy_record_ops
        tasks_from: start
      vars:
        deploy_record_ops_request_id: "{{ gp_request_id }}"
        deploy_record_ops_commit: "{{ __gp_source.commit }}"
      run_once: true

    - name: Entrada | Enrutar a la familia
      ansible.builtin.include_role:
        name: "{{ strategy_golden_path_dispatch[gp_family] }}"
        apply:
          no_log: true
        rolespec_validate: true
      vars:
        gp_context:
          request_id: "{{ gp_request_id }}"
          project: "{{ gp_project }}"
          environment: "{{ gp_environment }}"
          family: "{{ gp_family }}"
          commit: "{{ __gp_source.commit }}"
          directory: "{{ __gp_source.directory }}"
          database_type: "{{ __gp_index.spec.database_type | default('') }}"
        gp_adapter: "{{ __gp_index.spec.adapter }}"
        gp_config: "{{ __gp_config }}"
        gp_targets: "{{ __gp_targets }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true

    - name: Entrada | Marcar éxito
      ansible.builtin.set_fact:
        __gp_status: succeeded
  rescue:
    - name: Entrada | Conservar el error
      ansible.builtin.set_fact:
        __gp_status: failed
        __gp_error: "{{ ansible_failed_task.name | default('desconocida') }}"

    - name: Entrada | Propagar el error
      ansible.builtin.fail:
        msg: "Falló el Golden Path en: {{ __gp_error }}"
  always:
    - name: Entrada | Publicar resultado
      ansible.builtin.include_role:
        name: deploy_record_ops
        tasks_from: finish
      vars:
        deploy_record_ops_request_id: "{{ gp_request_id }}"
        deploy_record_ops_status: "{{ __gp_status }}"
      run_once: true

    - name: Entrada | Liberar lock si pertenece a esta solicitud
      ansible.builtin.include_role:
        name: lock_ops
        tasks_from: release
      vars:
        lock_ops_key: "{{ __gp_lock_key }}"
        lock_ops_owner: "{{ gp_request_id }}"
        lock_ops_backend: "{{ gp_platform.lock_backend }}"
      run_once: true
      when: __gp_locked | default(false)

    - name: Entrada | Eliminar temporales
      ansible.builtin.include_role:
        name: deploy_source_ops
        tasks_from: cleanup
      run_once: true
```



`deploy_config_ops` con `tasks_from: request` publica `__gp_request` con el repositorio resuelto desde el catálogo y la referencia de credencial Git. `deploy_source_ops` publica `__gp_source` con directorio y commit; `deploy_config_ops` con `tasks_from: load` publica `__gp_index`, `__gp_config` y `__gp_targets` tras validar índice, configuración y destinos autorizados. Para BD, `__gp_targets.database_lock_key` identifica la base destino de forma estable y autorizada. La plataforma relaciona la referencia Git con el token resuelto.

La dependencia se ejecuta antes de la validación del rol y comprueba por sí sola el inventario, sin resolver secretos.

```yaml
# strategy_golden_path/meta/main.yml
dependencies:
  - role: inventory_guard_ops
```

La entrada valida la solicitud, obtiene y valida la fuente, resuelve y adquiere el lock, comprueba la ruta, registra el inicio y despacha. Ante error conserva solo el nombre seguro de la fase; en `always` publica el resultado, libera el lock propio y limpia. El registro final debe tolerar un inicio incompleto; la implementación debe garantizar que un fallo en una tarea de `always` no impida las demás. Para BD la clave de lock debe ser la base destino, resuelta antes de adquirirlo.

### strategy_gp_linux
`strategy_gp_linux` declara en su argument spec `gp_context`, `gp_adapter`, `gp_config`, `gp_targets` y `gp_credentials` como obligatorios; `gp_credentials` lleva `no_log: true`, con `choices: [nodejs, python, websphere, weblogic]` para `gp_adapter`.
```yaml
---
# strategy_gp_linux/vars/main.yml
strategy_gp_linux_dispatch:
  nodejs: linux_adapter_nodejs
  python: linux_adapter_python
  websphere: linux_adapter_websphere
  weblogic: linux_adapter_weblogic
```
`roles/strategy_gp_linux/tasks/main.yml`
```yaml
---
- name: Linux | Validar adaptador y host
  ansible.builtin.assert:
    that:
      - gp_adapter in strategy_gp_linux_dispatch
      - gp_context.family == 'linux'
      - inventory_hostname in gp_targets.hosts
    quiet: true

- name: Linux | Preparar parámetros internos
  ansible.builtin.set_fact:
    __gp_context: "{{ gp_context }}"
    __gp_credentials: "{{ gp_credentials }}"
  no_log: true

- name: Linux | Desplegar en el host destino
  block:
    - name: Linux | Verificar existencia del adaptador
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: check_role
      vars:
        deploy_config_ops_role: "{{ strategy_gp_linux_dispatch[gp_adapter] }}"

    - name: Linux | Verificar conectividad y prerrequisitos
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: preflight
      vars:
        artifact_ops_artifact: "{{ gp_config.artifact }}"

    - name: Linux | Guardar versión actual
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: snapshot
        apply:
          no_log: true
      no_log: true
      vars:
        artifact_ops_target: "{{ gp_targets.linux_adapter_targets[gp_adapter] }}"
        artifact_ops_app: "{{ gp_context.project }}"

    - name: Linux | Ejecutar adaptador
      ansible.builtin.include_role:
        name: "{{ strategy_gp_linux_dispatch[gp_adapter] }}"
        apply:
          no_log: true
        rolespec_validate: true
      vars:
        gp_context: "{{ __gp_context }}"
        linux_config: "{{ gp_config }}"
        linux_target: "{{ gp_targets.linux_adapter_targets[gp_adapter] }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true

    - name: Linux | Comprobar salud
      ansible.builtin.include_role:
        name: healthcheck_ops
      vars:
        healthcheck_ops_url: "{{ gp_targets.healthcheck_url }}"
  rescue:
    - name: Linux | Restaurar versión anterior mediante el mismo adaptador
      ansible.builtin.include_role:
        name: "{{ strategy_gp_linux_dispatch[gp_adapter] }}"
        apply:
          no_log: true
        tasks_from: rollback
        rolespec_validate: true
      when: __gp_snapshot is defined and (__gp_snapshot.exists | default(false))
      vars:
        gp_context: "{{ __gp_context }}"
        linux_config: "{{ gp_config }}"
        linux_target: "{{ gp_targets.linux_adapter_targets[gp_adapter] }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true

    - name: Linux | Terminar con error
      ansible.builtin.fail:
        msg: "Falló el despliegue Linux de {{ gp_context.project }}"
  always:
    - name: Linux | Limpiar archivos temporales del host
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: cleanup
      vars:
        artifact_ops_request_id: "{{ gp_context.request_id }}"
```



La familia valida adaptador y destino antes de operar, verifica prerrequisitos, toma snapshot, ejecuta y comprueba salud. Su `rescue` llama al mismo adaptador para rollback si hay snapshot y `always` limpia temporales. `gp_credentials` es obligatorio y sensible en sus argument specs.

### linux_adapter_weblogic
`roles/linux_adapter_weblogic/tasks/main.yml`
```yaml
---
- name: WebLogic | Validar tipo de artefacto y destino
  ansible.builtin.assert:
    that:
      - linux_config.artifact.type in ['ear', 'war']
      - linux_target.server_type == 'weblogic'
    quiet: true

- name: WebLogic | Aplicar despliegue
  block:
    - name: WebLogic | Descargar y verificar firma y digest
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: fetch
        apply:
          no_log: true
      no_log: true
      vars:
        artifact_ops_artifact: "{{ linux_config.artifact }}"
        artifact_ops_request_id: "{{ gp_context.request_id }}"

    - name: WebLogic | Desplegar aplicación
      ansible.builtin.include_role:
        name: weblogic_ops
        tasks_from: deploy
        apply:
          no_log: true
      vars:
        weblogic_ops_name: "{{ gp_context.project }}"
        weblogic_ops_artifact_path: "{{ __gp_artifact.path }}"
        weblogic_ops_artifact_type: "{{ linux_config.artifact.type }}"
        weblogic_ops_cluster: "{{ linux_target.cluster }}"
        weblogic_ops_admin_url: "{{ linux_target.admin_url }}"
        weblogic_ops_username: "{{ gp_credentials.weblogic_username }}"
        weblogic_ops_password: "{{ gp_credentials.weblogic_password }}"
      no_log: true
  rescue:
    - name: WebLogic | Registrar fase fallida
      ansible.builtin.set_fact:
        __gp_failed_adapter: linux_adapter_weblogic

    - name: WebLogic | Devolver el fallo a strategy_gp_linux
      ansible.builtin.fail:
        msg: "Falló linux_adapter_weblogic"
```
El adaptador devuelve el fallo a la familia, que es la única que ejecuta el rollback mediante `linux_adapter_weblogic/tasks/rollback.yml`. Para WebSphere o WebLogic, el snapshot captura el artefacto y el estado desplegado en el servidor; en la implementación, cada adaptador puede exponer su propio punto de entrada de snapshot.
`roles/linux_adapter_weblogic/meta/argument_specs.yml`
```yaml
---
argument_specs:
  main:
    short_description: Despliega un EAR o WAR en WebLogic
    options:
      gp_context:
        type: dict
        required: true
      linux_config:
        type: dict
        required: true
        options:
          artifact:
            type: dict
            required: true
            options:
              type: {type: str, required: true, choices: [ear, war]}
              ref: {type: str, required: true}
              digest: {type: str, required: true}
      gp_credentials: {type: dict, required: true, no_log: true}
      linux_target:
        type: dict
        required: true
        options:
          server_type: {type: str, required: true, choices: [weblogic]}
          admin_url: {type: str, required: true}
          cluster: {type: str, required: true}
          credential_ref: {type: str, required: true}
  rollback:
    short_description: Restaura la versión anterior de la aplicación
    options:
      gp_context: {type: dict, required: true}
      linux_config: {type: dict, required: true}
      linux_target: {type: dict, required: true}
      gp_credentials: {type: dict, required: true, no_log: true}
```




El punto de entrada de recuperación usa la misma credencial ya entregada y restaura el snapshot; su contrato `rollback` aparece arriba.

```yaml
# linux_adapter_weblogic/tasks/rollback.yml
---
- name: WebLogic | Restaurar snapshot
  ansible.builtin.include_role:
    name: weblogic_ops
    tasks_from: rollback
    apply:
      no_log: true
  vars:
    weblogic_ops_name: "{{ gp_context.project }}"
    weblogic_ops_snapshot: "{{ __gp_snapshot }}"
    weblogic_ops_admin_url: "{{ linux_target.admin_url }}"
    weblogic_ops_username: "{{ gp_credentials.weblogic_username }}"
    weblogic_ops_password: "{{ gp_credentials.weblogic_password }}"
  no_log: true
```

### strategy_gp_database

Fragmento de despacho dentro del `block` de `strategy_gp_database/tasks/main.yml`. Antes del bloque, el rol copia `gp_context` a `__gp_context` con `set_fact`:
```yaml
---
- name: Base de datos | Validar grupo y motor
  ansible.builtin.assert:
    that:
      - gp_config.database_type in strategy_gp_database_dispatch
      - gp_context.database_type == gp_config.database_type
      - gp_adapter == gp_config.engine
    quiet: true

- name: Base de datos | Validar que el motor pertenece al grupo
  ansible.builtin.assert:
    that:
      - gp_adapter in strategy_gp_database_dispatch[gp_config.database_type]
    quiet: true

- name: Base de datos | Ejecutar migración una sola vez
  ansible.builtin.include_role:
    name: "{{ strategy_gp_database_dispatch[gp_config.database_type][gp_adapter] }}"
    apply:
      no_log: true
    rolespec_validate: true
  vars:
    gp_context: "{{ __gp_context }}"
    database_config: "{{ gp_config }}"
    database_target: "{{ gp_targets.database_targets[gp_config.target_ref] }}"
  run_once: true
  no_log: true
```

El grupo y motor deben concordar antes del despacho; `run_once` evita migrar una vez por host. El destino y las credenciales proceden de la plataforma externa.

## Adaptadores por familia

| Familia | Adaptadores y alcance |
| --- | --- |
| Kubernetes | `k8s_adapter_helm`: chart y valores nativos. |
| Linux | `linux_adapter_nodejs` (tgz, systemd o PM2), `linux_adapter_python` (wheel o venv), `linux_adapter_websphere` y `linux_adapter_weblogic`. WebSphere y WebLogic son licenciados; Open Liberty y WildFly son alternativas open source que necesitarían adaptadores propios. EAR, WAR y JAR son formatos, no adaptadores. |
| Windows | `windows_adapter_iis` y `windows_adapter_service`: sitio IIS o servicio Windows. |
| API | `api_adapter_gateway`: definición OpenAPI, rutas y políticas en el gateway. |
| Base de datos | `database_adapter_oracle`, `database_adapter_postgresql`, `database_adapter_teradata` y `database_adapter_mongodb`. Oracle y Teradata son licenciados; Teradata es un almacén analítico. |

Ejemplos resumidos de configuración por familia (son contratos ilustrativos, no esquemas implementados):

```yaml
# Kubernetes
replicaCount: 3
image: {repository: registry.example.com/apps/orders, digest: "sha256:3333333333333333333333333333333333333333333333333333333333333333"}
```
```yaml
# Linux
artifact: {type: tgz, ref: "oci://registry.example.com/apps/orders:1.0", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
runtime: {process_manager: pm2, entrypoint: server.js, port: 8080}
```
```yaml
# Windows
artifact: {type: zip, ref: "oci://registry.example.com/apps/orders:1.0", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
site: {name: orders, application_pool: orders, port: 8080}
target_ref: orders-iis
```
```yaml
# API
api: {definition: openapi.yaml, route: /orders, policy: standard}
```
```yaml
# Base de datos
database_type: relational
engine: postgresql
migration: {tool: liquibase, changelog: changelog/db.changelog-master.yaml}
target_ref: orders-primary
```

`migration.tool` es ilustrativo y depende de la decisión abierta sobre herramientas.

La familia API solo publica en el gateway; el backend se despliega con K8s, Linux o Windows. La IDP encadena primero el despliegue del backend, después su prueba de salud y finalmente la publicación de la API. La familia Linux realiza preflight, guarda una versión anterior y, ante fallo, solicita rollback al mismo adaptador; limpia temporales en `always`. Por ejemplo, el adaptador WebLogic valida EAR/WAR y destino, recibe una credencial ya resuelta, verifica firma y digest, llama a `weblogic_ops` y propaga el fallo; la familia decide la recuperación.

### Migraciones de base de datos

La familia cambia esquemas y datos en motores existentes, no instala bases. Despacha en dos niveles, sin otra capa de roles:

```yaml
strategy_gp_database_dispatch:
  relational:
    oracle: database_adapter_oracle
    postgresql: database_adapter_postgresql
    teradata: database_adapter_teradata
  nonrelational:
    mongodb: database_adapter_mongodb
```

Se valida que grupo, motor e índice coincidan y que el adaptador exista antes de invocarlo. La migración corre una vez por base, no por host. No se revierte automáticamente un cambio destructivo: se prefiere expandir y luego contraer, detener ante fallo y registrar el estado para una corrección o rollback aprobado.

La herramienta queda abierta; evaluar licencias, compatibilidad, control de historial, mantenimiento y pruebas de los cambios reales:

| Opción | Alcance y condición |
| --- | --- |
| Liquibase Community 5.x | FSL-1.1-ALv2, no open source según OSI; cada versión pasa a Apache 2.0 dos años después de publicarse. Las extensiones actuales `liquibase-mongodb` y `liquibase-teradata` usan FSL. Aceptar FSL es una opción. |
| Liquibase 4.33.0 | Publicado el 9 de julio de 2025 bajo Apache 2.0. Fijarlo exige asumir su mantenimiento y verificar la licencia de extensiones compatibles. |
| Flyway Community | Apache 2.0; su lista incluye Oracle, PostgreSQL y MongoDB, no Teradata. Comprobar capacidades y edición para cada operación. |
| Teradata nativo | BTEQ ejecuta DDL/SQL y TPT realiza cargas; no mantienen historial de migraciones. Una tabla propia debe registrar versión y checksum. |
| MongoDB | Extensión `liquibase-mongodb`, Flyway, herramienta nativa o migraciones propias. MongoDB Server usa SSPL. |

La lista de Community 5.0 sí incluye Teradata Database; el soporte efectivo con Community 5.x y la compatibilidad de la extensión deben validarse con una prueba. Los drivers y clientes administrativos requieren revisión de licencia antes de incluirlos en el EE. No se elige una herramienta en este diseño.

## Credenciales resueltas fuera del Golden Path

Un plano externo resuelve usuarios, contraseñas y tokens antes de la ejecución y entrega valores listos para usar. Golden Path no consulta gestores de secretos ni ejecuta su ciclo de vida. `deployment/` contiene únicamente referencias autorizadas, nunca valores; la correspondencia entre referencia, destino y valor la controla la plataforma. El token Git también llega resuelto con alcance de solo lectura.

| Opción abierta | Ventajas | Desventajas |
| --- | --- | --- |
| Playbook propio de credenciales y secretos, delgado, con su `strategy_*` | Aísla ciclo de vida, políticas y permisos; permite integrar un proveedor central. | Requiere una entrega segura entre ejecuciones, caducidad, aislamiento y coordinación; no usar `set_stats` ni artefactos para pasar secretos. |
| Credenciales del job template de AAP con tipos personalizados | Control de acceso y entrega integrados en el controlador; inyectores de entorno o `extra_vars`. | Acopla a AAP; requiere gobernar tipos, nombres, acceso y rotación, y evitar colisiones y exposición de variables. |

Como recomendación inicial, preferir credenciales de AAP con tipos personalizados y permisos mínimos cuando satisfagan la integración; usar el playbook externo cuando se requiera un ciclo de vida independiente, siempre que exista un canal de entrega efímero y seguro probado. La elección sigue abierta. La documentación de [tipos personalizados de AWX](https://docs.ansible.com/projects/awx/en/24.6.1/userguide/credential_types.html) describe inyectores de entorno y variables extra.

Cada rol que recibe valores sensibles los declara en `meta/argument_specs.yml`, también para `rollback`:

```yaml
argument_specs:
  main:
    options:
      gp_credentials:
        type: dict
        required: true
        no_log: true
        description: Credenciales resueltas externamente
```

**Advertencia técnica:** `no_log: true` en la tarea `include_role` protege la inclusión, pero no se propaga por sí solo a las tareas internas. En cada rol, marcar con `no_log: true` cada tarea que recibe, utiliza o produce secretos, incluidos los puntos de entrada de recuperación y roles anidados. En las inclusiones sensibles de estos ejemplos se usa además `apply: {no_log: true}` dentro de `include_role` para transmitir la palabra clave a las tareas del rol incluido, y `no_log: true` fuera para proteger la propia inclusión. `apply` afecta a las tareas del rol incluido y es una protección adicional: una tarea o bloque más específico puede cambiar el valor heredado. No sustituye la protección propia de las tareas sensibles en roles anidados ni en handlers.

Ejemplo ilustrativo de una tarea interna de `weblogic_ops` que usa una credencial y se protege por sí misma:

```yaml
# weblogic_ops/tasks/deploy.yml (fragmento ilustrativo)
- name: WebLogic | Autenticar contra la administración
  ansible.builtin.uri:
    url: "{{ weblogic_ops_admin_url }}/management/health"
    url_username: "{{ weblogic_ops_username }}"
    url_password: "{{ weblogic_ops_password }}"
    force_basic_auth: true
    validate_certs: true
  no_log: true
```

La marca `no_log` de una opción en `argument_specs` identifica el argumento sensible durante la validación del rol; no convierte la variable en secreta en todos sus usos ni sustituye `no_log` en las tareas. La validación solo ocurre si existe la especificación correspondiente y está habilitada. No registrar credenciales en `deploy_record_ops`, `set_stats` ni artefactos de auditoría; tampoco imprimirlas mediante depuración, pues `no_log` no protege toda salida de depuración. Consultar [include_role y apply](https://docs.ansible.com/ansible/latest/collections/ansible/builtin/include_role_module.html), [precedencia de palabras clave](https://docs.ansible.com/ansible/latest/reference_appendices/general_precedence.html#playbook-keywords), [registro y no_log](https://docs.ansible.com/ansible/latest/reference_appendices/logging.html) y [validación de argumentos de roles](https://docs.ansible.com/ansible/latest/playbook_guide/playbooks_reuse_roles.html#role-argument-validation).

## Seguridad

Aplicar mínimo privilegio y autorización por proyecto y ambiente en la IDP y AAP. El catálogo limita repositorios, destinos y referencias; el inventario y AAP controlan conexión y credenciales. Verificar firma y digest de artefactos y EE; la firma del artefacto sigue la política de la plataforma para registro OCI privado y firma de artefactos, sin añadir campos obligatorios al contrato. Además, restringir el token Git a lectura y evitar secretos en logs (`no_log` donde corresponda). El ciclo de vida de secretos tiene una ejecución restringida independiente. Proteger los esquemas, tablas de despacho y charts mediante revisión y ramas protegidas. Los ejemplos usan datos ficticios.

La validación debe limitar longitud y tipo de entradas, resolver rutas reales y rechazar symlinks antes de leer, así como validar inclusiones transitivas y tamaño total. No ejecutar plantillas del repositorio; aplicar esquemas cerrados y revisar las fuentes de roles y charts. Limitar acceso a inventarios, credenciales y destinos, usar TLS, rotación y caducidad, y ensayar que errores y depuración no filtren valores.

## Inventario por ambiente y Execution Environments

Un job template puede recibir el inventario por ambiente desde la IDP mediante `ask_inventory_on_launch`; cada inventario permite RBAC y credenciales separadas. La guardia compara su ambiente declarado con `gp_environment` antes de conectar. Un inventario construido también es posible, pero reúne ambientes bajo un mismo control y depende más del filtrado.

Se recomienda separar dos job templates y dos EE por dependencias: plataforma para K8s, Linux, API y BD; Windows con `pywinrm`, `pypsrp`, `krb5`/Kerberos y `ansible.windows`. Ansible corre en Linux y administra Windows por WinRM, PSRP o SSH. Como alternativa queda un EE único versionado cuidadosamente, con imagen mayor y parches compartidos. Si se exige un solo endpoint, un workflow job template puede estar delante; sus nodos ramifican por éxito, fallo o siempre, por lo que una opción es que cada track termine sin cambios para familias ajenas. Esto añade lanzamientos y exige probar la transferencia del inventario. La elección sigue abierta; cada survey interno debe limitarse a su track.

## Concurrencia y locks

Permitir concurrencia entre proyectos distintos y adquirir un lock distribuido por ambiente, proyecto y familia; en BD, por base destino. Usar lease con expiración, liberar solo el lock propio y rechazar un `gp_request_id` repetido. Una cancelación forzada puede impedir `always`: un proceso de reconciliación expira locks y marca registros abiertos como interrumpidos.

El backend del lock debe ofrecer adquisición atómica y lease renovable durante ejecuciones largas. La clave y el dueño se verifican al liberar; un lease vencido no autoriza a un job antiguo a liberar el lock de otro. Las solicitudes repetidas requieren una política idempotente persistente, incluso después de terminar el job.

## Auditoría y registro de despliegue

Registrar inicio y fin con ID de solicitud, actor autenticado por la IDP, proyecto, familia, adaptador, ambiente, commit resuelto, digest de artefacto y EE, ID del job AAP, tiempos, resultado y rollback. Publicar resultados mediante `set_stats` para consulta de la IDP y enviarlos a almacenamiento append-only, sin secretos. El registro y la limpieza deben contemplar fallos y cancelaciones.

Los datos se seleccionan mediante una lista permitida, sin serializar variables completas, referencias sensibles ni mensajes de módulos que puedan contener credenciales. Registrar fases fallidas y resultado de recuperación sin copiar el error bruto. El actor debe proceder de identidad autenticada y no de texto elegido por quien solicita. La reconciliación identifica jobs interrumpidos y conserva su trazabilidad.

## Riesgos

| Riesgo | Tratamiento propuesto |
| --- | --- |
| Ref o artefacto mutable | Registrar SHA y digest; exigir SHA en producción y verificar firma. |
| Configuración hostil o credencial expuesta | Esquemas cerrados, rutas acotadas, referencias autorizadas y mínimo privilegio. |
| Rollback incompleto | Probar recuperación por adaptador; no revertir automáticamente cambios destructivos de BD. |
| Cancelación o lock vencido | Lease y reconciliación de registros; comprobar propiedad antes de liberar. |
| Dependencias y licencias | Revisar versiones, drivers y derechos de WebSphere, WebLogic, Oracle y Teradata antes de distribuirlos. |

## Decisiones abiertas

Decidir entre playbook externo de secretos e inyección de credenciales de AAP y verificar la entrega segura entre ejecuciones; confirmar mobile; elegir el nombre de adaptadores y la adaptación del checker; decidir uno o dos EE y la entrada de workflow; seleccionar herramientas de migración por motor; definir backend de locks, registro append-only, política de firmas y prueba de transferencia del inventario. La selección requiere prototipos y revisión de seguridad y licencias.

## Plan Docs-as-Code

1. Actualizar el estándar y el reconocimiento de nombres acordado.
2. Escribir la especificación y los contratos de entrada, índices, esquemas y operación.
3. Implementar roles, playbook, EE y configuración de AAP según la especificación.
4. Probar contratos, seguridad, recuperación, concurrencia y cada adaptador en sus destinos.
5. Verificar paridad entre documentación y código y mantenerla en CI.

## Fuentes

- [Importación de playbooks](https://docs.ansible.com/ansible/latest/collections/ansible/builtin/import_playbook_module.html), [include_role](https://docs.ansible.com/ansible/latest/collections/ansible/builtin/include_role_module.html) y [validación de argumentos](https://docs.ansible.com/ansible/latest/playbook_guide/playbooks_reuse_roles.html#role-argument-validation).
- [Licencia FSL de Liquibase](https://www.liquibase.com/blog/liquibase-community-for-the-future-fsl), [licencia 5.0.5](https://github.com/liquibase/liquibase/blob/v5.0.5/LICENSE.txt), [extensión MongoDB](https://github.com/liquibase/liquibase-mongodb) y [extensión Teradata](https://github.com/liquibase/liquibase-teradata).
- [Versión 4.33.0](https://github.com/liquibase/liquibase/releases/tag/v4.33.0) y [licencia Apache 2.0](https://github.com/liquibase/liquibase/blob/v4.33.0/LICENSE.txt); [bases de Liquibase Community 5.0](https://docs.liquibase.com/community/integration-guide-5-0/what-databases-are-supported-by-liquibase).
- [Licencia Flyway](https://github.com/flyway/flyway/blob/main/LICENSE.txt), [bases compatibles](https://www.red-gate.com/products/flyway/supported-databases/) y [referencia BTEQ](https://docs.teradata.com/r/Basic-Teradata-Query-Reference/February-2022/Introduction-to-BTEQ/Overview-of-BTEQ).

- [Descriptor de catálogo de Backstage](https://backstage.io/docs/features/software-catalog/descriptor-format/), [charts y values.schema.json de Helm](https://helm.sh/docs/topics/charts/) y [partial clone de Git](https://git-scm.com/docs/partial-clone).
- [Surveys de AAP](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.4/html/automation_controller_user_guide/controller-job-templates), [variables de job templates](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.4/html/automation_controller_user_guide/controller-job-templates), [workflows de AAP](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.4/html/automation_controller_user_guide/controller-workflows) y [tipos de credencial personalizados](https://docs.ansible.com/projects/awx/en/24.6.1/userguide/credential_types.html).
