# Golden Path v2: una entrada para todas las familias

> **Estado: implementación v2**: consulta el [archivo de versiones](../v1/README.md), la [guía v1](../v1/golden-path-deploy-k8s/index.md), la [guía vigente de despliegue](../golden-path-deploy-k8s/index.md) y la [estrategia vigente de credenciales y secretos](../estrategia-credenciales-secretos/index.md).

[Inicio](../../../index.html) · [Contrato de despliegue](contrato-deployment.md) · [Ejemplos completos](ejemplos/index.md) · [Catálogo de adaptadores](adaptadores/index.md) · [Concurrencia](concurrencia.md) · [Guía para principiantes](guia-principiantes.md) · [Versión HTML](index.html)

## Contexto y problema

Una plataforma de desarrolladores (IDP) solo se comunica con Ansible Automation Platform (AAP) por API. Usa un contrato JSON para cuatro familias: Kubernetes, Linux, API y base de datos. Cada proyecto conserva su configuración en `.deploy/`. Un solo playbook de interfaz recibe la solicitud y delega la ejecución.

## Decisiones

| Tema | Decisión acordada |
| --- | --- |
| Entrada | Un contrato mínimo y un playbook de un play y un rol. |
| Configuración | Índice y archivos nativos bajo `.deploy/`, descargados en una revisión fija. |
| Ejecución | Entrada, familia y adaptador coordinan; los roles atómicos hacen el trabajo. |
| Credenciales | Los tipos personalizados de credencial de AAP entregan valores resueltos; se requiere mínimo privilegio. |
| API | Publica en el gateway; el backend tiene su propio despliegue y prueba de salud. |

## Arquitectura

```mermaid
flowchart LR
  IDP --> API[API de AAP] --> JT[Job template]
  JT --> EE[Execution Environment] --> PB[Playbook de interfaz]
  PB --> GP[strategy_gp_dispatcher] --> F[strategy_gp_familia]
  F --> A[familia_adapter_tecnologia] --> O[Roles atómicos _ops]
  F --> O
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
| 2 | `strategy_gp_dispatcher`, `strategy_gp_<familia>`, adaptadores | Despacho y orquestación; la familia aplica preflight, `block`, `rescue` y `always`, incluido rollback cuando sea posible. |
| 1 | `*_ops` | Operaciones concretas y reutilizables. Un rol atómico en uso conserva todas sus tareas aunque una estrategia use solo algunas. |

Las variables operativas obligatorias se declaran con `required: true` en `meta/argument_specs.yml`, nunca en `defaults/`. Los puntos de entrada alternativos con `tasks_from` tienen su propia especificación. Solo Linux y base de datos tienen adaptadores. Sus nombres siguen `familia_adapter_tecnologia`, en minúsculas y con segmentos alfanuméricos separados por guiones bajos; el checker valida la convención. Kubernetes y API llaman directamente a roles atómicos. `vars/` solo admite tablas de despacho cerradas o constantes internas declaradas explícitamente en la lista permitida del checker; los valores operativos, de entorno o de cliente vienen desde afuera y son obligatorios en el argument spec.

El playbook propuesto conserva el patrón de guardia de inventario:

```yaml
---
- name: Golden Path
  hosts: localhost,all
  gather_facts: false
  roles:
    - strategy_gp_dispatcher
```

`hosts: localhost,all` garantiza que el play corra aunque falte el destino. `inventory_guard_ops` valida inventario, límite y ambiente antes de conectar y excluye hosts que no sean destino. La conexión proviene del inventario.

## Árbol de la colección

Este árbol refleja la implementación v2. El catálogo contiene 27 roles y 12 esquemas JSON en `schemas/`, además del esquema de valores del chart.

```text
ansible-platform-v2/
├── playbooks/golden-path.yml
├── execution-environments/platform/execution-environment.yml
├── roles/
│   ├── strategy_gp_dispatcher/{meta,tasks,vars}/
│   ├── strategy_gp_{k8s,linux,api,database}/
│   ├── linux_adapter_{nodejs,python,websphere,weblogic}/
│   ├── database_adapter_{oracle,postgresql,teradata,mongodb}/
│   └── {inventory_guard,deploy_source,deploy_config,lock,deploy_record,artifact,credentials,healthcheck,k8s,linux_service,websphere,weblogic,api_gateway,db_migration}_ops/
├── schemas/{request,golden-path}.schema.json
├── schemas/{linux,api,database}/
└── charts/k8s-app/{Chart.yaml,values.yaml,values.schema.json,templates/}
```

## Contrato JSON y survey

La IDP autoriza proyecto y ambiente, resuelve `gp_project` mediante un catálogo de repositorios permitidos y llama a `POST /api/v2/job_templates/<id>/launch/`. No acepta una URL arbitraria ni una rama. El job template usa el inventario dev fijo.

```json
{
  "extra_vars": {
    "gp_family": "linux",
    "gp_adapter": "nodejs",
    "gp_project": "orders",
    "gp_ref": "4f2a9c7d1e8b6035a4c2d9e7f1b3086a5c4d2e10",
    "gp_environment": "dev",
    "gp_request_id": "6f1c2a9e-3b7d-4c8a-9e21-5d0f7a6b8c43"
  }
}
```

En dev, `gp_ref` acepta un SHA completo de 40 caracteres hexadecimales o `refs/tags/<tag>`; no se aceptan ramas. Se registra siempre el commit resuelto. El survey contiene solo estas seis variables, con opciones cerradas para familia y ambiente; los campos de texto tienen formato y longitud validados, sin variables libres. Se desactiva `ask_variables_on_launch` y se desactiva `ask_inventory_on_launch`; credencial, límite y EE no se pueden elegir al lanzar. El rol valida de nuevo el contrato y la autorización mediante un JSON Schema cerrado. Las variables adicionales tienen precedencia máxima: no se acepta Jinja ni variables internas, de conexión o credenciales.

```yaml
# Fragmento propuesto de meta/argument_specs.yml
argument_specs:
  main:
    options:
      gp_family: {type: str, required: true, choices: [k8s, linux, api, database]}
      gp_adapter: {type: str, required: false}
      gp_project: {type: str, required: true}
      gp_ref: {type: str, required: true}
      gp_environment: {type: str, required: true, choices: [dev]}
      gp_request_id: {type: str, required: true}
      gp_platform: {type: dict, required: true}
```

`gp_platform` procede del inventario y contiene catálogo y destinos permitidos; los valores sensibles llegan por separado desde el plano externo, no desde la solicitud. Las tablas de despacho se mantienen en `vars/main.yml` revisado con el código.

El survey del job template acepta las cuatro familias.

```yaml
# Representación declarativa como código del job template
job_template:
  name: golden-path
  playbook: playbooks/golden-path.yml
  execution_environment: ee-golden-path-platform
  ask_variables_on_launch: false
  inventory: dev
  ask_inventory_on_launch: false
  ask_credential_on_launch: false
  ask_limit_on_launch: false
  ask_execution_environment_on_launch: false
  allow_simultaneous: true
  job_slice_count: 1
  survey_enabled: true
survey_spec:
  name: Solicitud Golden Path
  spec:
    - {variable: gp_family, question_name: Familia, type: multiplechoice, choices: "k8s\nlinux\napi\ndatabase", required: true}
    - {variable: gp_adapter, question_name: Adaptador, type: text, required: false}
    - {variable: gp_project, question_name: Proyecto, type: text, min: 1, max: 100, required: true}
    - {variable: gp_ref, question_name: Commit o tag, type: text, min: 1, max: 128, required: true}
    - {variable: gp_environment, question_name: Ambiente, type: multiplechoice, choices: "dev", required: true}
    - {variable: gp_request_id, question_name: ID de solicitud, type: text, min: 36, max: 36, required: true}
```

## .deploy/ e índice

Tras validar el contrato de la solicitud, la primera precondición sobre los datos del proyecto es descargar **solo** `.deploy/` en el ref fijado con `deploy_source_ops` y un token de solo lectura ya resuelto externamente, sin ponerlo en URL ni argumentos; se registra el commit resuelto al iniciar el despliegue. Se usa sparse checkout y el token debe tener permisos de solo lectura.

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: nodejs
```

El índice debe coincidir con proyecto, familia y adaptador de la solicitud. Siempre se leen exactamente dos archivos de configuración: `.deploy/golden-path.yaml` y el archivo nativo de nombre fijo: `values.yaml`, `linux.yaml`, `database.yaml` o `api.yaml`. OpenAPI y las migraciones son recursos referenciados, no archivos de configuración adicionales, y sus rutas deben permanecer dentro de `.deploy/`. Cada archivo usa formato nativo de su tecnología: `values.yaml` para Helm y YAML propio para Linux, API o BD. Helm valida los valores sin modificarlos con `values.schema.json` del chart; el índice y cada familia/adaptador usan JSON Schema con `additionalProperties: false`. La lectura no usa `include_vars`: se conserva en una estructura acotada, sin volcar claves al espacio global.

Se rechazan rutas fuera de `.deploy/`, enlaces simbólicos, Jinja y claves desconocidas; también se verifican las inclusiones transitivas de archivos. Los YAML no pueden pisar conexión ni credenciales. Los secretos aparecen solo como referencias autorizadas: un proceso externo entrega los valores ya resueltos, y el despliegue no consulta el gestor de secretos. Consulta los [ejemplos completos](ejemplos/index.md).

## Enlace dinámico

`import_playbook` es estático, se resuelve al parsear y solo se admite en el nivel superior; no existe `include_playbook`. En cambio `include_role` es dinámico y su `name` acepta una variable. El despacho sigue esta secuencia:

1. Filtrar familia y adaptador con `choices` y validar el índice.
2. Traducir cada valor mediante una tabla cerrada revisada, sin concatenar texto del usuario.
3. Comprobar que el rol seleccionado existe.
4. Invocarlo con `rolespec_validate: true` y argumentos completos.

```yaml
# Tabla de despacho propuesta para la entrada
strategy_gp_dispatcher_dispatch:
  k8s: strategy_gp_k8s
  linux: strategy_gp_linux
  api: strategy_gp_api
  database: strategy_gp_database
# Invocación tras validar y comprobar existencia
# ansible.builtin.include_role:
#   name: "{{ strategy_gp_dispatcher_dispatch[gp_family] }}"
#   rolespec_validate: true
```

Ansible valida `argument_specs` antes de las tasks, pero las dependencias de `meta/main.yml` corren antes incluso de esa validación. Solo la entrada declara `inventory_guard_ops` como dependencia, y este valida por sí mismo lo mínimo sin resolver secretos. Familias y adaptadores no declaran dependencias: reciben valores completos después de la validación. Las claves permitidas se cierran en JSON Schema, ya que los argument specs no cierran todas las variables globales.

El dispatcher ejecuta, en orden: preflight de solicitud; descarga sparse exclusiva de `.deploy/` con SHA o tag y token de solo lectura; lectura y validación de `golden-path.yaml` y el archivo nativo; extracción del mapa por familia y autorización de destinos; lock y registro; inclusión explícita de la familia; publicación, liberación y limpieza. `linux.yaml` contiene `common` y una sola sección con el nombre del adaptador. El inventario conserva destinos y listas de autorización para rutas, usuarios, comandos y healthchecks; la implementación se toma del archivo nativo. Los secretos se reciben resueltos externamente. La migración usa conexión por referencia y rollback manual; la API publica ruta, límite y autenticación.

## Roles implementados

Los siguientes fragmentos describen los roles implementados. Los atómicos devuelven facts internos `__gp_`; cada entrada alternativa requiere su propio argument spec. Los valores sensibles se pasan desde fuera. Las tareas de limpieza deben ser idempotentes y los fallos de auditoría o liberación requieren tratamiento y pruebas de implementación.

### strategy_gp_dispatcher
`roles/strategy_gp_dispatcher/meta/argument_specs.yml`
```yaml
---
argument_specs:
  main:
    short_description: Valida la solicitud y enruta al Golden Path
    options:
      gp_family:
        type: str
        required: true
        choices: [k8s, linux, api, database]
      gp_adapter:
        type: str
        required: false
      gp_project:
        type: str
        required: true
      gp_ref:
        type: str
        required: true
      gp_environment:
        type: str
        required: true
        choices: [dev]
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
# strategy_gp_dispatcher/vars/main.yml
strategy_gp_dispatcher_dispatch:
  k8s: strategy_gp_k8s
  linux: strategy_gp_linux
  api: strategy_gp_api
  database: strategy_gp_database
```
`roles/strategy_gp_dispatcher/tasks/main.yml`
```yaml
---
- name: Entrada | Validar credencial del registro sin exponerla
  ansible.builtin.set_fact:
    __gp_record_credential_valid: >-
      {{ gp_record_credentials is defined and gp_record_credentials is mapping
         and gp_record_credentials.access_key | default('') | string | length > 0
         and gp_record_credentials.secret_key | default('') | string | length > 0 }}
  no_log: true
  run_once: true

- name: Entrada | Exigir credencial del registro
  ansible.builtin.assert:
    that: __gp_record_credential_valid | bool
    fail_msg: Se requiere la credencial de registro con ambas llaves no vacías.
    quiet: true
  run_once: true

- name: Entrada | Exigir ID del job de AAP para el registro
  ansible.builtin.assert:
    that:
      - awx_job_id is defined
      - (awx_job_id | string) is match('^[A-Za-z0-9_-]{1,40}$')
    fail_msg: El registro requiere un ID de job de AAP válido.
    quiet: true
  run_once: true

- name: Entrada | Inicializar estado
  ansible.builtin.set_fact:
    __gp_dispatcher_status: failed
    __gp_dispatcher_locked: false
    __gp_source: {}
    __gp_dispatcher_credentials: "{{ gp_credentials }}"
    __gp_dispatcher_event:
      project: "{{ gp_project }}"
      family: "{{ gp_family }}"
      adapter: "{{ gp_adapter | default('', true) }}"
      environment: "{{ gp_environment }}"
      job_id: "{{ awx_job_id | default('') }}"
      job_user: "{{ awx_user_name | default('') }}"
      job_template: "{{ awx_job_template_name | default('') }}"
  no_log: true

- name: Entrada | Ejecución auditada
  block:
    - name: Entrada | Preflight de la solicitud
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: request
      vars:
        deploy_config_ops_request: >-
          {{ {'gp_family': gp_family, 'gp_project': gp_project, 'gp_ref': gp_ref,
              'gp_environment': gp_environment, 'gp_request_id': gp_request_id}
             | combine({'gp_adapter': gp_adapter} if gp_adapter | default('', true) else {}) }}
        deploy_config_ops_platform: "{{ gp_platform }}"

    - name: Entrada | Descargar solo .deploy/ con sparse checkout de SHA o tag y token de lectura
      ansible.builtin.include_role:
        name: deploy_source_ops
        tasks_from: fetch
      vars:
        deploy_source_ops_repository: "{{ __gp_request.repository }}"
        deploy_source_ops_ref: "{{ gp_ref }}"
        deploy_source_ops_path: .deploy
        deploy_source_ops_family: "{{ gp_family }}"
        deploy_source_ops_token: "{{ gp_credentials.git_token }}"
      run_once: true
      no_log: true

    - name: Entrada | Leer golden-path.yaml y archivo nativo, validar esquemas y extraer variables
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: load
      vars:
        deploy_config_ops_directory: "{{ __gp_source.directory }}"
        deploy_config_ops_family: "{{ gp_family }}"
        deploy_config_ops_adapter: "{{ gp_adapter | default(none, true) }}"
        deploy_config_ops_project: "{{ gp_project }}"
        deploy_config_ops_environment: "{{ gp_environment }}"
        deploy_config_ops_platform: "{{ gp_platform }}"
        deploy_config_ops_dispatch: "{{ strategy_gp_dispatcher_dispatch }}"
      run_once: true

    - name: Entrada | Exigir al menos un host Linux autorizado seleccionado
      ansible.builtin.assert:
        that:
          - __gp_targets.hosts | intersect(ansible_play_hosts_all) | length > 0
        quiet: true
      when: gp_family == 'linux'
      run_once: true

    - name: Entrada | Resolver clave del lock
      ansible.builtin.set_fact:
        __gp_dispatcher_lock_key: "{{ __gp_targets.database_lock_key if gp_family == 'database' else [gp_environment, gp_project, gp_family] | join('/') }}"

    - name: Entrada | Tomar lock con la clave resuelta
      ansible.builtin.include_role:
        name: lock_ops
        tasks_from: acquire
      vars:
        lock_ops_key: "{{ __gp_dispatcher_lock_key }}"
        lock_ops_owner: "{{ gp_request_id }}"
        lock_ops_backend: "{{ gp_platform.lock_backend }}"
      run_once: true

    - name: Entrada | Marcar lock adquirido
      ansible.builtin.set_fact:
        __gp_dispatcher_locked: "{{ __gp_lock_status == 'changed' }}"

    - name: Entrada | Comprobar que la ruta existe
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: check_role
      vars:
        deploy_config_ops_role: "{{ strategy_gp_dispatcher_dispatch[gp_family] }}"
      when: __gp_lock_status != 'duplicate_succeeded'

    - name: Entrada | Registrar inicio
      ansible.builtin.include_role:
        name: deploy_record_ops
        tasks_from: start
      vars:
        deploy_record_ops_request_id: "{{ gp_request_id }}"
        deploy_record_ops_commit: "{{ __gp_source.commit }}"
        deploy_record_ops_backend: "{{ gp_platform.record_backend }}"
        deploy_record_ops_credentials: "{{ gp_record_credentials }}"
        deploy_record_ops_event: "{{ __gp_dispatcher_event }}"
      run_once: true
      no_log: true

    - name: Entrada | Ejecutar familia k8s
      ansible.builtin.include_role:
        name: strategy_gp_k8s
        rolespec_validate: true
      run_once: true
      when: __gp_lock_status != 'duplicate_succeeded' and gp_family == 'k8s' and strategy_gp_dispatcher_dispatch[gp_family] == 'strategy_gp_k8s'
      vars:
        strategy_gp_k8s_context:
          request_id: "{{ gp_request_id }}"
          project: "{{ gp_project }}"
          environment: "{{ gp_environment }}"
          family: "{{ gp_family }}"
          commit: "{{ __gp_source.commit }}"
          directory: "{{ __gp_source.directory }}"
        strategy_gp_k8s_config: "{{ __gp_family_vars.strategy_gp_k8s_config }}"
        strategy_gp_k8s_resources: "{{ __gp_family_vars.strategy_gp_k8s_resources }}"
        strategy_gp_k8s_targets: "{{ __gp_family_vars.strategy_gp_k8s_targets }}"
        strategy_gp_k8s_credentials: "{{ __gp_dispatcher_credentials }}"
      no_log: true

    - name: Entrada | Ejecutar familia linux
      ansible.builtin.include_role:
        name: strategy_gp_linux
        rolespec_validate: true
      when:
        - __gp_lock_status != 'duplicate_succeeded'
        - gp_family == 'linux'
        - strategy_gp_dispatcher_dispatch[gp_family] == 'strategy_gp_linux'
        - inventory_hostname in __gp_targets.hosts
      vars:
        strategy_gp_linux_context:
          request_id: "{{ gp_request_id }}"
          project: "{{ gp_project }}"
          environment: "{{ gp_environment }}"
          family: "{{ gp_family }}"
          commit: "{{ __gp_source.commit }}"
          directory: "{{ __gp_source.directory }}"
        strategy_gp_linux_config: "{{ __gp_family_vars.strategy_gp_linux_config }}"
        strategy_gp_linux_targets: "{{ __gp_family_vars.strategy_gp_linux_targets }}"
        strategy_gp_linux_credentials: "{{ __gp_dispatcher_credentials }}"
        strategy_gp_linux_adapter: "{{ __gp_family_vars.strategy_gp_linux_adapter }}"
      no_log: true

    - name: Entrada | Ejecutar familia database
      ansible.builtin.include_role:
        name: strategy_gp_database
        rolespec_validate: true
      run_once: true
      when: __gp_lock_status != 'duplicate_succeeded' and gp_family == 'database' and strategy_gp_dispatcher_dispatch[gp_family] == 'strategy_gp_database'
      vars:
        strategy_gp_database_context:
          request_id: "{{ gp_request_id }}"
          project: "{{ gp_project }}"
          environment: "{{ gp_environment }}"
          family: "{{ gp_family }}"
          commit: "{{ __gp_source.commit }}"
          directory: "{{ __gp_source.directory }}"
          database_type: "{{ __gp_config.database_type }}"
        strategy_gp_database_config: "{{ __gp_family_vars.strategy_gp_database_config }}"
        strategy_gp_database_resources: "{{ __gp_family_vars.strategy_gp_database_resources }}"
        strategy_gp_database_targets: "{{ __gp_family_vars.strategy_gp_database_targets }}"
        strategy_gp_database_credentials: "{{ __gp_dispatcher_credentials }}"
        strategy_gp_database_adapter: "{{ __gp_family_vars.strategy_gp_database_adapter }}"
      no_log: true

    - name: Entrada | Ejecutar familia api
      ansible.builtin.include_role:
        name: strategy_gp_api
        rolespec_validate: true
      run_once: true
      when: __gp_lock_status != 'duplicate_succeeded' and gp_family == 'api' and strategy_gp_dispatcher_dispatch[gp_family] == 'strategy_gp_api'
      vars:
        strategy_gp_api_context:
          request_id: "{{ gp_request_id }}"
          project: "{{ gp_project }}"
          environment: "{{ gp_environment }}"
          family: "{{ gp_family }}"
          commit: "{{ __gp_source.commit }}"
          directory: "{{ __gp_source.directory }}"
        strategy_gp_api_config: "{{ __gp_family_vars.strategy_gp_api_config }}"
        strategy_gp_api_resources: "{{ __gp_family_vars.strategy_gp_api_resources }}"
        strategy_gp_api_targets: "{{ __gp_family_vars.strategy_gp_api_targets }}"
        strategy_gp_api_credentials: "{{ __gp_dispatcher_credentials }}"
      no_log: true

    - name: Entrada | Marcar éxito
      ansible.builtin.set_fact:
        __gp_dispatcher_status: succeeded
  rescue:
    - name: Entrada | Conservar el error
      ansible.builtin.set_fact:
        __gp_dispatcher_status: failed
        __gp_dispatcher_error: >-
          {{ 'duplicate_running: solicitud concurrente en ejecución'
             if 'duplicate_running' in (ansible_failed_result.stderr | default(''))
             else ansible_failed_task.name | default('desconocida') }}

    - name: Entrada | Propagar el error
      ansible.builtin.fail:
        msg: "Falló el Golden Path en: {{ __gp_dispatcher_error }}"
  always:
    - name: Entrada | Inicializar errores de cierre
      ansible.builtin.set_fact:
        __gp_dispatcher_cleanup_failed: false
    - name: Entrada | Publicar resultado de forma independiente
      block:
        - name: Entrada | Publicar resultado
          ansible.builtin.include_role:
            name: deploy_record_ops
            tasks_from: finish
          vars:
            deploy_record_ops_request_id: "{{ gp_request_id }}"
            deploy_record_ops_status: "{{ __gp_dispatcher_status }}"
            deploy_record_ops_backend: "{{ gp_platform.record_backend }}"
            deploy_record_ops_credentials: "{{ gp_record_credentials }}"
            deploy_record_ops_event: "{{ __gp_dispatcher_event }}"
          run_once: true
          no_log: true
      rescue:
        - name: Entrada | Registrar fallo de publicación
          ansible.builtin.set_fact:
            __gp_dispatcher_cleanup_failed: true
    - name: Entrada | Liberar lock de forma independiente
      block:
        - name: Entrada | Liberar lock propio
          ansible.builtin.include_role:
            name: lock_ops
            tasks_from: release
          vars:
            lock_ops_key: "{{ __gp_dispatcher_lock_key }}"
            lock_ops_owner: "{{ gp_request_id }}"
            lock_ops_backend: "{{ gp_platform.lock_backend }}"
            lock_ops_status: "{{ __gp_dispatcher_status }}"
          run_once: true
          when: __gp_dispatcher_locked | default(false)
      rescue:
        - name: Entrada | Registrar fallo de liberación
          ansible.builtin.set_fact:
            __gp_dispatcher_cleanup_failed: true
    - name: Entrada | Limpiar fuente de forma independiente
      block:
        - name: Entrada | Eliminar temporales
          ansible.builtin.include_role:
            name: deploy_source_ops
            tasks_from: cleanup
          run_once: true
      rescue:
        - name: Entrada | Registrar fallo de limpieza
          ansible.builtin.set_fact:
            __gp_dispatcher_cleanup_failed: true
    - name: Entrada | Informar errores de cierre
      ansible.builtin.fail:
        msg: Falló la publicación, liberación o limpieza del Golden Path
      when: __gp_dispatcher_cleanup_failed
```



`deploy_config_ops` con `tasks_from: request` publica `__gp_request` con el repositorio resuelto desde el catálogo y la referencia de credencial Git. `deploy_source_ops` publica `__gp_source` con directorio y commit; `deploy_config_ops` con `tasks_from: load` publica `__gp_index`, `__gp_config`, `__gp_targets` y `__gp_family_vars` tras validar índice, configuración y destinos autorizados. Para BD, `__gp_targets.database_lock_key` identifica la base destino de forma estable y autorizada. La plataforma relaciona la referencia Git con el token resuelto.

La dependencia se ejecuta antes de la validación del rol y comprueba por sí sola el inventario, sin resolver secretos.

```yaml
# strategy_gp_dispatcher/meta/main.yml
dependencies:
  - role: inventory_guard_ops
```

La entrada valida la solicitud, obtiene y valida la fuente, resuelve y adquiere el lock, comprueba la ruta, registra el inicio y despacha. Ante error conserva solo el nombre seguro de la fase; en `always` publica el resultado, libera el lock propio y limpia. El registro final debe tolerar un inicio incompleto; la implementación debe garantizar que un fallo en una tarea de `always` no impida las demás. Para BD la clave de lock debe ser la base destino, resuelta antes de adquirirlo.

### strategy_gp_linux
`strategy_gp_linux` declara en su argument spec `strategy_gp_linux_context`, `strategy_gp_linux_adapter`, `strategy_gp_linux_config`, `strategy_gp_linux_targets` y `strategy_gp_linux_credentials` como obligatorios; `strategy_gp_linux_credentials` lleva `no_log: true`, con `choices: [nodejs, python, websphere, weblogic]` para `strategy_gp_linux_adapter`.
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
      - strategy_gp_linux_adapter in strategy_gp_linux_dispatch
      - strategy_gp_linux_context.family == 'linux'
      - inventory_hostname in strategy_gp_linux_targets.hosts
    quiet: true

- name: Linux | Preparar parámetros internos
  ansible.builtin.set_fact:
    __gp_context: "{{ strategy_gp_linux_context }}"
    __gp_linux_config: >-
      {{ strategy_gp_linux_config[strategy_gp_linux_adapter] | combine({'artifact': strategy_gp_linux_config.common.artifact,
      'service': strategy_gp_linux_config.common.service,
      'runtime': strategy_gp_linux_config[strategy_gp_linux_adapter].runtime | combine({'port': strategy_gp_linux_config.common.ports.application})}) }}
    __gp_credentials: "{{ strategy_gp_linux_credentials }}"
  no_log: true

- name: Linux | Validar referencias de secretos autorizadas
  ansible.builtin.assert:
    that:
      - item.value in strategy_gp_linux_targets.authorized_secret_refs
      - item.value in strategy_gp_linux_credentials
    quiet: true
  loop: "{{ (__gp_linux_config.secret_refs | default({})) | dict2items }}"
  no_log: true

- name: Linux | Agregar valores de secretos resueltos al entorno
  ansible.builtin.set_fact:
    __gp_linux_config: >-
      {{ __gp_linux_config | combine({'env': (__gp_linux_config.env | default({}))
      | combine({item.key: strategy_gp_linux_credentials[item.value]})}) }}
  loop: "{{ (__gp_linux_config.secret_refs | default({})) | dict2items }}"
  no_log: true

- name: Linux | Desplegar en el host destino
  block:
    - name: Linux | Verificar existencia del adaptador
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: check_role
      vars:
        deploy_config_ops_role: "{{ strategy_gp_linux_dispatch[strategy_gp_linux_adapter] }}"

    - name: Linux | Verificar conectividad y prerrequisitos
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: preflight
      vars:
        artifact_ops_artifact: "{{ strategy_gp_linux_config.common.artifact }}"

    - name: Linux | Guardar versión actual
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: snapshot
      vars:
        artifact_ops_target: "{{ strategy_gp_linux_targets.linux_adapter_targets[strategy_gp_linux_adapter] }}"
        artifact_ops_app: "{{ strategy_gp_linux_config.common.service.name }}"

    - name: Linux | Ejecutar adaptador
      ansible.builtin.include_role:
        name: "{{ strategy_gp_linux_dispatch[strategy_gp_linux_adapter] }}"
        rolespec_validate: true
      vars:
        gp_context: "{{ __gp_context }}"
        linux_config: "{{ __gp_linux_config }}"
        linux_target: "{{ strategy_gp_linux_targets.linux_adapter_targets[strategy_gp_linux_adapter] }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true

    - name: Linux | Comprobar salud
      ansible.builtin.include_role:
        name: healthcheck_ops
      vars:
        healthcheck_ops_url: "{{ strategy_gp_linux_config.common.healthcheck.url }}"
        healthcheck_ops_status_codes: "{{ strategy_gp_linux_config.common.healthcheck.status_codes }}"
        healthcheck_ops_timeout: "{{ strategy_gp_linux_config.common.healthcheck.timeout }}"
  rescue:
    - name: Linux | Restaurar versión anterior mediante el mismo adaptador
      ansible.builtin.include_role:
        name: "{{ strategy_gp_linux_dispatch[strategy_gp_linux_adapter] }}"
        tasks_from: rollback
        rolespec_validate: true
      when: __gp_snapshot is defined and (__gp_snapshot.exists | default(false))
      vars:
        gp_context: "{{ __gp_context }}"
        linux_config: "{{ __gp_linux_config }}"
        linux_target: "{{ strategy_gp_linux_targets.linux_adapter_targets[strategy_gp_linux_adapter] }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true

    - name: Linux | Terminar con error
      ansible.builtin.fail:
        msg: "Falló el despliegue Linux de {{ strategy_gp_linux_context.project }}"
  always:
    - name: Linux | Limpiar archivos temporales del host
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: cleanup
      vars:
        artifact_ops_request_id: "{{ strategy_gp_linux_context.request_id }}"
```



La familia valida adaptador y destino antes de operar, verifica prerrequisitos, toma snapshot, ejecuta y comprueba salud. Su `rescue` llama al mismo adaptador para rollback si hay snapshot y `always` limpia temporales. `gp_credentials` es obligatorio y sensible en sus argument specs.

### linux_adapter_weblogic
`roles/linux_adapter_weblogic/tasks/main.yml`
```yaml
---
# Convención: familia_adapter_tecnologia, validada por el checker
- name: WebLogic | Validar artefacto y destino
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
      vars:
        artifact_ops_artifact: "{{ linux_config.artifact }}"
        artifact_ops_request_id: "{{ gp_context.request_id }}"
        artifact_ops_signing_key: "{{ linux_target.signing_key }}"

    - name: WebLogic | Desplegar aplicación
      ansible.builtin.include_role:
        name: weblogic_ops
        tasks_from: deploy
      vars:
        weblogic_ops_environment: "{{ linux_config.env | default({}) }}"
        weblogic_ops_user: "{{ linux_config.service.user }}"
        weblogic_ops_port: "{{ linux_config.runtime.port }}"
        weblogic_ops_command: "{{ linux_target.command }}"
        weblogic_ops_name: "{{ linux_config.service.name }}"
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
El adaptador devuelve el fallo a la familia, que es la única que ejecuta el rollback mediante `linux_adapter_weblogic/tasks/rollback.yml`. Para WebSphere o WebLogic, la familia conserva una copia de la ruta autorizada y entrega su ubicación al comando de rollback.
`roles/linux_adapter_weblogic/meta/argument_specs.yml`
```yaml
---
# Convención: familia_adapter_tecnologia, validada por el checker
argument_specs:
  main:
    short_description: Despliega un EAR o WAR en WebLogic
    options:
      gp_context:
        type: dict
        required: true
      linux_config: {type: dict, required: true}
      gp_credentials: {type: dict, required: true, no_log: true}
      linux_target: {type: dict, required: true}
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
# Convención: familia_adapter_tecnologia, validada por el checker
- name: WebLogic | Restaurar snapshot
  ansible.builtin.include_role:
    name: weblogic_ops
    tasks_from: rollback
  vars:
    weblogic_ops_environment: "{{ linux_config.env | default({}) }}"
    weblogic_ops_user: "{{ linux_config.service.user }}"
    weblogic_ops_port: "{{ linux_config.runtime.port }}"
    weblogic_ops_command: "{{ linux_target.command }}"
    weblogic_ops_name: "{{ linux_config.service.name }}"
    weblogic_ops_snapshot: "{{ __gp_snapshot.path }}"
    weblogic_ops_admin_url: "{{ linux_target.admin_url }}"
    weblogic_ops_username: "{{ gp_credentials.weblogic_username }}"
    weblogic_ops_password: "{{ gp_credentials.weblogic_password }}"
  no_log: true
```

### strategy_gp_database

Implementación de la familia:
```yaml
---
- name: Base de datos | Preparar contexto
  ansible.builtin.set_fact:
    __gp_context: "{{ strategy_gp_database_context }}"
    __gp_credentials: "{{ strategy_gp_database_credentials }}"
  no_log: true
  run_once: true

- name: Base de datos | Validar grupo y motor
  ansible.builtin.assert:
    that:
      - strategy_gp_database_context.family == 'database'
      - strategy_gp_database_config.database_type in strategy_gp_database_dispatch
      - strategy_gp_database_context.database_type == strategy_gp_database_config.database_type
      - strategy_gp_database_adapter == strategy_gp_database_config.engine
      - strategy_gp_database_config.rollback_policy == 'manual'
    quiet: true
  run_once: true

- name: Base de datos | Validar motor del grupo
  ansible.builtin.assert:
    that:
      - strategy_gp_database_adapter in strategy_gp_database_dispatch[strategy_gp_database_config.database_type]
    quiet: true
  run_once: true

- name: Base de datos | Ejecutar migración
  run_once: true
  block:
    - name: Base de datos | Verificar adaptador
      ansible.builtin.include_role:
        name: deploy_config_ops
        tasks_from: check_role
      vars:
        deploy_config_ops_role: "{{ strategy_gp_database_dispatch[strategy_gp_database_config.database_type][strategy_gp_database_adapter] }}"
    - name: Base de datos | Migrar una vez
      ansible.builtin.include_role:
        name: "{{ strategy_gp_database_dispatch[strategy_gp_database_config.database_type][strategy_gp_database_adapter] }}"
        rolespec_validate: true
      vars:
        gp_context: "{{ __gp_context }}"
        database_config: "{{ strategy_gp_database_config | combine({'migration': strategy_gp_database_resources.migration}) }}"
        database_target: "{{ strategy_gp_database_targets.database_targets[strategy_gp_database_config.target_ref] }}"
        gp_credentials: "{{ __gp_credentials }}"
      no_log: true
  rescue:
    - name: Base de datos | Detener para corrección aprobada
      ansible.builtin.fail:
        msg: Falló la migración; requiere revisión sin rollback automático
  always:
    - name: Base de datos | Limpiar temporales
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: cleanup
      vars:
        artifact_ops_request_id: "{{ strategy_gp_database_context.request_id }}"
```

El grupo y motor deben concordar antes del despacho; `run_once` evita migrar una vez por host. El destino y las credenciales proceden de la plataforma externa.

## Roles y adaptadores por familia

| Familia | Roles, adaptadores y alcance |
| --- | --- |
| Kubernetes | Sin adaptador; `k8s_ops` usa Helm internamente con chart y valores nativos. |
| Linux | `linux_adapter_nodejs` (tgz, systemd o PM2), `linux_adapter_python` (wheel), `linux_adapter_websphere` y `linux_adapter_weblogic`. WebSphere y WebLogic son licenciados; Open Liberty y WildFly son alternativas open source que necesitarían adaptadores propios. EAR, WAR y JAR son formatos, no adaptadores. |
| API | Sin adaptador; `api_gateway_ops` gestiona la definición OpenAPI, rutas y políticas en el gateway. |
| Base de datos | `database_adapter_oracle`, `database_adapter_postgresql`, `database_adapter_teradata` y `database_adapter_mongodb`. Oracle y Teradata son licenciados; Teradata es un almacén analítico. |

Ejemplos resumidos de configuración por familia:

```yaml
# Kubernetes
replicaCount: 3
image:
  repository: registry.example.com/apps/orders
  digest: sha256:3333333333333333333333333333333333333333333333333333333333333333
service:
  port: 8080
secretRefs:
  DATABASE_URL: orders/database
```
```yaml
# Linux
common:
  artifact:
    type: tgz
    ref: oci://registry.example.com/apps/orders@sha256:1111111111111111111111111111111111111111111111111111111111111111
    digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
  target_ref: orders-nodejs
  service:
    name: orders
    user: appsvc
  ports:
    application: 8080
  healthcheck:
    url: https://nodejs-dev.example.com/health
    status_codes:
    - 200
    timeout: 30
  paths:
    deploy: /opt/orders/nodejs
nodejs:
  runtime:
    process_manager: pm2
    entrypoint: server.js
  env:
    NODE_ENV: production
  secret_refs:
    DATABASE_URL: orders/database
```
```yaml
# API
api:
  definition: openapi.yaml
  route: /orders
  policy: standard
  rate_limit: 100
  authentication: jwt
target_ref: gateway-dev
healthcheck:
  url: https://gateway-dev.example.com/health
  status_codes:
  - 200
  timeout: 30
```
```yaml
# Base de datos
database_type: relational
engine: postgresql
migration:
  tool: flyway
  scripts:
  - migrations/V1__create_orders.sql
target_ref: orders-primary
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

Los scripts de migración son versionados (`V<versión>__<descripción>.sql`) y se ejecutan con Flyway Community; Teradata usa BTEQ.

La familia API solo publica en el gateway; el backend se despliega con K8s o Linux. La IDP encadena primero el despliegue del backend, después su prueba de salud y finalmente la publicación de la API. La familia Linux realiza preflight, guarda una versión anterior y, ante fallo, solicita rollback al mismo adaptador; limpia temporales en `always`. Por ejemplo, el adaptador WebLogic valida EAR/WAR y destino, recibe una credencial ya resuelta, verifica firma y digest, llama a `weblogic_ops` y propaga el fallo; la familia decide la recuperación.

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

La herramienta está decidida y su ejecutable de referencia es `db_migrate.py` (rol `db_migration_ops`):

| Motor | Herramienta | Alcance y condición |
| --- | --- | --- |
| Oracle, PostgreSQL | Flyway Community | Apache 2.0. Ejecuta scripts SQL versionados `V<versión>__<descripción>.sql`, valida checksums y no usa `clean` ni migraciones fuera de orden. |
| MongoDB | Flyway Community | Apache 2.0. Ejecuta scripts JavaScript versionados `V<versión>__<descripción>.js`. MongoDB Server usa SSPL; es una licencia del motor, no de la herramienta. |
| Teradata | BTEQ nativo | BTEQ ejecuta el SQL y no mantiene historial: el migrador crea una tabla propia con versión, checksum SHA-256, estado y fecha, rechaza checksums modificados y registra la versión como pendiente antes de ejecutar y la marca aplicada solo si su script terminó sin error; una versión pendiente interrumpida exige revisión manual. |
| Liquibase 5 | Rechazado | Su licencia FSL-1.1-ALv2 no es una licencia aprobada por OSI. |

Los drivers y clientes administrativos (`flyway`, `bteq`) requieren revisión de licencia antes de incluirlos en el EE; la integración con cada motor real debe validarse en el entorno.

## Credenciales resueltas fuera del Golden Path

Un plano externo resuelve usuarios, contraseñas y tokens antes de la ejecución y entrega valores listos para usar. Golden Path no consulta gestores de secretos ni ejecuta su ciclo de vida. `.deploy/` contiene únicamente referencias autorizadas, nunca valores; la correspondencia entre referencia, destino y valor la controla la plataforma. El token Git también llega resuelto con alcance de solo lectura.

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

El job template usa el inventario dev fijo. La guardia rechaza cualquier otro ambiente antes de conectar. Los entornos staging y prod se agregarán después; el esquema conserva para prod la regla futura de SHA de 40 caracteres hexadecimales.

La v2 usa un job template y un entorno de ejecución de plataforma para las cuatro familias. La imagen se fija por digest en el navegador y en el container group, y su firma se verifica con cosign (`tools/verify_ee_signature.py`) antes de aplicar la configuración o iniciar el navegador.

## Concurrencia y locks

El JT permite concurrencia. El backend compartido `k8s_lease` coordina ejecuciones y renueva el lease; `file_lease` es solo para laboratorio y no renueva. Database usa una clave de destino configurada y las otras familias usan entorno/proyecto/familia. Un lock ocupado espera hasta 300 segundos y reintenta cada 5 segundos. Consulta [concurrencia](concurrencia.md) para límites, capacidad y slicing.

## Auditoría y registro de despliegue

El objetivo es registrar también el actor autenticado por la IDP, los digests del artefacto y del EE, tiempos y rollback; esos campos y la captura de cancelaciones todavía no están implementados. Actualmente `deploy_record_ops` envía inicio y fin con solicitud, proyecto, familia, adaptador, ambiente, commit, ID, usuario y plantilla del job AAP y hora. Solicita crear objetos `<prefijo>/<ID de solicitud>/<ID del job>/0001-started.json` y `0002-result.json` con `If-None-Match`; la inmutabilidad depende del almacenamiento. `set_stats` publica el resultado a la IDP.

Los datos se seleccionan mediante una lista permitida, sin serializar variables completas, referencias sensibles ni mensajes de módulos que puedan contener credenciales. Registrar fases fallidas y resultado de recuperación sin copiar el error bruto. El actor debe proceder de identidad autenticada y no de texto elegido por quien solicita. La reconciliación identifica jobs interrumpidos y conserva su trazabilidad.

## Riesgos

| Riesgo | Tratamiento propuesto |
| --- | --- |
| Ref o artefacto mutable | Registrar SHA y digest; exigir SHA en producción y verificar firma. |
| Configuración hostil o credencial expuesta | Esquemas cerrados, rutas acotadas, referencias autorizadas y mínimo privilegio. |
| Rollback incompleto | Probar recuperación por adaptador; no revertir automáticamente cambios destructivos de BD. |
| Cancelación o lock vencido | Lease y reconciliación de registros; comprobar propiedad antes de liberar. |
| Dependencias y licencias | Revisar versiones, drivers y derechos de WebSphere, WebLogic, Oracle y Teradata antes de distribuirlos. |

## Decisiones tomadas

- **Credenciales:** los tipos personalizados del job template entregan credenciales con mínimo privilegio. Un playbook externo de secretos se reserva para un ciclo de vida independiente.
- **Migraciones:** se eligió Flyway Community para Oracle, PostgreSQL y MongoDB; Teradata usa BTEQ con tabla propia de versión y checksum. Liquibase 5 se rechaza porque FSL no es una licencia open source aprobada por OSI. Implementado: esquemas, ejemplos, adaptadores y el migrador de referencia `db_migrate.py`, con pruebas que usan ejecutables falsos; falta validar la integración con cada motor real.
- **Locks:** `k8s_lease` es el backend compartido y el del inventario dev, con el namespace `golden-path-locks`, TTL de 300 segundos y los permisos mínimos de `rbac/lock.yml`; `file_lease` queda solo para laboratorio sin clúster. Implementado y probado con una API en memoria; falta validar contra un clúster real.
- **Registro:** registro central append-only en almacenamiento compatible con S3, alimentado por los eventos de inicio y fin del job de AAP. Implementado: `record_event.py` crea un objeto por evento con `If-None-Match` y firma SigV4, con pruebas contra un servidor local; la inmutabilidad (denegar borrado, bloqueo de objetos) y la integración con el almacenamiento real se validan en el entorno. `set_stats` solo publica el resultado a la IDP.
- **Firmas:** `artifact_ops` verifica los artefactos antes de descargarlos. `tools/verify_ee_signature.py` permite verificar por digest la imagen de ejemplo, pero su uso es manual: AAP y el navegador pueden ejecutarse sin él. Faltan la verificación del EE configurado en AAP, una política de admisión obligatoria y pruebas contra el registro y la clave reales.
- **Adaptadores:** solo las familias Linux y base de datos usan nombres `familia_adapter_tecnologia`, en minúsculas, con segmentos alfanuméricos separados por guiones bajos. El checker valida nombres y tablas de despacho.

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
- [Surveys de AAP](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.4/html/automation_controller_user_guide/controller-job-templates), [variables de job templates](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.4/html/automation_controller_user_guide/controller-job-templates) y [tipos de credencial personalizados](https://docs.ansible.com/projects/awx/en/24.6.1/userguide/credential_types.html).
