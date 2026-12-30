# Golden Path v2 para principiantes: el nivel playbook

[Golden Path v2](index.md) · [Inicio](../../../index.html) · [Versión HTML](guia-principiantes.html)

Esta guía explica cómo se escribe y se corre un despliegue con el Golden Path v2 **a nivel de playbook**: los archivos de `ansible-platform-v2/`, uno por uno. Usa frases cortas, una analogía por idea y ejemplos tomados del repositorio. Los datos son ficticios.

> **Fuera de esta guía:** los job templates, Ansible Automation Platform (AAP) y el Execution Environment existen y se describen en el [diseño v2](index.md) y en [`aap/README.md`](../../../ansible-platform-v2/aap/README.md).

Cada afirmación se comprobó contra el código el 2026-12-30, con `ansible-core 2.22.1` (la versión fijada en `requirements-dev.txt`) y Helm 3.17.3. Las salidas que se muestran son reales. Lo que no está implementado, o no funciona hoy, se marca como **pendiente**.

## Estado verificado: léelo primero

Al ejecutar el ejemplo `k8s` de punta a punta aparecen tres problemas. Están descritos en el lugar donde ocurren.

| # | Problema | Dónde se explica |
| --- | --- | --- |
| 1 | Sin `gp_adapter` (familias `k8s` y `api`), la primera validación falla: `Object of type '_OmitType' is not JSON serializable`. | Sección 6 |
| 2 | El modo `--check` falla en la validación de la solicitud. | Sección 6 |
| 3 | `helm lint` y `helm template` rechazan `values.schema.json`: `pattern must be a valid regex`. | Sección 8 |

Mientras no se corrijan, ninguna ejecución `k8s` termina en éxito. Para mostrar salidas reales, las secciones 5 a 7 usan una copia del repositorio con el problema 1 corregido (una línea quitada). Lo que no se pudo probar (un clúster real, OpenShift) lo dice el texto.

## El mapa: tres capas

```mermaid
flowchart TD
  P[Capa 3: playbook golden-path.yml] --> D[Capa 2: strategy_gp_dispatcher]
  D --> S[Capa 2: strategy_gp_k8s]
  S --> O1[Capa 1: credentials_ops]
  S --> O2[Capa 1: k8s_ops]
  S --> O3[Capa 1: artifact_ops]
```

| Capa | Qué contiene | Analogía |
| --- | --- | --- |
| 3 | El playbook: la puerta de entrada. | El mostrador. |
| 2 | Estrategias (`strategy_gp_*`) y adaptadores (`*_adapter_*`). Deciden el orden y la recuperación. | El jefe de cocina. |
| 1 | Roles atómicos (`*_ops`). Hacen una sola cosa. | Las herramientas: cuchillo, olla, horno. |

Un adaptador existe solo para Linux y base de datos (`linux_adapter_python`, `database_adapter_oracle`...). Kubernetes y API llaman directo a los roles `*_ops`. Lo dice `roles/README.md` y lo exige el checker `tools/check_playbook_layers.py` (`ADAPTER_FAMILIES = {linux, database}`).

## 1. El playbook delgado

Este es el archivo completo:

```yaml
# playbooks/golden-path.yml
---
- name: Golden Path
  hosts: localhost,all
  gather_facts: false
  roles:
    - strategy_gp_dispatcher
```

Qué tiene y por qué:

- **Un play y un rol.** El rol es `strategy_gp_dispatcher`. Desde ahí se llega a la estrategia de cada familia.
- **Cero lógica.** No hay `vars`, `tasks`, `when` ni `pre_tasks`. El checker lo exige: un play solo puede tener `name`, `hosts`, `gather_facts` y `roles`, y el rol debe empezar por `strategy_`. Si agregas otra directiva, CI falla con `play contains extra directives`.
- **`gather_facts: false`.** No recoge datos de los hosts; no los necesita.
- **`hosts: localhost,all`.** El control corre en `localhost`. Los hosts del inventario se usan en la familia Linux. La guardia de inventario exige al menos un host distinto de `localhost` (`groups['all'] | difference(['localhost']) | length > 0`).

**Analogía:** el mostrador solo recibe el pedido y lo pasa a la cocina. Si el mostrador cocinara, cada cambio tocaría el mostrador y habría que revisarlo todo otra vez.

Antes de la primera tarea, `strategy_gp_dispatcher/meta/main.yml` declara una dependencia: `inventory_guard_ops`. Comprueba que `gp_environment` y el inventario son `dev`.

## 2. El rol estratégico: `strategy_gp_k8s`

La estrategia es el guion del despliegue. Tiene cuatro partes: preflight, block, rescue y always.

```mermaid
flowchart TD
  A[Preflight: validar familia y preparar datos] --> B[block: validar credencial y desplegar]
  B -->|éxito| E[always: limpiar temporales]
  B -->|falla| R[rescue: intentar rollback y terminar con error]
  R --> E
```

```yaml
# roles/strategy_gp_k8s/tasks/main.yml (resumen; las líneas con "..." se omitieron)
# 1) Preflight
- name: Kubernetes | Validar familia
  ansible.builtin.assert:
    that:
      - strategy_gp_k8s_context.family == 'k8s'
- name: Kubernetes | Preparar parámetros internos
  ansible.builtin.set_fact:
    __gp_context: "{{ strategy_gp_k8s_context }}"
    __gp_credentials: "{{ strategy_gp_k8s_credentials }}"
  no_log: true

- name: Kubernetes | Ejecutar despliegue
  block:                              # 2) Camino normal
    - name: Helm | Validar credencial autorizada
      ansible.builtin.include_role:
        name: credentials_ops
        tasks_from: validate
    - name: Helm | Desplegar chart
      ansible.builtin.include_role:
        name: k8s_ops
        tasks_from: deploy
  rescue:                             # 3) Si algo falló
    - name: Helm | Restaurar revisión
      ansible.builtin.include_role:
        name: k8s_ops
        tasks_from: rollback
      when: __gp_snapshot is defined and (__gp_snapshot.exists | default(false))
    - name: Kubernetes | Terminar con error
      ansible.builtin.fail:
        msg: Falló el despliegue de Kubernetes
  always:                             # 4) Pase lo que pase
    - name: Kubernetes | Limpiar temporales
      ansible.builtin.include_role:
        name: artifact_ops
        tasks_from: cleanup
```

Parte por parte:

1. **Preflight.** Antes de hacer nada, comprueba que todo está en orden. Aquí valida que la familia sea `k8s` y copia las entradas a variables internas (`__gp_*`). Además, el dispatcher incluye este rol con `rolespec_validate: true`: Ansible valida las entradas contra `meta/argument_specs.yml` antes de la primera tarea (sección 4).
2. **`block`.** El camino feliz. Primero `credentials_ops` comprueba que la credencial del destino está autorizada y resuelta. Después `k8s_ops` despliega el chart con Helm.
3. **`rescue`.** Corre solo si algo del `block` falló. Intenta restaurar la revisión anterior y termina con `fail`, para que el job quede en error.
4. **`always`.** Corre siempre, con éxito o con error. Borra `/tmp/gp-artifact-<request_id>`.

La estrategia **no instala nada ella misma**. Decide el orden y llama a roles atómicos con `include_role`. Las variables `k8s_ops_*` se pasan con `vars:` en cada llamada.

Las tareas con secretos llevan `no_log: true`. El checker falla si una tarea nombra `gp_credentials`, `token`, `secret`, `password` o `kubeconfig` sin `no_log`.

**Analogía:** el `block` es ir al trabajo en coche; el `rescue`, el plan B si se pincha una rueda; el `always`, cerrar la puerta al salir, llegues o no.

> **Pendiente:** el rollback de k8s no puede ejecutarse hoy. Necesita `__gp_snapshot.revision`, y ninguna tarea de k8s la guarda. Solo `artifact_ops/tasks/snapshot.yml` define `__gp_snapshot`, y solo lo llama `strategy_gp_linux`. En la salida real de la sección 7, `Helm | Restaurar revisión` aparece como `skipping`.

Las estrategias de Linux y base de datos tienen la misma forma, con un paso más: leen el adaptador elegido y lo ejecutan con `include_role`. Mira `roles/strategy_gp_linux/tasks/main.yml` para compararlas.

## 3. Un rol atómico por dentro: `k8s_ops`

```text
roles/k8s_ops/
├── README.md
├── meta/argument_specs.yml    # contrato: qué variables pide
└── tasks/
    ├── deploy.yml             # instala o actualiza un chart
    └── rollback.yml           # vuelve a una revisión
```

Cada archivo de `tasks/` es **un punto de entrada**. Se llama con `tasks_from: deploy` o `tasks_from: rollback`. `deploy.yml` completo:

```yaml
# roles/k8s_ops/tasks/deploy.yml
---
- name: Desplegar chart con values nativo
  kubernetes.core.helm:
    name: "{{ k8s_ops_release }}"
    chart_ref: "{{ k8s_ops_chart }}"
    release_namespace: "{{ k8s_ops_namespace }}"
    values_files:
    - "{{ k8s_ops_values_file }}"
    kubeconfig: "{{ k8s_ops_kubeconfig }}"
    state: present
    wait: true
  no_log: true
```

Y su contrato:

```yaml
# roles/k8s_ops/meta/argument_specs.yml (solo deploy)
argument_specs:
  deploy:
    short_description: Despliega un chart Helm
    options:
      k8s_ops_release: {type: str, required: true}
      k8s_ops_chart: {type: str, required: true}
      k8s_ops_namespace: {type: str, required: true}
      k8s_ops_values_file: {type: path, required: true}
      k8s_ops_kubeconfig: {type: path, required: true, no_log: true}
```

Reglas de un rol atómico, todas comprobadas por `tools/check_playbook_layers.py`:

- **Hace una cosa.** Aquí: una llamada a `kubernetes.core.helm`.
- **No tiene `rescue`.** Si falla, falla. Quien decide qué hacer es la estrategia (`rescue forbidden in ops`).
- **Sus variables llevan el nombre del rol como prefijo** (`k8s_ops_*`). Así nunca chocan con las de otro rol.
- **Todo es `required: true`** en `argument_specs.yml`. Los datos sensibles llevan `no_log: true`.
- **Trae `README.md` y `meta/argument_specs.yml`.** Sin ellos CI falla (`missing README.md`).

**Analogía:** un destornillador no decide qué mueble armar. Solo gira el tornillo.

## 4. Cómo entran las variables

Hay tres orígenes. Cada uno tiene dueño:

| Origen | Quién lo escribe | Contiene | Archivo de ejemplo |
| --- | --- | --- | --- |
| Archivo externo `-e @vars.yml` | Quien lanza el despliegue | La solicitud (`gp_family`, `gp_project`, `gp_ref`, `gp_request_id`) y las credenciales (`gp_credentials`). | `vars.yml` (el ejemplo está más abajo) |
| Inventario | El equipo de plataforma | `gp_environment` y `gp_platform`: repositorios, destinos, backend de lock. | `inventories/dev/group_vars/all.yml` |
| `.deploy/` del proyecto | El equipo de la app | `golden-path.yaml` y `values.yaml`. | `examples/deployments/k8s/.deploy/` |

El archivo externo de la solicitud:

```yaml
# vars.yml (ficticio)
gp_family: k8s
gp_project: orders
gp_ref: 5d16fc73ee617745d4ecf16ba78ed74cc7ce7696   # SHA de 40 caracteres o refs/tags/<tag>
gp_environment: dev
gp_request_id: 11111111-1111-4111-8111-111111111111   # un UUID nuevo por ejecución
gp_credentials:
  git_token: token-ficticio
  orders/k8s: /ruta/al/kubeconfig
```

> `gp_environment` también aparece en `inventories/dev/group_vars/all.yml`. Un `-e` pesa más que el inventario y ambos deben valer `dev`, o la guardia falla.

### Por qué `required: true` y no `defaults`

El dispatcher declara su contrato así:

```yaml
# roles/strategy_gp_dispatcher/meta/argument_specs.yml (resumen)
argument_specs:
  main:
    options:
      gp_family:     {type: str, required: true, choices: [k8s, linux, api, database]}
      gp_project:    {type: str, required: true}
      gp_ref:        {type: str, required: true}
      gp_environment: {type: str, required: true, choices: [dev]}
      gp_request_id: {type: str, required: true}
      gp_platform:   {type: dict, required: true}
      gp_credentials: {type: dict, required: true, no_log: true}
      gp_adapter:    {type: str, required: false}   # solo Linux y base de datos
```

Un valor por defecto esconde un olvido. Si falta `gp_ref` y el rol pone uno por su cuenta, despliegas algo que nadie pidió. Con `required: true`, falta el dato y el job se detiene antes de tocar nada. Salida real al quitar `gp_ref` de `vars.yml`:

```text
TASK [strategy_gp_dispatcher : Validating arguments against arg spec 'main' - Valida la solicitud y enruta al Golden Path] ***
[ERROR]: Task failed: Action failed: Validation of arguments failed:
missing required arguments: gp_ref
```

CI lo impone. El checker rechaza:

- una opción de `argument_specs.yml` sin `required: true` o con `default` (`must be required and have no default`). La única excepción es `gp_adapter` en el dispatcher;
- cualquier `defaults/main.yml` con contenido (`operational defaults forbidden`). Hoy ningún rol tiene carpeta `defaults/`;
- cualquier variable en `vars/` que no sea una tabla de despacho cerrada o una constante interna declarada. La única constante son los tiempos de espera del lock (`lock_ops_wait_timeout: 300` y `lock_ops_retry_interval: 5`).

**Analogía:** un formulario con casillas obligatorias. Si dejas una en blanco, no se envía. No hay una casilla "rellenada por defecto".

## 5. El dispatcher: qué decide

`strategy_gp_dispatcher` es el primer rol del playbook. No despliega nada. **Decide si puede avanzar y hacia dónde.** En orden:

| # | Decisión | Rol que la ejecuta |
| --- | --- | --- |
| 1 | ¿La solicitud es válida y el proyecto existe en la plataforma? | `deploy_config_ops` (`request`) |
| 2 | Descargar solo `.deploy/` en el commit exacto. | `deploy_source_ops` (`fetch`) |
| 3 | ¿Los archivos del proyecto cumplen los esquemas y el destino está autorizado? | `deploy_config_ops` (`load`) |
| 4 | ¿Qué clave de lock corresponde? | el propio dispatcher |
| 5 | Tomar el lock. | `lock_ops` (`acquire`) |
| 6 | ¿Existe el rol de la familia? | `deploy_config_ops` (`check_role`) |
| 7 | Registrar inicio y ejecutar la estrategia de la familia. | `deploy_record_ops`, `strategy_gp_<familia>` |
| 8 | Cerrar: publicar resultado, soltar el lock, limpiar. | en el `always` |

La elección de la familia sale de una tabla cerrada:

```yaml
# roles/strategy_gp_dispatcher/vars/main.yml
strategy_gp_dispatcher_dispatch:
  k8s: strategy_gp_k8s
  linux: strategy_gp_linux
  api: strategy_gp_api
  database: strategy_gp_database
```

El checker exige que cada valor sea un rol que exista, que empiece por `strategy_gp_` y que coincida con su clave.

### Un ejemplo: entrada y salida

**Entrada** (la solicitud de la sección 4, con `gp_family: k8s` y `gp_project: orders`, más `inventories/dev/group_vars/all.yml` y los dos archivos de `.deploy/`).

**Salida** de la decisión 3 (`load.py`, resumida; es el resultado real de correrlo con esa entrada):

```json
{
  "index":  {"kind": "GoldenPathDeployment", "metadata": {"name": "orders"}, "spec": {"family": "k8s"}},
  "targets": {"namespace": "orders-dev", "credential_ref": "orders/k8s", "authorized_refs": ["orders/k8s"]},
  "family_vars": {
    "strategy_gp_k8s_config":  {"replicaCount": 3, "image": {"repository": "registry.example.com/apps/orders", "digest": "sha256:3333…"}, "service": {"port": 8080}, "secretRefs": {"DATABASE_URL": "orders/database"}},
    "strategy_gp_k8s_targets": {"namespace": "orders-dev", "credential_ref": "orders/k8s", "authorized_refs": ["orders/k8s"]},
    "strategy_gp_k8s_resources": {"chart": "<ruta>/charts/k8s-app", "values_file": "<ruta>/.deploy/values.yaml"}
  }
}
```

Y las decisiones 4 y 6: clave de lock `dev/orders/k8s`; rol elegido `strategy_gp_k8s`. Esas variables `strategy_gp_k8s_*` son exactamente las que la estrategia declara `required: true`. Ahí se cierra el círculo: el dispatcher las arma y la estrategia las exige.

Los datos de `values.yaml` se pasan sin cambios al chart; el destino (`orders-dev`, `orders/k8s`) lo pone la plataforma, no el proyecto.

**Una entrada rechazada.** Con `gp_ref: main` (una rama), la validación de la solicitud falla porque solo se aceptan SHA de 40 caracteres o `refs/tags/<tag>`:

```text
jsonschema.exceptions.ValidationError: 'main' does not match
'^(?:[0-9a-fA-F]{40}|refs/tags/[A-Za-z0-9][A-Za-z0-9._/-]*)(?![\\s\\S])'
On instance['gp_ref']: 'main'
```

Con `gp_ref: refs/tags/v1.0.0` la misma validación devuelve el proyecto: `{"repository": "https://git.example.com/projects/orders.git", "git_secret_ref": "orders/git"}`.

Reglas de seguridad al leer `.deploy/` (`deploy_config_ops/files/load.py` y `deploy_source_ops/tasks/fetch.yml`): sin plantillas `{{ }}` ni `{% %}`, sin enlaces simbólicos, sin variables `ansible_*`, `become`, `connection`, `remote_user` y sin rutas fuera de `.deploy/`.

**Analogía:** el dispatcher es el recepcionista de un hospital. Comprueba tus papeles, te pone en la cola y te lleva al consultorio correcto. Él no te opera.

## 6. Correrlo en local, paso a paso

El comando base:

```bash
cd ansible-platform-v2
ansible-playbook -i inventario -e @vars.yml playbooks/golden-path.yml
```

### Qué necesitas

- `ansible-core` 2.22.1 y las colecciones de `requirements.yml` (`ansible-galaxy collection install -r requirements.yml`).
- `python3` con `jsonschema` y `PyYAML`, `git` y `helm`.
- Un repositorio de proyecto con `.deploy/golden-path.yaml` y `.deploy/values.yaml`, y su SHA.

### Paso 1. Un inventario de laboratorio

El inventario `dev` apunta por SSH a un host de ejemplo (`linux-dev.example.com`). Para el laboratorio, cópialo y pon ese host en modo local. El nombre `linux-01` se queda; la guardia lo necesita.

```bash
cp -r inventories/dev /tmp/lab-inv
# en /tmp/lab-inv/hosts.yml: ansible_connection: local y borra ansible_host
```

### Paso 2. Alinear el proyecto con la plataforma

`gp_platform.projects.orders.repository` es `https://git.example.com/projects/orders.git`. Sin servidor Git, redirige esa URL a una carpeta local con un `gitconfig` temporal:

```ini
# /tmp/gitconfig
[url "/tmp/repos/orders"]
  insteadOf = https://git.example.com/projects/orders.git
```

```bash
export GIT_CONFIG_GLOBAL=/tmp/gitconfig
```

### Paso 3. Validar sin ejecutar

Esto sí funciona hoy:

```bash
ansible-playbook -i /tmp/lab-inv/hosts.yml playbooks/golden-path.yml --syntax-check
# playbook: playbooks/golden-path.yml

ansible-playbook -i /tmp/lab-inv/hosts.yml playbooks/golden-path.yml --list-tasks
```

`--list-tasks` muestra las tareas del dispatcher, incluidas las cuatro `Entrada | Ejecutar familia ...` (k8s, linux, database y api). Los roles que se incluyen con `include_role` no se listan; se resuelven al ejecutar.

También puedes correr las tres validaciones que corre CI:

```bash
python3 tools/validate_v2_contracts.py   # Contracts: OK
python3 tools/check_playbook_layers.py   # Playbook layers: OK
python3 tools/check_connection_vars.py   # Connection variables: OK
```

### Paso 4. Modo check

```bash
ansible-playbook -i /tmp/lab-inv/hosts.yml -e @vars.yml playbooks/golden-path.yml --check
```

> **Pendiente (problema 2):** hoy `--check` no sirve para este playbook. Las validaciones de solicitud y configuración usan `ansible.builtin.command`, y en modo check `command` no se ejecuta. La tarea siguiente intenta leer una salida vacía:
>
> ```text
> TASK [deploy_config_ops : Configuración | Publicar solicitud] ******************
> [ERROR]: Task failed: Finalization of task args for 'ansible.builtin.set_fact' failed:
> Error while resolving value for '__gp_request': The filter plugin 'ansible.builtin.from_json'
> failed: Expecting value: line 1 column 1 (char 0)
> ```
>
> El `rescue` y el `always` del dispatcher sí corren y el job termina con un error controlado (`Falló el Golden Path en: Configuración | Publicar solicitud`).

### Paso 5. La ejecución real

```bash
ansible-playbook -i /tmp/lab-inv/hosts.yml -e @vars.yml playbooks/golden-path.yml
```

> **Pendiente (problema 1):** en el estado actual del repositorio, este comando falla en la primera validación de la solicitud:
>
> ```text
> TASK [deploy_config_ops : Configuración | Validar solicitud y resolver proyecto] ***
> [ERROR]: Task failed: Finalization of task args for 'ansible.builtin.command' failed: Error while
> resolving value for 'stdin': The filter plugin 'ansible.builtin.to_json' failed: Object of type
> '_OmitType' is not JSON serializable by the 'tagless' profile.
> ```
>
> La causa está en `roles/strategy_gp_dispatcher/tasks/main.yml`: `gp_adapter: "{{ gp_adapter | default(omit, true) }}"`. Para `k8s` y `api` no hay adaptador, el valor es `omit` y `to_json` no puede serializarlo. Lo comprobé en una copia con esa línea quitada; el resto de la guía usa esa copia para mostrar salidas reales.

### Qué mirar en la salida

Con la copia corregida, estas son las tareas clave de una ejecución, en orden. Para `k8s` sale así (resumen):

```text
TASK [inventory_guard_ops : Validar que el inventario contiene destinos] ***   ok
TASK [Entrada | Preflight de la solicitud] ***                                 included: deploy_config_ops
TASK [deploy_source_ops : Fuente | Clonar revisión dispersa] ***               changed
TASK [deploy_config_ops : Configuración | Validar índice, archivos y destino]  ok
TASK [lock_ops : Lock | Adquirir lease] ***                                    changed
TASK [Entrada | Registrar inicio] ***                                          included: deploy_record_ops
TASK [Entrada | Ejecutar familia k8s] ***                                      included: strategy_gp_k8s
TASK [credentials_ops : Validar referencias autorizadas y valores resueltos]   ok
TASK [k8s_ops : Desplegar chart con values nativo] ***                         <- aquí se despliega
```

Cómo leerlo:

- `ok` = la tarea se cumplió sin cambiar nada. `changed` = cambió algo. `included` = un rol entró en juego.
- Las tareas con `no_log: true` muestran `(censored due to no_log)` en lugar de sus datos. Es lo esperado.
- Al final, `PLAY RECAP` resume por host. Mira `failed=` y `rescued=`.
- El mensaje de error del dispatcher nombra la última tarea que falló (`Falló el Golden Path en: ...`). La causa real está en el primer `[ERROR]` anterior.

## 7. Qué pasa cuando falla una tarea

Prueba real: todo funciona hasta Helm, pero el clúster no responde (kubeconfig apuntando a `127.0.0.1:6443`, sin nada escuchando). El orden de los hechos:

1. `k8s_ops` falla. Su salida está censurada por `no_log`; el `[ERROR]` anterior dice la causa.
2. Entra el `rescue` de `strategy_gp_k8s`. El rollback se salta (no hay snapshot). Corre `Kubernetes | Terminar con error`.
3. Corre el `always` de la estrategia: limpia temporales.
4. Entra el `rescue` del dispatcher: guarda el error y lo propaga.
5. Corre el `always` del dispatcher: publica el resultado, libera el lock y limpia la fuente.

```text
TASK [k8s_ops : Desplegar chart con values nativo] *****************************
[ERROR]: Task failed: Module failed: Failure when executing Helm command. Exited 1.
stderr: Error: Kubernetes cluster unreachable: Get "https://127.0.0.1:6443/version":
dial tcp 127.0.0.1:6443: connect: connection refused

TASK [Helm | Restaurar revisión] ***********************************************
skipping: [localhost]

TASK [strategy_gp_k8s : Kubernetes | Terminar con error] ***********************
fatal: [localhost]: FAILED! => {"changed": false, "msg": "Falló el despliegue de Kubernetes"}

TASK [Kubernetes | Limpiar temporales] *****************************************
TASK [artifact_ops : Artefacto | Eliminar temporal] ****************************
ok: [localhost]

TASK [strategy_gp_dispatcher : Entrada | Conservar el error] *******************
TASK [strategy_gp_dispatcher : Entrada | Propagar el error] ********************
fatal: [localhost]: FAILED! => {"changed": false, "msg": "Falló el Golden Path en: Kubernetes | Terminar con error"}

TASK [Entrada | Publicar resultado] ********************************************
TASK [deploy_record_ops : Publicar resultado del despliegue] *******************
TASK [Entrada | Liberar lock propio] *******************************************
TASK [lock_ops : Lock | Liberar lease] *****************************************
changed: [localhost]
TASK [Entrada | Eliminar temporales] *******************************************
TASK [deploy_source_ops : Fuente | Limpiar temporales] *************************
changed: [localhost]

PLAY RECAP *********************************************************************
linux-01  : ok=10  changed=0  unreachable=0  failed=1  skipped=1  rescued=1  ignored=0
localhost : ok=63  changed=8  unreachable=0  failed=1  skipped=3  rescued=2  ignored=0
```

Tres cosas para notar:

- **El error final nombra la tarea del `rescue`**, no la de Helm. Por eso se lee el primer `[ERROR]`.
- **`rescued=2` en `localhost`** significa que se activaron dos `rescue`: el de la estrategia y el del dispatcher.
- **`linux-01` también aparece con `failed=1`.** El playbook corre en `localhost,all`, así que el host extra recorre el dispatcher y también termina en error. Mira primero `localhost`.

Si algo falla dentro del `always` del dispatcher (publicar, liberar el lock o limpiar), cada cierre está en su propio bloque. Los otros se ejecutan igual y, al final, `Informar errores de cierre` hace fallar el job.

Sobre el lock: la clave es `ambiente/proyecto/familia`, aquí `dev/orders/k8s`. Con el backend compartido `k8s_lease`, si otra solicitud con el mismo `gp_request_id` está en curso falla con `duplicate_running`; si ya terminó bien se omite el despliegue (`duplicate_succeeded`). El backend de laboratorio `file_lease` (el del inventario `dev`) rechaza cualquier ID repetido, incluso tras un fallo: **usa un UUID nuevo en cada intento**. Detalles en [concurrencia](concurrencia.md).

## 8. Ejercicio guiado: una app en Kubernetes y en OpenShift

Objetivo: desplegar la app `orders` con 3 réplicas en el namespace `orders-dev`, primero en Kubernetes y luego en OpenShift. **Los dos usan la misma familia `k8s`, el mismo playbook y el mismo chart.** Cambian el destino y la credencial.

> **Pendiente:** hoy el ejercicio no termina (problemas 1 y 3). La salida de éxito no se pudo comprobar y no se muestra. Los pasos 1 a 5 sí se verificaron; el paso 6 requiere un clúster.

El problema 3: `helm lint` y `helm template` fallan con el chart y los valores de ejemplo.

```text
$ helm lint charts/k8s-app -f examples/deployments/k8s/.deploy/values.yaml
[ERROR] values.yaml: pattern must be a valid regex
Error: 1 chart(s) linted, 1 chart(s) failed
```

La causa: `charts/k8s-app/values.schema.json` usa en `secretRefs` el patrón `^(?!/)(?!.*\.\.)...`, con `(?!...)`. Helm valida con expresiones regulares de Go (RE2) y RE2 no admite esa sintaxis. CI no ejecuta Helm sobre el chart, por eso nadie lo vio. El EE copia Helm 3.16.4; la prueba fue con 3.17.3.

### Paso 1. Escribe la configuración de la app (`.deploy/`)

En el repositorio del proyecto, la carpeta `.deploy/` con dos archivos. Parte de `examples/deployments/k8s/.deploy/`:

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: k8s
```

```yaml
# .deploy/values.yaml
replicaCount: 3
image:
  repository: registry.example.com/apps/orders
  digest: sha256:3333333333333333333333333333333333333333333333333333333333333333
service:
  port: 8080
secretRefs:
  DATABASE_URL: orders/database
```

Haz commit y anota el SHA: `git rev-parse HEAD`.

### Paso 2. La plataforma autoriza el destino

El equipo de plataforma declara el proyecto y el destino en el inventario (`gp_platform`):

```yaml
# inventories/dev/group_vars/all.yml (resumen)
gp_platform:
  projects:
    orders:
      repository: https://git.example.com/projects/orders.git
      git_secret_ref: orders/git
  allowed_secret_refs: [orders/git, orders/database, orders/k8s]
  targets:
    k8s:
      orders-k8s:
        namespace: orders-dev
        credential_ref: orders/k8s
        authorized_refs: [orders/k8s]
```

`gp_platform.targets.k8s` debe tener **un único destino**. Con dos o más, `load.py` falla con `Destino ambiguo`, y el esquema de valores de k8s no admite `target_ref` para elegir (pendiente).

### Paso 3. Prepara el clúster

El chart no crea el namespace ni los secretos. Deben existir antes:

- El namespace `orders-dev`.
- Un Secret por cada entrada de `secretRefs`. La referencia `orders/database` se vuelve el nombre `orders-database` (el chart cambia `/` por `-`) y la clave interna es `value`.

### Paso 4. Escribe `vars.yml`

Como en la sección 4. `gp_credentials["orders/k8s"]` es la **ruta a un kubeconfig**, que se pasa a Helm tal cual. `gp_request_id` debe ser un UUID nuevo.

### Paso 5. Valida

```bash
cd ansible-platform-v2
python3 tools/validate_v2_contracts.py
ansible-playbook -i /tmp/lab-inv/hosts.yml playbooks/golden-path.yml --syntax-check
```

### Paso 6. Ejecuta

```bash
ansible-playbook -i /tmp/lab-inv/hosts.yml -e @vars.yml playbooks/golden-path.yml
```

Para comprobar el resultado, en Kubernetes: `kubectl get deploy,svc -n orders-dev`. En OpenShift: `oc get deploy,svc -n orders-dev`. (Comandos estándar; no se ejecutaron aquí por falta de clúster.)

### Qué cambia entre Kubernetes y OpenShift

| Tema | Kubernetes | OpenShift | Estado en el repo |
| --- | --- | --- | --- |
| Familia y playbook | `k8s` | `k8s`, igual | Sin cambios |
| Namespace | `orders-dev` | Un *project* con ese nombre (`oc new-project orders-dev`). En OpenShift un project es un namespace. | El chart no lo crea; hay que crearlo antes |
| Credencial | kubeconfig del clúster | kubeconfig generado con `oc login --server=<api> --token=<token> --kubeconfig=<ruta>` | Mismo `gp_credentials["orders/k8s"]` |
| Imagen | Cualquiera | Debe poder correr **sin root y con un usuario arbitrario**: OpenShift asigna el UID (política de seguridad `restricted-v2`). | El chart no fija `securityContext`; no se probó en OpenShift |
| Acceso externo | Un Ingress o un Service | Una Route | **Pendiente:** el chart solo crea Deployment y Service. Una Route manual: `oc expose service orders -n orders-dev` |

La última fila es el hueco principal para OpenShift: ninguna pieza del repo crea Routes. Está en la lista de pendientes.

## 9. Pendientes

| Pendiente | Dónde |
| --- | --- |
| `default(omit, true)` rompe la validación de la solicitud para `k8s` y `api`. | Sección 6 |
| `--check` falla en la validación de la solicitud. | Sección 6 |
| `values.schema.json` usa expresiones que Helm no acepta. | Sección 8 |
| El rollback de k8s no guarda ni usa una revisión previa. | Sección 2 |
| Ruta (Route) de OpenShift y comprobación del chart con la política `restricted-v2`. | Sección 8 |
| Un solo destino `k8s` por plataforma: `load.py` falla con `Destino ambiguo` si hay más de uno, y el esquema de valores de k8s no admite `target_ref`. | Sección 8 |
| Registro central de eventos: hoy `set_stats` solo deja `request_id`, `commit` y `status` en el job. | `roles/deploy_record_ops/tasks/finish.yml` |
| Ambientes `staging` y `prod`: la v2 solo tiene `dev`. | `roles/strategy_gp_dispatcher/meta/argument_specs.yml` |
| `roles/strategy_gp_k8s/README.md` nombra variables que ya no existen (`gp_context`, `gp_config`...); las vigentes son `strategy_gp_k8s_*`. | `roles/strategy_gp_k8s/README.md` |

## 10. Glosario

| Término | Significado |
| --- | --- |
| Adaptador | Rol de capa 2 que traduce una tecnología (WebLogic, PostgreSQL...) en operaciones. Solo Linux y base de datos. |
| Always | Parte de un `block` que corre siempre. |
| Block | Grupo de tareas que se tratan juntas ante un error. |
| Dispatcher | `strategy_gp_dispatcher`: valida y enruta. |
| Familia | Tipo de destino: `k8s`, `linux`, `api` o `database`. |
| Lock | Candado para que dos despliegues no pisen lo mismo. |
| Preflight | Comprobaciones antes de actuar. |
| Rescue | Parte de un `block` que corre solo si algo falló. |
| Rol atómico | Rol `*_ops` de capa 1: hace una sola cosa. |
| Route | Objeto de OpenShift que publica un Service fuera del clúster. |
| SCC | Security Context Constraint: política de seguridad de OpenShift para los pods. |
| Estrategia | Rol `strategy_gp_*` de capa 2: decide el orden y la recuperación. |

Más detalle: [diseño v2](index.md), [contrato de despliegue](contrato-deployment.md), [catálogo de adaptadores](adaptadores/index.md), [ejemplos completos](ejemplos/index.md) y [concurrencia](concurrencia.md).
